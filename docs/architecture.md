# Taskaty — Architecture

Taskaty is a collaborative team task management application: workspaces, projects and
milestones, tasks with subtasks / dependencies / attachments / multi-assignee, a Kanban
board with list and timeline views, threaded comments with `@mentions` and blocker flags,
time tracking with a start/stop timer, automated deadline and overdue alerts, and a team
analytics dashboard with CSV status reports.

This document is the single, complete description of the system: the stack, the modules,
the data model, the HTTP API, the RBAC rules, the analytics maths, the alert job, the
testing strategy and how the product is built and shipped.

---

## 1. Stack

| Layer | Choice | Why |
| --- | --- | --- |
| Backend language | **Python 3.12** | The whole domain (RBAC, analytics aggregation, CSV export, scheduled jobs) is plain server-side logic with heavy data shaping. Python keeps that code short and readable, and its ecosystem covers every piece the product needs: typed validation, an ORM that runs on both SQLite and PostgreSQL, JWT, Argon2 and pytest. |
| Backend framework | **FastAPI 0.115** + **Pydantic v2** | Typed request/response models give us field-level `400` validation for free (issue #2), generate the OpenAPI schema that the frontend client is typed from, and the dependency-injection system is a natural home for the RBAC guards (`require_workspace_role`, `require_global_role`). |
| ORM / migrations | **SQLAlchemy 2.0** (typed declarative) + **Alembic** | One model layer that runs unchanged on SQLite and PostgreSQL. Alembic gives reviewable schema migrations for the production database. |
| Database | **SQLite** for tests and local development, **PostgreSQL 16** in production | The test suite must run in CI with no external services, so tests use a throwaway in-memory SQLite database per test. Production uses PostgreSQL via `DATABASE_URL`. Both are supported by the same SQLAlchemy models; the only dialect-specific code is the `ON CONFLICT DO NOTHING` upsert used by the alert job, which both dialects support. |
| Auth | **JWT bearer tokens** (HS256, `PyJWT`) + **Argon2** password hashing (`argon2-cffi`) | Stateless bearer tokens match the `POST /api/auth/login` → `Authorization: Bearer` contract in issue #4 and need no session store. Argon2id is the current default recommendation for password hashing. |
| Frontend | **React 18 + TypeScript 5 + Vite 5** | The board, the task drawer and the analytics dashboard are stateful, drag-and-drop-heavy screens. React's component model fits them, TypeScript keeps the API contract honest, and Vite builds a static bundle in seconds that the API process can serve directly. |
| Routing / data fetching | **React Router 6** + a small typed `fetch` client (`frontend/src/api/`) | No extra state-management library: server data is fetched per screen with a tiny `useApi` hook and cached in component state. Keeps the dependency surface small and the tests fast. |
| Drag and drop | **@dnd-kit/core** | Accessible, touch-friendly drag and drop that works on a mobile-width viewport (issue #10) and is easy to drive from tests. |
| Charts | **Recharts** | Declarative React charts for the velocity and workload panels; renders to SVG, so UI tests can assert on rendered output without a canvas mock. |
| Backend tests | **pytest** + **httpx `ASGITransport`** | Tests call the real FastAPI app in-process — no server, no network, no ports. |
| Frontend tests | **Vitest** + **@testing-library/react** + **jsdom** | Fast, no browser download, and the standard way to test React components. |
| Acceptance tests | **pytest** driving the real HTTP API through `httpx` | Issue #12's scenarios run against the full application stack (routers → services → database) with a fresh SQLite database. |
| Container smoke tests | **pytest** driving a running container over real HTTP | The suite in `tests/container/` talks to a started Taskaty server through `httpx` — no in-process shortcut — so the shipped image, its entrypoint, its migrations and its compiled frontend bundle are what is checked. |
| Container | **Docker**, multi-stage build, single image | The product ships as one deployable service: the API and the compiled frontend bundle in one container on port `8000`. |
| CI/CD | **GitHub Actions** (`ci.yml`, `cd.yml`) | Already the repository's pipeline; `ci.yml` runs the tests and the container smoke suite against the image it builds, and `cd.yml` publishes the image to GHCR (falling back to a release asset), verifies the delivered image and creates the release when a version tag is pushed. |

### Why a single service

Taskaty is one product with one database and one set of permissions. Splitting the API and
the UI into separate deployables would add a second origin, CORS configuration and a second
thing to health-check for no benefit at this size. The FastAPI process serves:

- `/api/**` — the JSON API,
- `/healthz` — the container health endpoint,
- `/` and every other path — the compiled React single-page app (`frontend/dist`), with an
  `index.html` fallback so client-side routes survive a page reload.

### Why SQLite in tests and PostgreSQL in production

The acceptance criteria for issues #2, #5, #8 and #12 all need a real relational database
(joins, aggregates, unique constraints for idempotency). SQLite gives us that inside the CI
runner with zero services to start, and it is fast enough that the whole suite runs in
seconds. PostgreSQL is the production target because it handles concurrent writes from
several API replicas. The schema is written once with SQLAlchemy's portable types
(`Uuid`, `DateTime(timezone=True)`, `Numeric(6, 2)`, `JSON`) so the two never drift.

---

## 2. Components

```
┌──────────────────────────────────────────────────────────────────────┐
│  Browser (React SPA, TypeScript)                                     │
│  Sign in/up · Workspaces · Projects · Board/List/Timeline ·          │
│  Task drawer · Analytics dashboard · Notifications                   │
└───────────────────────────┬──────────────────────────────────────────┘
                            │ HTTPS, JSON, Bearer token
┌───────────────────────────▼──────────────────────────────────────────┐
│  Taskaty service (FastAPI, port 8000)                                │
│                                                                      │
│  api/          HTTP routers: auth, users, workspaces, projects,      │
│                tasks, comments, time_entries, notifications,         │
│                analytics, jobs, health                               │
│  services/     Business logic: rbac, tasks, board, comments,         │
│                mentions, time_tracking, notifications, analytics,    │
│                reports, attachments                                  │
│  jobs/         deadline_alerts (reminder + overdue sweep),           │
│                scheduler (in-process asyncio loop)                   │
│  models/       SQLAlchemy ORM entities                               │
│  schemas/      Pydantic request/response contracts                   │
│  static/       Compiled frontend bundle (frontend/dist)              │
└───────────────────────────┬──────────────────────────────────────────┘
                            │ SQLAlchemy
              ┌─────────────┴─────────────┐
              │  PostgreSQL (prod)        │
              │  SQLite in-memory (test)  │
              └───────────────────────────┘
                            │
              ┌─────────────┴─────────────┐
              │  Attachment store         │
              │  local volume /data/…     │
              └───────────────────────────┘
```

### Backend modules

| Module | Responsibility |
| --- | --- |
| `app/main.py` | `create_app(settings=None)` factory: settings, CORS, routers, exception handlers, SPA static mount, lifespan (migrations, bootstrap administrator, alert scheduler). |
| `app/config.py` | `Settings` (pydantic-settings) read from environment variables. |
| `app/db.py` | Engine, `SessionLocal`, `get_db` dependency, `Base`. |
| `app/security.py` | Argon2 hash/verify, JWT encode/decode, `current_user` dependency. |
| `app/models/` | One file per aggregate: `user.py`, `workspace.py`, `project.py`, `task.py`, `comment.py`, `time_entry.py`, `notification.py`. |
| `app/schemas/` | Pydantic models mirroring the API surface in §5. |
| `app/api/` | Thin routers: parse, authorise, delegate to a service, serialise. No business logic. |
| `app/services/rbac.py` | Effective-role resolution and the permission guards used by every router. |
| `app/services/tasks.py` | Task CRUD, subtask nesting, dependency cycle detection, status transitions, deletion cascades. |
| `app/services/board.py` | Board grouping and the list/timeline projections. |
| `app/services/comments.py` | Comment creation, `@mention` parsing, blocker flagging, quick approval. |
| `app/services/time_tracking.py` | Manual entries, timer start/stop, totals. |
| `app/services/notifications.py` | Notification creation with `dedupe_key` upsert, listing, read marking. |
| `app/services/analytics.py` | Workload, velocity and milestone-progress computations (§7). |
| `app/services/reports.py` | Status report assembly and CSV serialisation. |
| `app/services/attachments.py` | Multipart upload, size limits, metadata persistence, download, file cleanup on delete. |
| `app/services/bootstrap.py` | Creates the first global `admin` account from the environment at startup (§11.2). |
| `app/jobs/deadline_alerts.py` | The reminder/overdue sweep and its CLI entry point. |
| `app/jobs/scheduler.py` | Background asyncio loop that calls the sweep every `ALERT_INTERVAL_SECONDS`. |

### Frontend modules

| Module | Responsibility |
| --- | --- |
| `frontend/src/api/` | Typed `fetch` wrapper, `ApiError`, one module per resource. |
| `frontend/src/auth/` | `AuthProvider`, token persistence in `localStorage`, `useAuth()`, `<RequireAuth>`. |
| `frontend/src/pages/` | `SignInPage`, `SignUpPage`, `WorkspacesPage`, `WorkspacePage`, `ProjectPage`, `AnalyticsPage`, `NotificationsPage`. |
| `frontend/src/components/board/` | `Board`, `BoardColumn`, `TaskCard`, `TaskDrawer`, `ListView`, `TimelineView`. |
| `frontend/src/components/task/` | `SubtaskList`, `DependencyList`, `AttachmentList`, `CommentThread`, `TimerWidget`, `TimeEntryList`. |
| `frontend/src/components/analytics/` | `WorkloadPanel`, `VelocityChart`, `MilestoneProgress`, `StatusReportPanel`. |
| `frontend/src/components/ui/` | `Button`, `Field`, `Modal`, `Toast`, `Spinner`, `EmptyState`, `ErrorState`, `RoleGate`. |

---

## 3. Data model

All primary keys are UUIDv4 (`Uuid` columns). All timestamps are stored in UTC
(`DateTime(timezone=True)`) and serialised as ISO-8601 with a `Z` suffix. All hour values
are `Numeric(6, 2)` and serialised as JSON numbers.

### Enumerations

```python
class GlobalRole(str, Enum):        # users.role
    ADMIN = "admin"
    PROJECT_MANAGER = "project_manager"
    MEMBER = "member"

class WorkspaceRole(str, Enum):     # workspace_members.role
    OWNER = "owner"
    MANAGER = "manager"
    MEMBER = "member"

class TaskStatus(str, Enum):        # tasks.status
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    UNDER_REVIEW = "under_review"
    COMPLETED = "completed"

class TaskPriority(str, Enum):      # tasks.priority
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class NotificationType(str, Enum):
    DEADLINE_REMINDER = "deadline_reminder"
    OVERDUE = "overdue"
    REVIEW_REQUESTED = "review_requested"
    MENTION = "mention"
    TASK_ASSIGNED = "task_assigned"
    APPROVAL_RECORDED = "approval_recorded"
    STATUS_CHANGED = "status_changed"

class TimeEntrySource(str, Enum):
    MANUAL = "manual"
    TIMER = "timer"
```

### Entities

**`users`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `email` | TEXT | unique, lower-cased on write |
| `password_hash` | TEXT | Argon2id hash; never returned by the API |
| `display_name` | TEXT | required, 1–120 chars |
| `role` | TEXT | `GlobalRole`, default `member` |
| `weekly_capacity_hours` | NUMERIC(6,2) | default `40.00`; **CHECK `weekly_capacity_hours > 0 AND weekly_capacity_hours <= 168`** |
| `is_active` | BOOLEAN | default `true` |
| `created_at`, `updated_at` | TIMESTAMP | |

`weekly_capacity_hours` is the denominator of the workload `capacity_ratio` (§7.1). The
`CHECK` constraint guarantees it is never zero or negative, so the division is always
defined. It is set through `PATCH /api/users/me` (self) or `PATCH /api/users/{id}` (global
`admin`) — see §5.2 — and both reject a value `<= 0` or `> 168` with `400`.

**`workspaces`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `name` | TEXT | required, 1–160 chars |
| `description` | TEXT | nullable |
| `owner_id` | UUID | FK → `users.id`; the creator |
| `created_at`, `updated_at` | TIMESTAMP | |

**`workspace_members`** — the join table that carries the per-workspace role.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `workspace_id` | UUID | FK → `workspaces.id`, `ON DELETE CASCADE` |
| `user_id` | UUID | FK → `users.id`, `ON DELETE CASCADE` |
| `role` | TEXT | `WorkspaceRole` |
| `created_at` | TIMESTAMP | |

Unique constraint `(workspace_id, user_id)`. Creating a workspace inserts the creator as
`owner`. **Invariant: every workspace has at least one member with `role = 'owner'`** —
enforced by the service layer on both `PATCH` and `DELETE` of a membership (§5.3).

**`projects`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `workspace_id` | UUID | FK → `workspaces.id`, `ON DELETE CASCADE` |
| `name` | TEXT | required, 1–160 chars |
| `description` | TEXT | nullable |
| `target_deadline` | TIMESTAMP | nullable |
| `created_by` | UUID | FK → `users.id` |
| `created_at`, `updated_at` | TIMESTAMP | |

**`milestones`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `project_id` | UUID | FK → `projects.id`, `ON DELETE CASCADE` |
| `title` | TEXT | required, 1–160 chars |
| `target_date` | TIMESTAMP | required |
| `created_at`, `updated_at` | TIMESTAMP | |

Always returned ordered by `target_date ASC, created_at ASC`.

**`tasks`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `project_id` | UUID | FK → `projects.id`, `ON DELETE CASCADE` |
| `milestone_id` | UUID | FK → `milestones.id`, nullable, **`ON DELETE SET NULL`** |
| `parent_task_id` | UUID | FK → `tasks.id`, nullable, **`ON DELETE CASCADE`**; self-referential |
| `title` | TEXT | required, 1–200 chars |
| `description` | TEXT | nullable |
| `status` | TEXT | `TaskStatus`, default `todo` |
| `priority` | TEXT | `TaskPriority`, default `medium` |
| `estimate_hours` | NUMERIC(6,2) | nullable, must be `>= 0` |
| `start_date` | TIMESTAMP | nullable; the timeline projection falls back to the UTC date of `created_at` |
| `due_date` | TIMESTAMP | nullable |
| `completed_at` | TIMESTAMP | nullable; set when status becomes `completed` |
| `completed_by` | UUID | FK → `users.id`, nullable |
| `is_overdue` | BOOLEAN | default `false`; maintained by the alert job and by task writes |
| `created_by` | UUID | FK → `users.id` |
| `created_at`, `updated_at` | TIMESTAMP | |

Indexes: `(project_id, status)`, `(project_id, due_date)`, `(parent_task_id)`,
`(milestone_id)`.

Rules enforced in the service layer:

- **A new task always starts in `todo`.** `status` is not an accepted field on create or
  update; the only way to change it is `PATCH /api/tasks/{id}/status` (§5.6), so every
  transition is audited and notified.
- A subtask (`parent_task_id` set) must belong to the same `project_id` as its parent —
  otherwise `400` with `fields: [{"field": "parent_task_id", …}]`.
- A subtask inherits its parent's `milestone_id` when the request does not set one.
- Nesting is limited to one level: a task that already has a parent cannot itself be a
  parent (`400`).
- **`milestone_id` must reference a milestone of the task's own project.** On create the
  milestone is checked against the `{id}` project in the path; on update it is checked
  against the task's existing `project_id`. A milestone that does not exist, or that
  belongs to a different project, returns `400` with
  `fields: [{"field": "milestone_id", "message": "milestone does not belong to this project"}]`.
  (A milestone id that does not exist at all is also `400`, not `404`, because it is a
  field of the request body rather than the addressed resource.)
- `estimate_hours < 0` → `400`.

**`task_assignees`** — composite PK `(task_id, user_id)`, both FKs with `ON DELETE CASCADE`,
plus `assigned_at`. A task may have zero or more assignees; every assignee must be a member
of the project's workspace (`400` otherwise).

**`task_dependencies`** — composite PK `(task_id, depends_on_task_id)`, both FKs to
`tasks.id` with `ON DELETE CASCADE`, plus `created_at`. `task_id` depends on
`depends_on_task_id` (the prerequisite). Self-dependencies and cycles are rejected with
`400`; the cycle check is a breadth-first walk over the dependency graph from the proposed
prerequisite. Both tasks must belong to the same project (`400` otherwise).

**`task_attachments`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `task_id` | UUID | FK → `tasks.id`, `ON DELETE CASCADE` |
| `filename` | TEXT | original name, sanitised |
| `content_type` | TEXT | from the multipart part |
| `size_bytes` | INTEGER | must be `> 0` and `<= MAX_ATTACHMENT_BYTES` |
| `storage_key` | TEXT | `<task_id>/<attachment_id>` under `ATTACHMENT_DIR` |
| `uploaded_by` | UUID | FK → `users.id` |
| `created_at` | TIMESTAMP | |

**`comments`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `task_id` | UUID | FK → `tasks.id`, `ON DELETE CASCADE` |
| `author_id` | UUID | FK → `users.id` |
| `body` | TEXT | required, 1–5000 chars after trimming |
| `is_blocker` | BOOLEAN | default `false` |
| `created_at`, `updated_at` | TIMESTAMP | |

**`comment_mentions`** — `(comment_id, mentioned_user_id)` composite PK, both FKs with
`ON DELETE CASCADE`. Populated by the mention parser; drives the `mention` notifications.

**`time_entries`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `task_id` | UUID | FK → `tasks.id`, `ON DELETE CASCADE` |
| `user_id` | UUID | FK → `users.id` |
| `entry_date` | DATE | defaults to the UTC date of creation |
| `hours` | NUMERIC(6,2) | must be `> 0` and `<= 24` |
| `note` | TEXT | nullable, max 500 chars |
| `source` | TEXT | `TimeEntrySource`, default `manual` |
| `created_at` | TIMESTAMP | |

**`timers`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `task_id` | UUID | FK → `tasks.id`, `ON DELETE CASCADE` |
| `user_id` | UUID | FK → `users.id` |
| `started_at` | TIMESTAMP | |
| `stopped_at` | TIMESTAMP | nullable; `NULL` means running |

A partial unique index on `(user_id) WHERE stopped_at IS NULL` guarantees at most one
running timer per user. Starting a timer while another is running stops the previous one
first (creating its time entry) and returns the new timer — see §5.8.

**`task_status_changes`** — audit trail for issue #1: `id`, `task_id`, `from_status`,
`to_status`, `changed_by`, `changed_at`, `note`. `task_id` FK `ON DELETE CASCADE`.

**`task_approvals`** — `id`, `task_id`, `reviewer_id`, `from_status`, `to_status`,
`created_at`. Written by `POST /api/tasks/{id}/approve`. `task_id` FK `ON DELETE CASCADE`.

**`notifications`**

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID | PK |
| `user_id` | UUID | FK → `users.id`, `ON DELETE CASCADE`; the recipient |
| `type` | TEXT | `NotificationType` |
| `title` | TEXT | short, rendered in the bell list |
| `body` | TEXT | nullable |
| `task_id` | UUID | nullable, FK → `tasks.id`, **`ON DELETE SET NULL`** |
| `project_id` | UUID | nullable, FK → `projects.id`, **`ON DELETE SET NULL`** |
| `dedupe_key` | TEXT | **UNIQUE**, nullable |
| `created_at` | TIMESTAMP | |
| `read_at` | TIMESTAMP | nullable |

`dedupe_key` is the idempotency mechanism for the alert job (§8.2) and is **recipient
scoped**: it contains the recipient's `user_id`, so one notification per assignee / per
manager survives the UNIQUE index. Notifications created by user actions (mentions, review
requests, approvals, assignments, status changes) leave it `NULL`; both SQLite and
PostgreSQL treat `NULL`s as distinct in a UNIQUE index, so those rows are never
deduplicated.

### Relationships

```
users ──< workspace_members >── workspaces ──< projects ──< milestones
  │                                  │              │
  │                                  │              └──< tasks ──< task_assignees >── users
  │                                  │                     ├──< task_dependencies >── tasks
  │                                  │                     ├──< task_attachments
  │                                  │                     ├──< comments ──< comment_mentions
  │                                  │                     ├──< time_entries
  │                                  │                     ├──< timers
  │                                  │                     ├──< task_status_changes
  │                                  │                     └──< task_approvals
  └──────────────────────────────────┴──< notifications
```

---

## 4. RBAC

Taskaty has two role axes, and both are enforced **server-side on every protected
endpoint** — the UI only hides what the API would reject.

- **Global role** (`users.role`): `admin`, `project_manager`, `member`. It governs
  **account-level** capabilities only — the things that are not scoped to a workspace.
- **Workspace role** (`workspace_members.role`): `owner`, `manager`, `member`. It governs
  everything inside a workspace: projects, milestones, tasks, members, analytics.

The two axes are deliberately separate. A global role never grants access to a workspace
the user is not a member of, and a workspace role never grants account-level powers.

### Effective role

```
effective_role(user, workspace):
    membership = workspace_members.find(workspace_id, user.id)
    if membership is None:
        return None                                  # not a member -> 403
    if user.role == "project_manager" and membership.role == "member":
        return "manager"                             # see below
    return membership.role
```

`None` means the caller is not a member: every workspace-scoped endpoint answers `403`
(issue #3 allows `403` or `404`; Taskaty returns `403` for an existing workspace the caller
cannot see, and `404` for an id that does not exist at all, so that a caller cannot probe
for workspace ids).

Role ordering for "at least this role" checks: `member < manager < owner`.

### Global role semantics

| Capability | `admin` | `project_manager` | `member` |
| --- | :---: | :---: | :---: |
| Register, sign in, read own profile (`GET /api/auth/me`) | ✅ | ✅ | ✅ |
| Update own profile and weekly capacity (`PATCH /api/users/me`) | ✅ | ✅ | ✅ |
| Create a workspace (`POST /api/workspaces`) | ✅ | ✅ | ✅ |
| **Act as a workspace `manager` in every workspace they belong to** | ❌ | ✅ | ❌ |
| List users (`GET /api/users`) | ✅ | ❌ 403 | ❌ 403 |
| Change a user's global role (`PATCH /api/users/{id}/role`) | ✅ | ❌ 403 | ❌ 403 |
| Edit another user's profile, capacity or active flag (`PATCH /api/users/{id}`) | ✅ | ❌ 403 | ❌ 403 |
| Trigger the deadline-alert job (`POST /api/jobs/deadline-alerts`) | ✅ | ❌ 403 | ❌ 403 |

**What a global `project_manager` can do that a global `member` cannot.** Exactly one
thing, and it is enforced in `effective_role()` above: a `project_manager` who is a member
of a workspace is treated as a workspace **`manager`** there, even when their stored
membership role is `member`. Concretely, that means a global `project_manager` may, in any
workspace they belong to:

- create, update and delete projects and milestones;
- invite members, change a member's role and remove members (within the limits below);
- read the analytics endpoints and the status report, JSON and CSV.

A global `member` with the same stored workspace role `member` gets `403` on all three.
Everything else is identical between the two global roles: neither can list users, change a
global role, edit another account or trigger the alert job, and neither can reach a
workspace they are not a member of.

`admin` is an **account-administration role only**. It is *not* a workspace superuser: an
`admin` who is not a member of a workspace gets `403` on that workspace's endpoints exactly
like anyone else, and `GET /api/workspaces` returns only the workspaces the caller belongs
to for every user, admins included (issue #3). This is why `Workspace.role` is always a
`WorkspaceRole` — `owner`, `manager` or `member` — and never `"admin"`.

### Workspace role capabilities

Applies to every user, whatever their global role, based on their **effective** workspace
role:

| Capability | `owner` | `manager` | `member` |
| --- | :---: | :---: | :---: |
| Read workspace, projects, milestones, tasks, board, comments, time entries | ✅ | ✅ | ✅ |
| Create / update / delete projects and milestones | ✅ | ✅ | ❌ 403 |
| List workspace members | ✅ | ✅ | ✅ |
| Invite a member | ✅ | ✅ | ❌ 403 |
| Change a member's role / remove a member | ✅ | ✅ (see limits) | ❌ 403 |
| Delete the workspace | ✅ | ❌ 403 | ❌ 403 |
| Create / update / delete tasks, subtasks, dependencies, attachments | ✅ | ✅ | ✅ |
| Move a task's status, comment, `@mention`, flag a blocker, approve a status | ✅ | ✅ | ✅ |
| Log time, start / stop a timer | ✅ | ✅ | ✅ |
| Read analytics and status reports (JSON and CSV) | ✅ | ✅ | ❌ 403 |

**Membership-management limits.** To stop a manager from escalating their own privileges:

- Only an `owner` may **grant** the `owner` role, **change** an `owner`'s role, or
  **remove** an `owner`. A `manager` attempting any of those gets `403`.
- A `manager` may invite, re-role and remove `manager` and `member` rows.
- **Last-owner protection** applies to both `PATCH` and `DELETE` on a membership: a request
  that would leave the workspace with no `owner` returns `409` with
  `code: "conflict"` and the message `"A workspace must keep at least one owner"`. This
  covers demoting the last owner (`PATCH {role: "manager"}`) and removing them
  (`DELETE`), including a user demoting or removing themselves.

Other notes:

- Any authenticated user may create a workspace (`POST /api/workspaces`) and becomes its
  `owner` (issue #3).
- A workspace `member` may create and edit tasks — that is the point of the product — but
  may not restructure the project or see team analytics.
- `GET /api/projects/{id}/analytics/*` and `GET /api/projects/{id}/reports/status` require
  effective workspace role `owner` or `manager`; a plain `member` gets `403` (issue #8).
- A user may only read or modify their **own** notifications and time entries; another
  user's notification id returns `404`.

### Authentication failures

| Situation | Status |
| --- | --- |
| No `Authorization` header on a protected endpoint | `401` |
| Malformed, expired or wrongly signed token | `401` |
| Valid token, user no longer exists or `is_active = false` | `401` |
| Authenticated but not permitted | `403` |
| Resource id does not exist | `404` |

---

## 5. HTTP API

Base path `/api`. All request and response bodies are JSON (`application/json`) except
attachment upload (`multipart/form-data`) and the CSV report (`text/csv`).

### 5.0 Conventions

**Authentication.** `Authorization: Bearer <access_token>` on every endpoint except
`POST /api/auth/register`, `POST /api/auth/login` and `GET /healthz`.

**Error envelope.** Every non-2xx response has the same shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "fields": [
      { "field": "priority", "message": "must be one of: low, medium, high, critical" }
    ]
  }
}
```

`code` is one of `validation_error`, `unauthorized`, `forbidden`, `not_found`, `conflict`,
`payload_too_large`, `internal_error`. FastAPI's default `422` is remapped to `400` so that
every validation failure in the acceptance criteria returns `400` with `fields` populated.

**Unknown request fields are rejected.** Every request schema sets
`model_config = ConfigDict(extra="forbid")`, so a field the endpoint does not accept
returns `400` with `code: "validation_error"` and a `fields` entry naming it. This is how
`status` on `TaskCreate` / `TaskUpdate` is refused (§5.5).

**Pagination — one shape everywhere.** Every paginated list endpoint:

- accepts `limit` (integer, default `50`, min `1`, max `200`) and `offset` (integer,
  default `0`, min `0`); a value outside those bounds returns `400`;
- returns

```json
{ "items": [], "total": 42, "limit": 50, "offset": 0 }
```

where `total` is the count of **all** matching rows, not the page. A few endpoints add one
extra aggregate field computed over the whole filtered set rather than the page
(`total_hours` on time entries, `unread_count` on notifications); those are listed
explicitly below.

This applies to: `GET /api/users`, `GET /api/workspaces`, `GET /api/workspaces/{id}/members`,
`GET /api/workspaces/{id}/projects`, `GET /api/projects/{id}/milestones`,
`GET /api/projects/{id}/tasks`, `GET /api/tasks/{id}/attachments`,
`GET /api/tasks/{id}/comments`, `GET /api/tasks/{id}/time-entries`,
`GET /api/notifications`.

The following endpoints are **not** paginated and return a single object, because their
collections are fixed-size or bounded by the resource itself: `GET /api/projects/{id}/board`
(always four columns), `GET /api/projects/{id}` (a project with its milestones embedded),
`GET /api/tasks/{id}` (a task with its subtasks, dependencies and attachments embedded),
`GET /api/timers/active`, and the four analytics/report endpoints.

**Timestamps** are ISO-8601 UTC, e.g. `2026-03-14T09:30:00Z`.

**Rounding.** Every derived number is rounded with `ROUND_HALF_UP` to the precision stated
in §7, and every threshold comparison (`over_capacity`, `is_overdue`) is evaluated on the
**rounded value that the API returns**, so a client never sees `capacity_ratio: 1.00`
alongside `over_capacity: true`.

### 5.1 Health

| Method | Path | Auth | Response | Codes |
| --- | --- | --- | --- | --- |
| `GET` | `/healthz` | none | `{"status":"ok","database":"ok","version":"1.0.0"}` | `200` healthy, `503` when the database is unreachable |

`/healthz` is the path used by the container `HEALTHCHECK`, by the CI and CD container
checks, and it is the first request the container smoke suite makes (§11.4). It runs
`SELECT 1` against the database and returns `503` with
`{"status":"degraded","database":"error"}` if that fails.

### 5.2 Authentication and users — issue #4

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/auth/register` | none | `{email, password, display_name}` | `{user, access_token, token_type, expires_in}` | `201`, `400` (invalid email / password < 8 chars / missing display name), `409` (email already registered) |
| `POST` | `/api/auth/login` | none | `{email, password}` | `{access_token, token_type:"bearer", expires_in, user}` | `200`, `400`, `401` (bad credentials) |
| `GET` | `/api/auth/me` | any authenticated | — | `User` | `200`, `401` |
| `PATCH` | `/api/users/me` | any authenticated | `{display_name?, weekly_capacity_hours?}` | `User` | `200`, `400`, `401` |
| `GET` | `/api/users` | global `admin` | `?role=&q=&limit=&offset=` | `{items: [User], total, limit, offset}` | `200`, `400`, `401`, `403` |
| `PATCH` | `/api/users/{id}` | global `admin` | `{display_name?, weekly_capacity_hours?, is_active?}` | `User` | `200`, `400`, `401`, `403`, `404` |
| `PATCH` | `/api/users/{id}/role` | global `admin` | `{role}` | `User` | `200`, `400`, `401`, `403`, `404` |

`User` object:

```json
{
  "id": "6f1c…",
  "email": "ada@example.com",
  "display_name": "Ada Lovelace",
  "role": "project_manager",
  "weekly_capacity_hours": 40.0,
  "is_active": true,
  "created_at": "2026-01-04T10:00:00Z"
}
```

`password_hash` is never serialised. `POST /api/auth/register` returns a token as well as
the user so that a new account is signed in immediately.

**The first administrator.** `POST /api/auth/register` always creates a `member`, and no
endpoint grants the global `admin` role to a caller who is not already an admin. A fresh
deployment therefore gets its first administrator from the environment at startup:
`TASKATY_BOOTSTRAP_ADMIN_EMAIL` and `TASKATY_BOOTSTRAP_ADMIN_PASSWORD` (§11.2) create that
account with the global role `admin` through the same registration path as
`POST /api/auth/register` — Argon2 hashing, email normalisation and the same validation
rules. The bootstrap is idempotent: an account with that email is left untouched, so
restarting the container is safe. The password is never logged and never returned.

**`weekly_capacity_hours` validation.** Both `PATCH /api/users/me` and
`PATCH /api/users/{id}` accept `weekly_capacity_hours` and reject a value `<= 0` or `> 168`
with `400` and `fields: [{"field": "weekly_capacity_hours", "message": "must be greater than 0 and at most 168"}]`.
This is the only way to set the denominator of the workload `capacity_ratio` (§7.1); the
column default is `40.00`. Setting `is_active: false` (admin only) makes every subsequent
request with that user's token return `401`; the account's memberships, assignments and
history are kept.

### 5.3 Workspaces and members — issue #3

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/workspaces` | any authenticated | `{name, description?}` | `Workspace` | `201`, `400`, `401` |
| `GET` | `/api/workspaces` | any authenticated | `?limit=&offset=` | `{items: [Workspace], total, limit, offset}` — **only workspaces the caller belongs to, for every user including admins** | `200`, `400`, `401` |
| `GET` | `/api/workspaces/{id}` | member+ | — | `Workspace` | `200`, `401`, `403`, `404` |
| `PATCH` | `/api/workspaces/{id}` | owner / manager | `{name?, description?}` | `Workspace` | `200`, `400`, `401`, `403`, `404` |
| `DELETE` | `/api/workspaces/{id}` | owner | — | — | `204`, `401`, `403`, `404` |
| `GET` | `/api/workspaces/{id}/members` | member+ | `?limit=&offset=` | `{items: [WorkspaceMember], total, limit, offset}` | `200`, `400`, `401`, `403`, `404` |
| `POST` | `/api/workspaces/{id}/members` | owner / manager | `{email, role}` | `WorkspaceMember` | `201`, `400`, `401`, `403`, `404` (no user with that email), `409` (already a member) |
| `PATCH` | `/api/workspaces/{id}/members/{user_id}` | owner / manager | `{role}` | `WorkspaceMember` | `200`, `400`, `401`, `403`, `404`, `409` (would remove the last owner) |
| `DELETE` | `/api/workspaces/{id}/members/{user_id}` | owner / manager | — | — | `204`, `401`, `403`, `404`, `409` (would remove the last owner) |

`Workspace`:

```json
{
  "id": "b2…",
  "name": "Platform",
  "description": "Core platform work",
  "owner_id": "6f1c…",
  "role": "owner",
  "member_count": 5,
  "project_count": 3,
  "created_at": "2026-01-04T10:00:00Z"
}
```

`role` is the **caller's effective workspace role** — always exactly one of `owner`,
`manager` or `member`, never `"admin"` — so the UI can hide actions without a second
request. Because `GET /api/workspaces` only ever returns workspaces the caller belongs to,
`role` is never `null`. A global `project_manager` whose stored membership role is `member`
sees `"role": "manager"` here (§4).

`WorkspaceMember`:

```json
{
  "user_id": "6f1c…",
  "email": "ada@example.com",
  "display_name": "Ada Lovelace",
  "role": "manager",
  "joined_at": "2026-01-04T10:00:00Z"
}
```

`WorkspaceMember.role` is the **stored** membership role, not the effective one, so the
members panel shows what is actually recorded in `workspace_members`.

Inviting by email requires the invitee to already have a Taskaty account; if no user has
that email the endpoint returns `404` with `code: "not_found"` and the message
`"No Taskaty account uses that email address"`.

**Membership rules.**

- `role` on `POST` and `PATCH` must be a `WorkspaceRole` (`400` otherwise).
- Only an `owner` may grant `owner`, change an `owner`'s role or remove an `owner`; a
  `manager` gets `403` (§4).
- **Last-owner protection covers both `PATCH` and `DELETE`.** If the request would leave
  the workspace with zero `owner` memberships — demoting the only owner, or removing them —
  the response is `409` with `code: "conflict"` and the message
  `"A workspace must keep at least one owner"`. The check runs inside the same transaction
  as the write, so two concurrent demotions cannot both succeed.
- Removing a member has side effects on that member's work in the workspace; they are
  listed in §5.12.

### 5.4 Projects and milestones — issue #3

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/workspaces/{id}/projects` | member+ | `?limit=&offset=` | `{items: [Project], total, limit, offset}` | `200`, `400`, `401`, `403`, `404` |
| `POST` | `/api/workspaces/{id}/projects` | owner / manager | `{name, description?, target_deadline?}` | `Project` | `201`, `400`, `401`, `403`, `404` |
| `GET` | `/api/projects/{id}` | member+ | — | `Project` **with `milestones`** | `200`, `401`, `403`, `404` |
| `PATCH` | `/api/projects/{id}` | owner / manager | `{name?, description?, target_deadline?}` | `Project` | `200`, `400`, `401`, `403`, `404` |
| `DELETE` | `/api/projects/{id}` | owner / manager | — | — | `204`, `401`, `403`, `404` |
| `GET` | `/api/projects/{id}/milestones` | member+ | `?limit=&offset=` | `{items: [Milestone], total, limit, offset}` ordered by `target_date ASC, created_at ASC` | `200`, `400`, `401`, `403`, `404` |
| `POST` | `/api/projects/{id}/milestones` | owner / manager | `{title, target_date}` | `Milestone` | `201`, `400`, `401`, `403`, `404` |
| `PATCH` | `/api/milestones/{id}` | owner / manager | `{title?, target_date?}` | `Milestone` | `200`, `400`, `401`, `403`, `404` |
| `DELETE` | `/api/milestones/{id}` | owner / manager | — | — | `204`, `401`, `403`, `404` |

`Project`:

```json
{
  "id": "c3…",
  "workspace_id": "b2…",
  "name": "Q1 Platform",
  "description": "Deliver the Q1 platform roadmap",
  "target_deadline": "2026-03-31T00:00:00Z",
  "task_count": 24,
  "completed_task_count": 9,
  "milestones": [
    { "id": "d4…", "title": "Beta", "target_date": "2026-02-15T00:00:00Z", "task_count": 8 }
  ],
  "created_at": "2026-01-04T10:00:00Z"
}
```

`milestones` is present on `GET /api/projects/{id}` and on `POST`/`PATCH` responses; it is
omitted from the list endpoint to keep the payload small. `GET /api/projects/{id}` embeds
**all** of the project's milestones, unpaginated, ordered by `target_date ASC`.

**Deleting a milestone** (`DELETE /api/milestones/{id}`, `204`) does **not** delete any
task. Every task that referenced it keeps existing with `milestone_id` set to `null`
(`ON DELETE SET NULL`), and the milestone disappears from the project's milestone list and
from the analytics milestone report. See §5.12.

### 5.5 Tasks — issue #2

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/projects/{id}/tasks` | member+ | `TaskCreate` | `TaskDetail` | `201`, `400`, `401`, `403`, `404` |
| `GET` | `/api/tasks/{id}` | member+ | — | `TaskDetail` | `200`, `401`, `403`, `404` |
| `PATCH` | `/api/tasks/{id}` | member+ | `TaskUpdate` | `TaskDetail` | `200`, `400`, `401`, `403`, `404` |
| `DELETE` | `/api/tasks/{id}` | member+ | — | — | `204`, `401`, `403`, `404` |
| `POST` | `/api/tasks/{id}/dependencies` | member+ | `{depends_on_task_id}` | `TaskDetail` | `201`, `400` (self-dependency, cycle, cross-project), `401`, `403`, `404` |
| `DELETE` | `/api/tasks/{id}/dependencies/{depends_on_task_id}` | member+ | — | `TaskDetail` | `200`, `401`, `403`, `404` |
| `POST` | `/api/tasks/{id}/attachments` | member+ | `multipart/form-data`, part `file` | `Attachment` | `201`, `400`, `401`, `403`, `404`, `413` (over `MAX_ATTACHMENT_BYTES`) |
| `GET` | `/api/tasks/{id}/attachments` | member+ | `?limit=&offset=` | `{items: [Attachment], total, limit, offset}` | `200`, `400`, `401`, `403`, `404` |
| `GET` | `/api/attachments/{id}` | member+ | — | `Attachment` | `200`, `401`, `403`, `404` |
| `GET` | `/api/attachments/{id}/content` | member+ | — | the stored bytes with the recorded `Content-Type` | `200`, `401`, `403`, `404` |

`TaskCreate`:

```json
{
  "title": "Design the board API",
  "description": "Group tasks by stage, include card metadata",
  "priority": "high",
  "estimate_hours": 6.0,
  "start_date": "2026-01-06T00:00:00Z",
  "due_date": "2026-01-10T17:00:00Z",
  "milestone_id": "d4…",
  "parent_task_id": null,
  "assignee_ids": ["6f1c…", "9a2b…"]
}
```

Only `title` is required. `priority` defaults to `medium`. `assignee_ids` must all be
members of the project's workspace (`400` otherwise).

**`status` is not a field of `TaskCreate`.** Every new task starts in `todo` (issue #1).
Because request schemas forbid unknown fields, sending `"status"` in a create body returns
`400` with `code: "validation_error"` and
`fields: [{"field": "status", "message": "new tasks always start in todo; use PATCH /api/tasks/{id}/status to move a task"}]`.

`TaskUpdate` accepts any subset of `title`, `description`, `priority`, `estimate_hours`,
`start_date`, `due_date`, `milestone_id`, `assignee_ids` (replaces the whole set),
`parent_task_id`. **`status` is not accepted here either**: sending it returns `400` with
`code: "validation_error"` and
`fields: [{"field": "status", "message": "status is changed with PATCH /api/tasks/{id}/status"}]`.
The response of a successful `PATCH /api/tasks/{id}` is always the full `TaskDetail` of the
updated task, with `status` unchanged.

`milestone_id` on both `TaskCreate` and `TaskUpdate` must reference a milestone of the
task's own project; a milestone from another project (or an unknown id) returns `400` with
`fields: [{"field": "milestone_id", "message": "milestone does not belong to this project"}]`.
`milestone_id: null` clears the link.

`TaskDetail`:

```json
{
  "id": "e5…",
  "project_id": "c3…",
  "milestone_id": "d4…",
  "milestone_title": "Beta",
  "parent_task_id": null,
  "title": "Design the board API",
  "description": "Group tasks by stage, include card metadata",
  "status": "in_progress",
  "priority": "high",
  "estimate_hours": 6.0,
  "logged_hours": 2.5,
  "start_date": "2026-01-06T00:00:00Z",
  "due_date": "2026-01-10T17:00:00Z",
  "completed_at": null,
  "completed_by": null,
  "is_overdue": false,
  "has_blocker": true,
  "assignees": [{ "id": "6f1c…", "display_name": "Ada Lovelace" }],
  "subtasks": [ { "id": "e6…", "title": "Write the OpenAPI schema", "status": "todo", "priority": "medium", "due_date": null, "is_overdue": false, "assignees": [] } ],
  "prerequisites": [ { "id": "e1…", "title": "Define the data model", "status": "completed", "priority": "high" } ],
  "dependents": [ { "id": "e9…", "title": "Build the board UI", "status": "todo", "priority": "medium" } ],
  "attachments": [ { "id": "f1…", "filename": "board.png", "content_type": "image/png", "size_bytes": 20480, "created_at": "2026-01-05T08:00:00Z" } ],
  "comment_count": 4,
  "created_by": "6f1c…",
  "created_at": "2026-01-05T08:00:00Z",
  "updated_at": "2026-01-06T09:12:00Z"
}
```

`subtasks` is nested under the parent (issue #2) and uses the `SubtaskSummary` shape defined
in §5.6. `prerequisites` are the tasks this task depends on; `dependents` are the tasks
that depend on it. `has_blocker` is `true` when the task has at least one comment with
`is_blocker = true`.

`Attachment`:

```json
{
  "id": "f1…",
  "task_id": "e5…",
  "filename": "board.png",
  "content_type": "image/png",
  "size_bytes": 20480,
  "uploaded_by": "6f1c…",
  "created_at": "2026-01-05T08:00:00Z"
}
```

### 5.6 Workflow, board and views — issue #1

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `PATCH` | `/api/tasks/{id}/status` | member+ | `{status, note?}` | `TaskDetail` | `200`, `400` (unknown status), `401`, `403`, `404` |
| `GET` | `/api/projects/{id}/board` | member+ | `?milestone_id=&assignee_id=` | `Board` | `200`, `401`, `403`, `404` |
| `GET` | `/api/projects/{id}/tasks` | member+ | `?view=list\|timeline&sort=due_date\|priority\|status\|created_at&order=asc\|desc&status=&priority=&assignee_id=&milestone_id=&limit=&offset=` | `{items: [TaskCard], total, limit, offset}` | `200`, `400` (unknown `view`/`sort`/`order`), `401`, `403`, `404` |

`PATCH /api/tasks/{id}/status` behaviour:

1. Validates `status` against `TaskStatus` (`400` otherwise).
2. Writes a `task_status_changes` row with `from_status`, `to_status`, `changed_by`,
   `changed_at` and the optional `note`.
3. On `→ under_review`: creates a `review_requested` notification for every assignee **and**
   every workspace `owner`/`manager` of the project's workspace, excluding the actor.
4. On `→ completed`: sets `completed_at = now()`, `completed_by = actor`, clears
   `is_overdue`.
5. On `completed → anything else`: clears `completed_at` and `completed_by`.
6. Recomputes `is_overdue` from `due_date` and the new status.
7. Returns the updated `TaskDetail`.

Any transition between the four stages is allowed (a Kanban board lets you drag a card
anywhere); the audit trail records the path.

`Board`:

```json
{
  "project_id": "c3…",
  "generated_at": "2026-01-06T09:12:00Z",
  "columns": [
    { "status": "todo",          "title": "To Do",       "count": 5, "tasks": [TaskCard] },
    { "status": "in_progress",   "title": "In Progress", "count": 2, "tasks": [TaskCard] },
    { "status": "under_review",  "title": "Under Review","count": 1, "tasks": [TaskCard] },
    { "status": "completed",     "title": "Completed",   "count": 9, "tasks": [TaskCard] }
  ]
}
```

All four columns are always present, in that order, even when empty. Only top-level tasks
(`parent_task_id IS NULL`) appear as cards; subtasks are carried inside the card's
`subtasks` array. Cards are ordered by `due_date ASC NULLS LAST, priority DESC, created_at ASC`.

**`TaskCard` — one shape for the board, the list and the timeline.**

```json
{
  "id": "e5…",
  "project_id": "c3…",
  "title": "Design the board API",
  "status": "in_progress",
  "priority": "high",
  "start_date": "2026-01-06T00:00:00Z",
  "due_date": "2026-01-10T17:00:00Z",
  "is_overdue": false,
  "assignees": [{ "id": "6f1c…", "display_name": "Ada Lovelace" }],
  "milestone_id": "d4…",
  "milestone_title": "Beta",
  "estimate_hours": 6.0,
  "logged_hours": 2.5,
  "subtask_count": 3,
  "completed_subtask_count": 1,
  "subtasks": [
    { "id": "e6…", "title": "Write the OpenAPI schema", "status": "todo", "priority": "medium", "due_date": null, "is_overdue": false, "assignees": [] }
  ],
  "attachment_count": 1,
  "attachments": [
    { "id": "f1…", "filename": "board.png", "content_type": "image/png", "size_bytes": 20480, "created_at": "2026-01-05T08:00:00Z" }
  ],
  "comment_count": 4,
  "has_blocker": true
}
```

- `subtasks` is the inlined list of the card's subtasks, each a `SubtaskSummary`
  (`id`, `title`, `status`, `priority`, `due_date`, `is_overdue`, `assignees`), ordered by
  `created_at ASC`. `subtask_count` and `completed_subtask_count` are the derived counts
  (`len(subtasks)` and the number of them with `status = "completed"`).
- `attachments` is the inlined list of the task's attachments, each
  `{id, filename, content_type, size_bytes, created_at}`, ordered by `created_at ASC`.
  `attachment_count` is `len(attachments)`. This is what issue #2's "attachments are listed
  on the task card" is served from — no second request is needed.
- `start_date` is never `null`: when the task has no explicit `start_date`, the card
  carries the UTC date of `created_at` at `00:00:00Z`, so the timeline can place every task
  on a bar without a special case.

**The three views return the same `TaskCard` objects.** `view` changes only the default
sort order and how the client renders the list; there is no view-specific payload.

| `view` | Default `sort` | Default `order` | Notes |
| --- | --- | --- | --- |
| `list` (default) | `due_date` | `asc` | Flat, sortable list. Subtasks are already inlined on each card. |
| `timeline` | `due_date` | `asc` | Same cards; the client places each one on the calendar from `start_date` → `due_date`. |

`priority` sorts `critical > high > medium > low` (a `CASE` expression, not alphabetical).
`status` sorts in workflow order `todo < in_progress < under_review < completed`.
`due_date` sorts `NULLS LAST` for `asc` and `NULLS FIRST` for `desc`. `created_at` sorts
newest-first when `order=desc`.

### 5.7 Comments, mentions, blockers and approvals — issue #7

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/tasks/{id}/comments` | member+ | `{body, is_blocker?}` | `Comment` | `201`, `400` (empty or > 5000 chars), `401`, `403`, `404` |
| `GET` | `/api/tasks/{id}/comments` | member+ | `?limit=&offset=` | `{items: [Comment], total, limit, offset}` **oldest first** | `200`, `400`, `401`, `403`, `404` |
| `POST` | `/api/tasks/{id}/approve` | member+ | `{note?}` | `TaskDetail` | `200`, `401`, `403`, `404`, `409` (task is not `under_review`) |

`Comment`:

```json
{
  "id": "a1…",
  "task_id": "e5…",
  "author": { "id": "6f1c…", "display_name": "Ada Lovelace" },
  "body": "Blocked on the staging credentials @grace",
  "is_blocker": true,
  "mentions": [{ "id": "9a2b…", "display_name": "Grace Hopper" }],
  "created_at": "2026-01-06T09:12:00Z"
}
```

**Mention parsing.** The body is scanned with the regular expression
`(?<![\w@])@([A-Za-z0-9._-]{2,64})`. Each captured handle is resolved against the members
of the task's project workspace, **excluding the comment author**, using this rule:

1. A member **matches** the handle when the handle equals, case-insensitively, either the
   local part of the member's email (`ada` for `ada@example.com`) or the member's
   `display_name` with all whitespace removed (`gracehopper` for `Grace Hopper`).
2. The handle resolves to the **set** of all matching members.
3. If the set is empty, the handle is ignored silently — it is not an error and creates no
   notification.
4. If the set has one member, that member is notified.
5. **If the set has more than one member, every member in the set is notified** — one
   `mention` notification each — and all of them appear in `Comment.mentions`. No member is
   ever picked arbitrarily and the outcome does not depend on row order.

A member is notified **at most once per comment**, even if they are mentioned several times
or matched by several different handles. The author is never notified about their own
mention. Mentions are resolved once, at comment-creation time, and stored in
`comment_mentions`, so later membership changes never rewrite the history of a comment.

**Plain-text rendering.** Comment bodies are stored verbatim and returned as JSON strings.
The frontend renders them as text nodes (React escapes by default) — never with
`dangerouslySetInnerHTML` — so `<script>` in a comment is displayed literally and never
executed. The API never returns HTML.

**Blockers.** `is_blocker: true` marks the comment; `GET /api/tasks/{id}` then reports
`has_blocker: true` and the board card shows a blocker indicator. A blocker is considered
resolved for the status report once the task is `completed`.

**Quick approval.** `POST /api/tasks/{id}/approve` requires the task to be in
`under_review` (`409` otherwise). It records a `task_approvals` row, moves the task to
`completed` through the same code path as `PATCH /status` (so `completed_at`,
`completed_by`, the audit row and the `is_overdue` recomputation all happen), and notifies
the task's assignees and creator with `approval_recorded`.

### 5.8 Time tracking — issue #5

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/tasks/{id}/time-entries` | member+ | `{hours, entry_date?, note?}` | `TimeEntry` | `201`, `400` (`hours <= 0`, `hours > 24`, bad date), `401`, `403`, `404` |
| `GET` | `/api/tasks/{id}/time-entries` | member+ | `?limit=&offset=` | `{items: [TimeEntry], total, limit, offset, total_hours}` | `200`, `400`, `401`, `403`, `404` |
| `DELETE` | `/api/time-entries/{id}` | owner of the entry, or workspace owner/manager | — | — | `204`, `401`, `403`, `404` |
| `POST` | `/api/tasks/{id}/timer/start` | member+ | — | `Timer` | `201`, `401`, `403`, `404` |
| `POST` | `/api/tasks/{id}/timer/stop` | member+ | — | `{timer, time_entry}` | `200`, `401`, `403`, `404`, `409` (no running timer for this task) |
| `GET` | `/api/timers/active` | any authenticated | — | `{timer: Timer \| null}` | `200`, `401` |

`TimeEntry`:

```json
{
  "id": "b7…",
  "task_id": "e5…",
  "user": { "id": "6f1c…", "display_name": "Ada Lovelace" },
  "entry_date": "2026-01-06",
  "hours": 1.5,
  "note": "Paired on the board API",
  "source": "manual",
  "created_at": "2026-01-06T17:30:00Z"
}
```

`Timer`:

```json
{
  "id": "c8…",
  "task_id": "e5…",
  "user_id": "6f1c…",
  "started_at": "2026-01-06T09:00:00Z",
  "stopped_at": null,
  "elapsed_seconds": 1840,
  "stopped_previous": false
}
```

`stopped_previous` is a boolean that is part of the `Timer` object everywhere it is
returned. It is `true` **only** on the `Timer` returned by `POST /api/tasks/{id}/timer/start`
when that call stopped a previously running timer for the caller; it is `false` on
`GET /api/timers/active`, on the `timer` inside the `POST /api/tasks/{id}/timer/stop`
response, and on a start that had no previous timer to stop.

**Timer rules.**

- A user has at most one running timer (partial unique index on `user_id` where
  `stopped_at IS NULL`).
- `POST /api/tasks/{id}/timer/start` while the caller already has a running timer **stops
  the previous timer first** — creating its `time_entry` with the elapsed duration — and
  then starts the new one. The response then carries `"stopped_previous": true`. This
  satisfies "starting a second timer for the same user stops or rejects the first" without
  losing recorded effort.
- `POST /api/tasks/{id}/timer/stop` computes
  `hours = round_half_up(elapsed_seconds / 3600, 2)`, with a floor of `0.01` so that a timer
  stopped after a few seconds still produces a valid entry, and writes a `time_entry` with
  `source = "timer"` and `entry_date` = the UTC date the timer started.
- `total_hours` on `GET /api/tasks/{id}/time-entries` is the sum of `hours` over **all**
  entries for the task, not just the returned page.

### 5.9 Notifications — issue #1

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/notifications` | any authenticated | `?unread_only=true\|false&limit=&offset=` | `{items: [Notification], total, unread_count, limit, offset}` **newest first** | `200`, `400`, `401` |
| `POST` | `/api/notifications/{id}/read` | owner of the notification | — | `Notification` | `200`, `401`, `404` (not the caller's) |
| `POST` | `/api/notifications/read-all` | any authenticated | — | `{updated: 7}` | `200`, `401` |

`Notification`:

```json
{
  "id": "d9…",
  "type": "review_requested",
  "title": "Review requested: Design the board API",
  "body": "Ada Lovelace moved the task to Under Review",
  "task_id": "e5…",
  "project_id": "c3…",
  "created_at": "2026-01-06T09:12:00Z",
  "read_at": null
}
```

`unread_count` is the number of unread notifications for the caller across the whole
filtered set, not just the page. `POST /api/notifications/{id}/read` is idempotent: marking
already-read notification returns `200` with the existing `read_at`.

### 5.10 Analytics and reports — issue #8

All four endpoints require effective workspace role `owner` or `manager`; a plain `member`
gets `403`. Every query is scoped by `project_id` and joins through
`projects.workspace_id`, so data from another workspace can never appear in the response.

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/projects/{id}/analytics/workload` | owner / manager | — | `WorkloadReport` | `200`, `401`, `403`, `404` |
| `GET` | `/api/projects/{id}/analytics/velocity` | owner / manager | `?period=day\|week\|month&buckets=` | `VelocityReport` | `200`, `400` (bad period or bucket count), `401`, `403`, `404` |
| `GET` | `/api/projects/{id}/analytics/milestones` | owner / manager | — | `MilestoneReport` | `200`, `401`, `403`, `404` |
| `GET` | `/api/projects/{id}/reports/status` | owner / manager | `?format=json\|csv&since=&until=` | `StatusReport` or `text/csv` | `200`, `400`, `401`, `403`, `404` |

The exact shapes and the maths are in §7.

### 5.11 Jobs — issue #5

| Method | Path | Auth / role | Request | Response | Codes |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/jobs/deadline-alerts` | global `admin` | `{now?}` (ISO-8601, defaults to the current UTC time) | `{reminders_created, overdue_flagged, overdue_notifications_created, skipped_duplicates, ran_at}` | `200`, `400`, `401`, `403` |

This endpoint runs the same sweep as the scheduled job, synchronously, and is what the
acceptance tests use to prove the reminder, overdue and idempotency criteria without
waiting for the scheduler.

### 5.12 Deletion and removal side effects

Every destructive operation has a defined, deterministic effect on the rows and files that
depend on it. Nothing is left dangling and no orphan file is left on disk.

| Operation | Effect |
| --- | --- |
| `DELETE /api/milestones/{id}` | The milestone row is deleted. **No task is deleted.** Every task that referenced it keeps existing with `milestone_id = null` (`ON DELETE SET NULL`). The milestone disappears from `GET /api/projects/{id}`, from `GET /api/projects/{id}/milestones` and from the analytics milestone report. |
| `DELETE /api/tasks/{id}` (a parent task) | The task **and all of its subtasks** are deleted (`parent_task_id` FK is `ON DELETE CASCADE`). For each deleted task, its `task_assignees`, `task_dependencies` (in both directions), `task_attachments`, `comments` (and their `comment_mentions`), `time_entries`, `timers`, `task_status_changes` and `task_approvals` rows are deleted by cascade. The stored attachment files are removed from `ATTACHMENT_DIR`. Notifications that pointed at the deleted tasks are **kept** with `task_id = null` (`ON DELETE SET NULL`), so the notification history is not rewritten. Returns `204`. |
| `DELETE /api/tasks/{id}` (a subtask) | Only that subtask and its own dependents-by-cascade rows are deleted; the parent task is untouched. |
| `DELETE /api/projects/{id}` | Cascades to the project's milestones, tasks (and everything under them, as above) and their attachment files. Notifications that pointed at the project or its tasks are kept with `project_id = null` / `task_id = null`. Returns `204`. |
| `DELETE /api/workspaces/{id}` | Cascades to `workspace_members`, the workspace's projects, and everything under them, plus their attachment files. Notifications are kept with `project_id = null` / `task_id = null`. Returns `204`. |
| `DELETE /api/workspaces/{id}/members/{user_id}` | The membership row is deleted. In addition: (a) the removed user's `task_assignees` rows **for tasks in that workspace's projects** are deleted, so they are no longer assigned to work they cannot see; (b) any running timer the user has on a task in that workspace is stopped and converted into a `time_entry` with `source = "timer"`, so no effort is lost and no orphan running timer remains; (c) their existing `time_entries`, `comments`, `task_attachments`, `task_status_changes` and `task_approvals` rows are **kept** — they are history; (d) their notifications are kept; (e) the user account itself is not deleted and their memberships in other workspaces are untouched. Returns `204`. |
| `DELETE /api/time-entries/{id}` | Only the entry is deleted; the task's `logged_hours` totals and the analytics recompute on the next read. Returns `204`. |
| `PATCH /api/users/{id}` with `is_active: false` | The user can no longer authenticate (`401` on every request with their token). Their memberships, assignments, time entries and comments are kept. |

---

## 6. Screens and client-side routes

| Route | Screen | Issue |
| --- | --- | --- |
| `/signin` | Sign-in form: email + password, inline validation, server errors shown inline, token stored in `localStorage` so the session survives a reload. | #6 |
| `/signup` | Sign-up form: display name, email, password (min 8 chars, confirmed). | #6 |
| `/` | Workspace overview: only the caller's workspaces, plus a create-workspace form. | #6 |
| `/workspaces/:workspaceId` | Projects list (with target deadlines), create-project form, milestones per project, and the **members panel** (list with roles, invite by email, change role, remove). Owner/manager actions are hidden for plain members. | #6 |
| `/projects/:projectId` | Project workspace. `?view=board` (default), `?view=list`, `?view=timeline`. | #10 |
| `/projects/:projectId/tasks/:taskId` | Task drawer over the board: description, subtasks, dependencies, attachments, logged hours, comment thread, blocker toggle, approve button, timer. | #10 |
| `/projects/:projectId/analytics` | Team analytics dashboard: workload, velocity, milestone progress, status report + CSV download. | #9 |
| `/notifications` | Notification centre, newest first, mark-as-read. | #1 |

**Board behaviour (issue #10).** Four columns — To Do, In Progress, Under Review, Completed.
Dragging a card to another column applies the move optimistically, calls
`PATCH /api/tasks/{id}/status`, and on failure restores the card to its original column and
shows an error toast. On a narrow viewport the columns scroll horizontally and cards stay
tappable (drag is disabled below 640 px; the card's status menu is used instead).

**Analytics dashboard (issue #9).** Every panel has explicit loading, empty and error
states — a failed request renders an `ErrorState` with a retry button, never a blank
screen. The velocity chart has a day/week/month switch that refetches with the new
`period`. The status report panel has a "Download CSV" button that requests
`/api/projects/{id}/reports/status?format=csv` and triggers a download of the returned blob.

**Role-aware UI.** `useAuth()` exposes the caller's effective workspace role (from
`Workspace.role`, which is always `owner`, `manager` or `member`). `<RoleGate min="manager">`
hides or disables actions the role does not allow. This is a convenience only: the API
enforces the same rules, and a `403` is caught by the API client and surfaced as a readable
message rather than a crash.

---

## 7. Analytics computation rules

All analytics are computed in SQL where possible and in Python for the weighted milestone
maths. Every query filters `tasks.project_id = :project_id`; the project is resolved
through the caller's workspace membership before any aggregation runs.

**Rounding and thresholds.** Every derived number is rounded with `ROUND_HALF_UP`
(`Decimal(x).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)`) to the precision
stated below, and every threshold comparison is evaluated on the **rounded value that the
API returns**. A client therefore never sees `capacity_ratio: 1.00` with
`over_capacity: true`, or `completion_percent: 100.0` with `is_overdue: true`.

**Day arithmetic.** `days_overdue` and `days_until_due` are whole-day differences between
**UTC calendar dates**, computed against the request's `now` (or the job's `now`):

```
days_overdue    = max(0, (now_utc.date() - due_date_utc.date()).days)
days_until_due  = max(0, (due_date_utc.date() - now_utc.date()).days)
```

Both are integers. A task due today has `days_until_due = 0`; a task that went overdue
earlier today has `days_overdue = 0`; a task due yesterday has `days_overdue = 1`.

### 7.1 Workload — `GET /api/projects/{id}/analytics/workload`

For every member of the project's workspace (including members with no tasks, so a manager
can see who is idle):

| Field | Definition |
| --- | --- |
| `active_task_count` | Count of tasks in the project assigned to the member whose `status != 'completed'`. A task with several assignees counts once for each of them. |
| `assigned_estimated_hours` | `SUM(COALESCE(estimate_hours, 0))` over the same active tasks. |
| `logged_hours` | `SUM(time_entries.hours)` over the same active tasks, for entries by that member. |
| `remaining_estimated_hours` | `MAX(assigned_estimated_hours - logged_hours, 0)`. |
| `weekly_capacity_hours` | `users.weekly_capacity_hours` (default `40.00`, always `> 0` by column constraint). |
| **`capacity_ratio`** | `round_half_up(assigned_estimated_hours / weekly_capacity_hours, 2)`. `0.0` when the member has no active tasks. |
| `over_capacity` | `capacity_ratio > 1.0`, evaluated on the **rounded** `capacity_ratio`. |
| `upcoming_deadlines` | Up to 5 active tasks assigned to the member with `due_date` between `now` and `now + UPCOMING_DEADLINE_DAYS` (default 7), ordered by `due_date ASC`. Each entry carries `task_id`, `title`, `due_date`, `priority`, `status`, `days_until_due`. |

`capacity_ratio` is a **point-in-time load measure**: it compares the total estimated
effort currently assigned to a person against one week of their capacity. It is not
windowed to the current calendar week, because a task due in three weeks still consumes
capacity today. A ratio above `1.0` means the person is committed beyond one week of
capacity and the dashboard shows an over-capacity indicator.

The denominator is guaranteed non-zero: `users.weekly_capacity_hours` carries a
`CHECK (weekly_capacity_hours > 0 AND weekly_capacity_hours <= 168)` constraint and both
endpoints that write it (`PATCH /api/users/me`, `PATCH /api/users/{id}`) reject a value
`<= 0` or `> 168` with `400` (§5.2). There is therefore no division-by-zero path and no
special case for a zero capacity.

Members are ordered by `capacity_ratio DESC, display_name ASC`.

```json
{
  "project_id": "c3…",
  "generated_at": "2026-01-06T09:12:00Z",
  "members": [
    {
      "user_id": "6f1c…",
      "display_name": "Ada Lovelace",
      "email": "ada@example.com",
      "workspace_role": "member",
      "active_task_count": 4,
      "assigned_estimated_hours": 26.0,
      "logged_hours": 11.5,
      "remaining_estimated_hours": 14.5,
      "weekly_capacity_hours": 40.0,
      "capacity_ratio": 0.65,
      "over_capacity": false,
      "upcoming_deadlines": [
        {
          "task_id": "e5…",
          "title": "Design the board API",
          "due_date": "2026-01-10T17:00:00Z",
          "priority": "high",
          "status": "in_progress",
          "days_until_due": 4
        }
      ]
    }
  ]
}
```

### 7.2 Velocity — `GET /api/projects/{id}/analytics/velocity?period=day|week|month`

**Buckets.** All bucket boundaries are UTC.

| `period` | Default bucket count | Bucket definition | `label` |
| --- | --- | --- | --- |
| `day` | 14 | One calendar day, ending with today. | `2026-01-06` |
| `week` | 12 | ISO week, Monday 00:00 → Sunday 23:59:59, ending with the current week. | `2026-W02` |
| `month` | 12 | Calendar month, ending with the current month. | `2026-01` |

`?buckets=N` overrides the count (`1 ≤ N ≤ 52`, `400` otherwise). The window always ends
with the current bucket, so the last bucket is partial.

**Per-bucket counts.**

- `completed_count` — tasks in the project with `completed_at` inside the bucket
  (`bucket_start <= completed_at < bucket_end`).
- `pending_count` — tasks in the project that were **open at the end of the bucket**:
  `created_at < bucket_end AND (completed_at IS NULL OR completed_at >= bucket_end)`.
  This is a snapshot, so `pending_count` on the last bucket is the current open backlog.

**Project totals.** `completed_total` is the number of tasks completed inside the whole
window; `pending_total` is the number of tasks open at the end of the last bucket;
`average_completed_per_bucket` is `round_half_up(completed_total / bucket_count, 2)`.

**Per-member series.** The same computation, restricted to tasks assigned to that member.
A task with several assignees contributes to each assignee's series, so the member series
do not sum to the project series — the project series counts each task once.

```json
{
  "project_id": "c3…",
  "period": "week",
  "from": "2025-10-20",
  "to": "2026-01-11",
  "buckets": [
    { "bucket_start": "2025-10-20", "bucket_end": "2025-10-27", "label": "2025-W43", "completed_count": 3, "pending_count": 12 }
  ],
  "project": { "completed_total": 42, "pending_total": 12, "average_completed_per_bucket": 3.5 },
  "members": [
    {
      "user_id": "6f1c…",
      "display_name": "Ada Lovelace",
      "buckets": [ { "bucket_start": "2025-10-20", "bucket_end": "2025-10-27", "label": "2025-W43", "completed_count": 1, "pending_count": 4 } ],
      "completed_total": 10,
      "pending_total": 4,
      "average_completed_per_bucket": 0.83
    }
  ]
}
```

### 7.3 Milestone progress — `GET /api/projects/{id}/analytics/milestones`

A milestone's tasks are all tasks in the project with `milestone_id = milestone.id`,
including subtasks (a subtask inherits its parent's milestone when it is created without
one). For each task `t`:

```
weight(t)            = estimate_hours(t)  if estimate_hours(t) > 0  else 1.0
status_component(t)  = 1.0  if status(t) == "completed"  else 0.0
hours_component(t)   = clamp(logged_hours(t) / estimate_hours(t), 0, 1)
                       if estimate_hours(t) > 0  else 0.0
progress(t)          = 1.0  if status(t) == "completed"
                       else 0.5 * status_component(t) + 0.5 * hours_component(t)
```

Because `status_component` is `0` for a task that is not completed, a task in flight scores
`0.5 × hours_component` — half its weight for the effort already logged, the other half
reserved for actually finishing it. A completed task always scores its full weight,
regardless of how many hours were logged.

```
completion_percent = round_half_up( 100 * Σ(weight(t) * progress(t)) / Σ(weight(t)), 1 )
```

`completion_percent` is `0.0` when the milestone has no tasks. `weighted_progress` is the
numerator `Σ(weight(t) * progress(t))` and `total_weight` the denominator, both exposed so
the dashboard can show the underlying numbers.

```json
{
  "project_id": "c3…",
  "generated_at": "2026-01-06T09:12:00Z",
  "milestones": [
    {
      "milestone_id": "d4…",
      "title": "Beta",
      "target_date": "2026-02-15T00:00:00Z",
      "task_count": 8,
      "completed_task_count": 3,
      "total_weight": 34.0,
      "weighted_progress": 12.4,
      "completion_percent": 36.5,
      "estimated_hours": 34.0,
      "logged_hours": 15.0,
      "is_overdue": false
    }
  ]
}
```

**`is_overdue` threshold.** `is_overdue` is `true` when **both** `target_date < now` **and**
`completion_percent < 100.0`, where `completion_percent` is the **rounded, serialised**
value (1 decimal place). A milestone whose unrounded progress is `99.96` rounds to `100.0`
and is therefore **not** overdue; a milestone at `99.9` is. This keeps the flag consistent
with the number the dashboard displays. Milestones are returned ordered by
`target_date ASC`.

### 7.4 Status report — `GET /api/projects/{id}/reports/status`

Query parameters: `since` and `until` (ISO-8601 dates, both optional). Defaults:
`until = now`, `since = until - 7 days`. The window applies to the `completed` and
`blockers` sections; `delayed` is always a snapshot of everything currently overdue.

- **`completed`** — tasks with `status = 'completed'` and `completed_at` inside the window.
- **`delayed`** — tasks with `status != 'completed'` and `due_date < now`, ordered by
  `due_date ASC`, each with `days_overdue` (formula in §7).
- **`blockers`** — comments with `is_blocker = true` created inside the window on tasks
  that are not `completed`, ordered newest first.

```json
{
  "project_id": "c3…",
  "project_name": "Q1 Platform",
  "generated_at": "2026-01-06T09:12:00Z",
  "window": { "since": "2025-12-30T00:00:00Z", "until": "2026-01-06T09:12:00Z" },
  "summary": {
    "completed_count": 5,
    "delayed_count": 2,
    "blocker_count": 1,
    "total_estimated_hours": 120.0,
    "total_logged_hours": 64.5
  },
  "completed": [
    { "task_id": "e1…", "title": "Define the data model", "milestone": "Beta", "assignees": ["Ada Lovelace"], "completed_at": "2026-01-02T15:00:00Z", "logged_hours": 5.5 }
  ],
  "delayed": [
    { "task_id": "e5…", "title": "Design the board API", "milestone": "Beta", "assignees": ["Ada Lovelace"], "due_date": "2026-01-04T17:00:00Z", "days_overdue": 2, "status": "in_progress", "priority": "high" }
  ],
  "blockers": [
    { "comment_id": "a1…", "task_id": "e5…", "task_title": "Design the board API", "author": "Ada Lovelace", "body": "Blocked on the staging credentials", "created_at": "2026-01-05T11:00:00Z" }
  ]
}
```

#### CSV export

`?format=csv` returns the same report as `text/csv; charset=utf-8` with

```
Content-Disposition: attachment; filename="taskaty-status-<project-slug>-<YYYY-MM-DD>.csv"
```

**`<project-slug>`** is derived from the project name: lower-case it, replace every run of
characters outside `[a-z0-9]` with a single `-`, strip leading and trailing `-`, truncate to
60 characters, and use `project` if the result is empty. `Q1 Platform` → `q1-platform`;
`R&D / 2026` → `r-d-2026`. `<YYYY-MM-DD>` is the UTC date of `generated_at`.

The header row is fixed and every column is defined for every row type:

```
section,task_id,title,status,priority,assignees,due_date,completed_at,estimate_hours,logged_hours,milestone,detail
```

| Column | `completed` row | `delayed` row | `blocker` row |
| --- | --- | --- | --- |
| `section` | `completed` | `delayed` | `blocker` |
| `task_id` | the task's id | the task's id | the id of the task the comment belongs to |
| `title` | the task's title | the task's title | the title of the task the comment belongs to |
| `status` | `completed` | the task's current status | the current status of the task the comment belongs to |
| `priority` | the task's priority | the task's priority | the priority of the task the comment belongs to |
| `assignees` | `;`-separated display names of the task's assignees, ordered by `display_name ASC` | same | same |
| `due_date` | the task's `due_date` (ISO-8601 UTC) or empty | the task's `due_date` | the task's `due_date` or empty |
| `completed_at` | the task's `completed_at` | empty | empty (a blocker row is only emitted for a task that is not `completed`) |
| `estimate_hours` | the task's `estimate_hours` to 2 decimals, or empty | same | same |
| `logged_hours` | the task's total logged hours to 2 decimals (`0.00` when none) | same | same |
| `milestone` | the task's milestone title, or empty | same | same |
| `detail` | empty | `days_overdue` as an integer, e.g. `2` | the comment body |

Formatting rules:

- An undefined value is an **empty string**, never the literal `null`.
- Dates are ISO-8601 UTC with a `Z` suffix (`2026-01-04T17:00:00Z`).
- Hours use `.` as the decimal separator, exactly 2 decimals, no thousands separator.
- `assignees` is `;`-separated with no spaces around the separator.
- Fields containing a comma, a double quote or a newline are quoted per RFC 4180 with `"`
  doubled.
- Rows are emitted in the order completed → delayed → blocker, each section sorted as in
  the JSON.
- The file starts with a UTF-8 BOM so spreadsheet tools detect the encoding.

---

## 8. Deadline-alert job

### 8.1 What it does

`app/jobs/deadline_alerts.py` exposes `run_deadline_alerts(session, now=None) -> AlertRunResult`
and a CLI:

```bash
python -m app.jobs.deadline_alerts [--now 2026-01-06T09:00:00Z] [--dry-run]
```

One run performs two sweeps over every task in the database:

**Sweep 1 — deadline reminders.** For each task with `status != 'completed'` and
`due_date` in `[now, now + REMINDER_WINDOW_HOURS]` (default 24 h): create a
`deadline_reminder` notification for **each assignee** of the task.

**Sweep 2 — overdue alerts.** For each task with `status != 'completed'` and
`due_date < now`: set `is_overdue = true` and create an `overdue` notification for **each
workspace `owner` and `manager`** of the project's workspace (the project's managers).

A task that is completed, or whose `due_date` is moved into the future, has `is_overdue`
cleared by the task write path, so the flag never goes stale.

### 8.2 Idempotency rule

Every notification the job creates carries a deterministic, **recipient-scoped**
`dedupe_key`:

```
deadline_reminder:{task_id}:{user_id}:{run_date}
overdue:{task_id}:{user_id}:{run_date}
```

where `user_id` is the **recipient** of that notification and `run_date` is the UTC calendar
date of the run (`now.date().isoformat()`). `notifications.dedupe_key` has a **UNIQUE**
index, and inserts go through `INSERT … ON CONFLICT (dedupe_key) DO NOTHING` (SQLite:
`INSERT OR IGNORE`), so:

- **Every recipient gets their own notification.** A task with three assignees produces
  three `deadline_reminder` rows with three distinct keys; a workspace with two owners and
  one manager produces three `overdue` rows. The UNIQUE index never collapses recipients
  into one.
- Running the job twice on the same day creates **no duplicate notifications** for the same
  task, recipient and day — the second run reports them in `skipped_duplicates`.
- A task that stays overdue produces one new notification per recipient per day, which is
  the intended daily nudge rather than a bug.
- The rule holds across replicas and across a restart, because it is enforced by the
  database, not by in-process state.

`is_overdue` is a plain boolean assignment, so re-running the sweep is naturally
idempotent.

`AlertRunResult`:

```json
{
  "reminders_created": 3,
  "overdue_flagged": 2,
  "overdue_notifications_created": 2,
  "skipped_duplicates": 5,
  "ran_at": "2026-01-06T09:00:00Z"
}
```

`reminders_created` and `overdue_notifications_created` count **rows actually inserted**;
`skipped_duplicates` counts the inserts the UNIQUE index rejected.

### 8.3 Scheduling

The job runs in-process, started from the FastAPI lifespan hook when
`ALERT_SCHEDULER_ENABLED=true` (default `true` in production, `false` in tests). An asyncio
task sleeps `ALERT_INTERVAL_SECONDS` (default `900`, i.e. every 15 minutes) and calls the
sweep in a worker thread with its own database session. The first run happens
`ALERT_INITIAL_DELAY_SECONDS` (default `30`) after startup so the container's health check
is not delayed.

Because the dedupe rule lives in the database, running the scheduler in every replica is
safe: concurrent runs converge on the same set of notifications. No external scheduler,
broker or worker process is required, which keeps the product a single container.

`POST /api/jobs/deadline-alerts` (global `admin`) runs the same function synchronously and
returns the `AlertRunResult`; the acceptance tests use it to assert the reminder, overdue
and idempotency criteria deterministically.

---

## 9. Real-time approach

**v1.0.0 ships with polling, not WebSockets.** The board, list, timeline and task drawer
refetch on mount, on window focus, and every `VITE_POLL_INTERVAL_MS` (default `20000` ms)
while the tab is visible; the notification bell polls every `30000` ms. Drag-and-drop is
optimistic with rollback, so the board feels instant for the person doing the dragging and
converges within one poll interval for everyone else.

This is a deliberate scope decision:

- The acceptance criteria in issues #1, #10 and #12 are all satisfiable with
  request/response; none of them require a push channel.
- Polling needs no connection state, no sticky sessions and no extra infrastructure, so the
  product stays a single stateless container that scales horizontally.
- The polling interval is a single constant, so the cost is bounded and tunable.

**Designed, not built, for v1.1.0:** a Server-Sent Events stream at
`GET /api/projects/{id}/events` (bearer token in the `Authorization` header, `text/event-stream`,
events `task.created`, `task.updated`, `task.status_changed`, `comment.created`,
`notification.created`). The service layer already funnels every mutation through a small
`publish(project_id, event)` hook that is a no-op in v1.0.0, so adding the SSE endpoint
later is additive and does not change the REST contract. WebSockets are not planned: the
traffic is one-directional server → client.

---

## 10. File layout

```
taskaty/
├── app/                          # backend (Python 3.12, FastAPI)
│   ├── main.py                   # create_app(), router mounting, SPA static mount, lifespan
│   ├── config.py                 # Settings
│   ├── db.py                     # engine, SessionLocal, get_db, Base
│   ├── security.py               # Argon2 hashing, JWT, current_user dependency
│   ├── errors.py                 # ApiError + exception handlers (error envelope)
│   ├── models/                   # SQLAlchemy ORM entities
│   │   ├── __init__.py
│   │   ├── user.py
│   │   ├── workspace.py
│   │   ├── project.py
│   │   ├── task.py
│   │   ├── comment.py
│   │   ├── time_entry.py
│   │   └── notification.py
│   ├── schemas/                  # Pydantic v2 request/response models
│   │   ├── auth.py, user.py, workspace.py, project.py, task.py,
│   │   ├── comment.py, time_entry.py, notification.py, analytics.py, common.py
│   ├── api/                      # HTTP routers (thin)
│   │   ├── __init__.py
│   │   ├── auth.py, users.py, workspaces.py, projects.py, tasks.py,
│   │   ├── comments.py, time_entries.py, notifications.py, analytics.py,
│   │   ├── jobs.py, health.py
│   ├── services/                 # business logic
│   │   ├── rbac.py, tasks.py, board.py, comments.py, mentions.py,
│   │   ├── time_tracking.py, notifications.py, analytics.py, reports.py,
│   │   ├── attachments.py, bootstrap.py, events.py
│   └── jobs/
│       ├── deadline_alerts.py    # sweep + CLI
│       └── scheduler.py          # asyncio loop
├── migrations/                   # Alembic
│   ├── env.py
│   └── versions/
├── frontend/                     # React + TypeScript + Vite
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json         # committed; `npm ci` in CI and in the Dockerfile requires it
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── vitest.config.ts
│   └── src/
│       ├── main.tsx, App.tsx, router.tsx
│       ├── api/                  # typed fetch client, one module per resource
│       ├── auth/                 # AuthProvider, useAuth, RequireAuth
│       ├── pages/
│       ├── components/
│       │   ├── board/, task/, analytics/, ui/
│       └── styles/
├── tests/                        # every test lives here
│   ├── conftest.py               # app + database fixtures, auth helpers
│   ├── backend/                  # pytest: unit + API tests, one file per issue
│   │   ├── test_auth_rbac.py
│   │   ├── test_bootstrap_admin.py
│   │   ├── test_workspaces.py
│   │   ├── test_tasks.py
│   │   ├── test_workflow_board.py
│   │   ├── test_comments.py
│   │   ├── test_time_tracking.py
│   │   ├── test_deadline_alerts.py
│   │   ├── test_analytics.py
│   │   ├── test_reports_csv.py
│   │   └── test_health_and_migrations.py
│   ├── frontend/                 # vitest + @testing-library/react
│   │   ├── setup.ts
│   │   ├── helpers.ts
│   │   ├── auth.test.tsx
│   │   ├── workspaces.test.tsx
│   │   ├── board.test.tsx
│   │   ├── analytics.test.tsx
│   │   └── lockfile.test.ts
│   ├── acceptance/               # issue #12 end-to-end API scenarios
│   │   ├── conftest.py
│   │   ├── support.py
│   │   ├── test_scenario_1_onboarding.py
│   │   ├── test_scenario_2_task_lifecycle.py
│   │   ├── test_scenario_3_collaboration.py
│   │   ├── test_scenario_4_time_tracking.py
│   │   ├── test_scenario_5_analytics.py
│   │   ├── test_scenario_6_rbac.py
│   │   └── test_suite_contract.py
│   └── container/                # smoke suite against a running server (§11.4)
│       ├── README.md
│       ├── conftest.py
│       ├── smoke_support.py
│       ├── test_smoke_journey.py
│       ├── test_smoke_frontend.py
│       └── test_container_suite_contract.py
├── scripts/
│   ├── test                      # runs every suite (see §11.3)
│   └── smoke                     # runs the container smoke suite against a base URL (§11.4)
├── docs/
│   └── architecture.md           # this document
├── Dockerfile
├── docker-entrypoint.sh          # runs `alembic upgrade head`, then execs the CMD
├── .dockerignore
├── alembic.ini
├── requirements.txt              # runtime dependencies
├── requirements-dev.txt          # test + lint dependencies
├── pyproject.toml                # pytest + ruff configuration
└── .github/workflows/
    ├── ci.yml
    └── cd.yml
```

**`frontend/package-lock.json` is committed and must stay in sync with
`frontend/package.json`.** Both `scripts/test` and the Dockerfile's frontend stage run
`npm ci`, which fails outright if the lockfile is missing or out of date. Regenerate it
with `npm --prefix frontend install` whenever a dependency changes, and commit it in the
same change.

**Where work happens.** Backend endpoints, services, models and migrations live in `app/`
and `migrations/`. The web client lives in `frontend/`. Every test — backend, frontend,
acceptance and the container smoke suite — lives under `tests/`, so `scripts/test` has one
place to look. Container and pipeline files are `Dockerfile`, `docker-entrypoint.sh` and
`.github/workflows/`; the two runner scripts are `scripts/test` and `scripts/smoke`.

---

## 11. Running locally, tests and scripts

### 11.1 Local development

```bash
# 1. Backend dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 2. Frontend dependencies
npm --prefix frontend ci

# 3. Database (SQLite by default, no server needed)
export DATABASE_URL="sqlite+pysqlite:///./taskaty.db"
.venv/bin/alembic upgrade head

# 4. Run the API on http://localhost:8000
.venv/bin/uvicorn app.main:app --reload --port 8000

# 5. In a second terminal, run the Vite dev server on http://localhost:5173
#    (it proxies /api and /healthz to http://localhost:8000)
npm --prefix frontend run dev
```

The API also serves the built frontend at `http://localhost:8000/` once
`npm --prefix frontend run build` has produced `frontend/dist`.

### 11.2 Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+pysqlite:///./taskaty.db` | SQLAlchemy URL. Production sets a `postgresql+psycopg://…` URL. |
| `TASKATY_SECRET_KEY` | generated per process in dev | JWT signing key. **Required** in production; the app refuses to start without it when `TASKATY_ENV=production`. |
| `TASKATY_ENV` | `development` | `development` \| `test` \| `production`. |
| `TASKATY_BOOTSTRAP_ADMIN_EMAIL` | unset | Email of the first global `admin` account, created at startup. |
| `TASKATY_BOOTSTRAP_ADMIN_PASSWORD` | unset | Password of that account. Must be set together with the email. |
| `TASKATY_BOOTSTRAP_ADMIN_NAME` | `Taskaty Admin` | Display name of that account. |
| `ACCESS_TOKEN_TTL_MINUTES` | `720` | Bearer token lifetime. |
| `ATTACHMENT_DIR` | `./data/attachments` | Where uploaded files are stored. |
| `MAX_ATTACHMENT_BYTES` | `10485760` (10 MiB) | Upload size limit. |
| `REMINDER_WINDOW_HOURS` | `24` | How far ahead the deadline-reminder sweep looks. |
| `UPCOMING_DEADLINE_DAYS` | `7` | Window for the workload panel's upcoming deadlines. |
| `ALERT_SCHEDULER_ENABLED` | `true` | Start the in-process alert scheduler. |
| `ALERT_INTERVAL_SECONDS` | `900` | How often the scheduler runs the sweep. |
| `ALERT_INITIAL_DELAY_SECONDS` | `30` | Delay before the first scheduled run. |
| `PORT` | `8000` | Port the API binds to. |

**The bootstrap administrator.** When `TASKATY_BOOTSTRAP_ADMIN_EMAIL` and
`TASKATY_BOOTSTRAP_ADMIN_PASSWORD` are both set, startup creates that account with the
global role `admin` (`app/services/bootstrap.py`). It runs in the lifespan hook **after the
migrations and before the alert scheduler**, so the `users` table exists and the account is
there before the first sweep. The account is created through the same registration path as
`POST /api/auth/register` — Argon2 hashing, email normalisation and the same validation
rules — so a malformed email or a password shorter than 8 characters is rejected. The
bootstrap is idempotent: an existing account with that email is left untouched, so
restarting the container any number of times is safe. Setting only one of the two
variables, or a value that breaks the registration rules, **fails startup** with a message
naming the offending variable; the password is never logged and never returned. With
neither variable set, nothing happens and the deployment has no administrator until one is
created out of band.

### 11.3 `scripts/test` — the contract

`scripts/test` is an executable bash script at the repository root. It is the **single
command** that runs every test in the project, and it exits non-zero if any suite fails.

```bash
#!/usr/bin/env bash
# Runs every Taskaty test suite. Exits non-zero if any test fails.
set -euo pipefail
```

It performs these steps in order, and stops at the first failure:

1. **Bootstrap the Python environment.** If `.venv/` does not exist, create it with
   `python3 -m venv .venv`; then install `requirements-dev.txt` unless
   `TASKATY_SKIP_INSTALL=1`. This makes the script self-sufficient: it works on a bare
   GitHub runner with no prior setup step.
2. **Backend tests** — `.venv/bin/python -m pytest tests/backend -q`.
3. **Acceptance tests** — `.venv/bin/python -m pytest tests/acceptance -q`.
4. **Container smoke suite** — `.venv/bin/python -m pytest tests/container -q`. The suite
   skips itself when `TASKATY_BASE_URL` is unset, so this step stays green without a
   running server; `scripts/smoke` runs it against a started container (§11.4).
5. **Bootstrap the frontend dependencies.** Inside the `frontend/package.json` guard, if
   `frontend/node_modules` is missing, run `npm --prefix frontend ci --no-audit --no-fund`
   (which requires the committed `frontend/package-lock.json`, §10). This runs after the
   container smoke suite and immediately before the frontend type check.
6. **Frontend type check** — `npm --prefix frontend run typecheck` (`tsc --noEmit`).
7. **Frontend UI tests** — `npm --prefix frontend run test:ui` (Vitest in run mode).

Environment the script exports for the test processes:

```
TASKATY_ENV=test
DATABASE_URL=sqlite+pysqlite:///:memory:
TASKATY_SECRET_KEY=test-secret-key-not-for-production
ALERT_SCHEDULER_ENABLED=false
```

**One database URL, used by every fixture.** `DATABASE_URL` is
`sqlite+pysqlite:///:memory:` and the fixtures use exactly that URL — there is no second,
file-based database anywhere in the suite. `tests/conftest.py` reads `DATABASE_URL` from
the environment and, for **each test**, builds a fresh engine with

```python
create_engine(
    os.environ["DATABASE_URL"],
    poolclass=StaticPool,
    connect_args={"check_same_thread": False},
)
```

`StaticPool` keeps a single connection alive for the lifetime of the engine, so the whole
test — the FastAPI app, the service layer and the direct `db` session — sees the same
in-memory database, and disposing the engine at the end of the test discards it. Each test
therefore gets a private, empty database, tests can run in any order and in parallel
(`pytest -n auto` is safe), and **no `.db` file is ever written to the repository**.

The only filesystem path a test touches is `ATTACHMENT_DIR`, which the fixture points at a
`tmp_path` directory so uploads are isolated and cleaned up automatically.

**No network and no external services.** Nothing binds a port, nothing calls out. The
frontend tests run in jsdom with the API client mocked at the `fetch` boundary. The one
exception is the container smoke suite, which talks to a server that is already running
and skips itself when there is none (§11.4).

### 11.4 Testing strategy

| Layer | Location | Tooling | What it proves |
| --- | --- | --- | --- |
| Backend unit + API | `tests/backend/` | pytest, `httpx.ASGITransport` against the real app | Every acceptance criterion in issues #1–#8: auth and RBAC (`401`/`403`/`409`), workspace isolation, task CRUD, subtask nesting, dependency cycle rejection, attachment metadata, status transitions and notifications, comment mentions and blockers, approval, time entries and timers, the alert job and its idempotency, the analytics maths and the CSV export. |
| Frontend UI | `tests/frontend/` | Vitest + @testing-library/react + jsdom | Sign-in form validation, the workspace list, the invite-member flow, rendering the board from API data, a drag-and-drop status change, the failed-move rollback, the analytics workload view, the velocity period switch and the CSV download trigger. |
| Acceptance | `tests/acceptance/` | pytest driving the HTTP API end to end | The six scenarios of issue #12: onboarding, task lifecycle, collaboration, time tracking, analytics and RBAC. Each scenario asserts with a readable message naming the criterion it checks, so a failure says which story broke. |
| Container smoke | `tests/container/` | pytest driving a **running** Taskaty server over real HTTP | The shipped image end to end: the container entrypoint, the migrations against the `/data` volume, the environment configuration, the real HTTP server, the attachment store and the compiled frontend bundle. One ordered journey walks the whole feature set — auth, workspace and members, project and milestone, task breakdown with subtask / dependency / attachment / multi-assignee, the four workflow stages and the board / list / timeline views, comments with `@mention` / blocker / approval, time tracking with the timer, the deadline-alert sweep and its idempotency, analytics and the JSON and CSV status report, the `403`s for a plain member — and a second file checks that the compiled frontend is served. |

**Fixtures.** `tests/conftest.py` provides:

- `app` — a fresh `create_app(settings=…)` bound to the per-test in-memory engine, with the
  alert scheduler disabled.
- `client` — an `httpx.Client` over `ASGITransport` for that app.
- `db` — a session on the same engine, for direct assertions on rows the API does not
  expose.
- `make_user(email, role, password)` / `auth_headers(user)` — register a user and return
  ready-to-use `Authorization` headers.
- `workspace_with_project` — a workspace, a project, a milestone and two members, the
  starting point for most tests.

**Test data isolation.** Each test gets its own engine and therefore its own in-memory
database, so tests can run in any order and in parallel.

**Frontend test setup.** `tests/frontend/setup.ts` registers `@testing-library/jest-dom`
matchers and installs a `fetch` mock helper. Drag-and-drop is exercised through
`@dnd-kit`'s keyboard sensor (`Space` to pick up, arrow keys to move, `Space` to drop),
which is both the accessible path and the one that works in jsdom.

**The container smoke suite.** `tests/container/` is the only suite that does not call the
application in-process: every request goes through `httpx` to a server that is already
running, so it exercises what the image actually ships. It is driven by

```bash
bash scripts/smoke                      # against http://127.0.0.1:8000
bash scripts/smoke http://host:8000     # against another base URL
```

`scripts/smoke` takes the base URL as its first argument (default
`http://127.0.0.1:8000`), exports it as `TASKATY_BASE_URL`, runs
`.venv/bin/python -m pytest tests/container -q` and exits non-zero when a check fails. It
bootstraps `.venv` the same way `scripts/test` does, so it works on a bare runner;
`TASKATY_SKIP_INSTALL=1` reuses an existing environment. It adds no service and no
dependency beyond `requirements-dev.txt`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `TASKATY_BASE_URL` | unset | Base URL of the running server. **When it is unset the suite is skipped, not failed**, so `bash scripts/test` stays green without a running server. |
| `TASKATY_ADMIN_EMAIL` | unset | Email of an existing account with the global `admin` role, used to run the deadline-alert sweep. |
| `TASKATY_ADMIN_PASSWORD` | unset | Password of that account. |

`POST /api/jobs/deadline-alerts` is a global-admin endpoint and no HTTP endpoint grants the
global admin role, so the sweep can only be driven over HTTP with the credentials of an
administrator that already exists. When `TASKATY_ADMIN_EMAIL` and `TASKATY_ADMIN_PASSWORD`
are unset, that one check is skipped with a message saying so and every other use case
still runs. The pipelines start the container with the bootstrap administrator variables
(§11.2) and pass the same credentials to the suite, so the check runs there.

Two things behave differently from the in-process acceptance suite, and the checks are
written for the live behaviour: the server runs its own alert sweep every
`ALERT_INTERVAL_SECONDS`, so a notification the sweep check expects can already exist and
the check asserts on what each recipient ends up with rather than on the counters of the
first run; and every date in the journey is computed from the runner's clock, so the suite
must run against a server whose clock agrees with the runner's.

Every expectation goes through `smoke_support.expect()`, which raises `SmokeError` with a
message naming the use case, for example
`CONTAINER SMOKE CHECK NOT MET — use case 5 — workflow, board, list and timeline: …`, so a
red run says which feature of the shipped image broke. The suite's own contract
(`test_container_suite_contract.py`) checks that it is wired into `scripts/smoke` and
`scripts/test`, that it is documented in `tests/container/README.md`, and that it skips
itself when `TASKATY_BASE_URL` is unset; those checks need no running server.

---

## 12. Container, CI and CD

### 12.1 Container image

A single multi-stage `Dockerfile`:

```dockerfile
# ---- stage 1: build the frontend ----
FROM node:20-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build            # -> /build/dist

# ---- stage 2: runtime ----
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    DATABASE_URL=sqlite+pysqlite:////data/taskaty.db \
    ATTACHMENT_DIR=/data/attachments
WORKDIR /app
RUN useradd --create-home --uid 10001 taskaty \
 && mkdir -p /data/attachments \
 && chown -R taskaty:taskaty /data
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini ./
COPY --from=frontend /build/dist ./static
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh
USER taskaty
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

`docker-entrypoint.sh` runs `alembic upgrade head` and then `exec "$@"`, so the container
starts with **no manual steps**: it creates or migrates its SQLite database at
`/data/taskaty.db` and begins serving.

- **Port:** `8000`.
- **Health endpoint:** `GET /healthz` → `200` with `{"status":"ok","database":"ok",…}`.
  The `HEALTHCHECK` above is what the CI container check polls.
- **Non-root:** the image runs as user `taskaty` (uid `10001`).
- **No secrets baked in:** `TASKATY_SECRET_KEY` and any production `DATABASE_URL` are
  supplied at run time via environment variables. The image contains no `.env` file and no
  credentials.
- **State:** the SQLite database and uploaded attachments live under `/data`, which can be
  mounted as a volume. With `DATABASE_URL` pointing at PostgreSQL the container is fully
  stateless apart from `/data/attachments`.

### 12.2 CI (`.github/workflows/ci.yml`)

The `ci` job runs on every pull request and on pushes to `main`:

1. `actions/checkout@v4`.
2. `actions/setup-python@v5` with Python `3.12` and pip caching.
3. `actions/setup-node@v4` with Node `20` and npm caching.
4. `bash scripts/test` — the full suite from §11.3.
5. `docker build -t app:ci .` when a `Dockerfile` exists.
6. Start the container detached and wait for its `HEALTHCHECK` to report `healthy`
   (the workflow polls `docker inspect --format '{{.State.Health.Status}}'` for up to two
   minutes and dumps `docker logs` on failure), then check `GET /healthz` and that `GET /`
   serves the compiled frontend.
7. **Container smoke test** — `bash scripts/smoke http://127.0.0.1:8000`, after the health
   check, drives the container that was just built through the whole feature set over real
   HTTP (§11.4). A failing check fails the job, so a container that is healthy but whose
   API or frontend bundle is broken can no longer pass.
8. **Stop and remove the container** — runs with `if: always()`, so the container is
   removed even when the smoke step fails; on a failed job it first prints the last 100
   lines of `docker logs`, so the job log stays readable.

The container is started with `TASKATY_BOOTSTRAP_ADMIN_EMAIL` and
`TASKATY_BOOTSTRAP_ADMIN_PASSWORD` set to throwaway CI values, and the same two values are
passed to the smoke step as `TASKATY_ADMIN_EMAIL` / `TASKATY_ADMIN_PASSWORD`, so the
deadline-alert sweep check runs instead of skipping. Both are supplied through step `env:`
and never echoed, so the password does not appear in the job log. The smoke step reuses the
`.venv` that `scripts/test` already bootstrapped, so it adds no service and no dependency
beyond `requirements-dev.txt`.

A pull request that changes only documentation still runs the whole pipeline, which is how
issue #11's "the `ci` check is green on a documentation-only pull request" criterion is
proven. `ci` remains the single required check on `main`.

### 12.3 CD (`.github/workflows/cd.yml`)

Pushing a version tag publishes the image and creates the release. The workflow triggers on
`push` of a tag matching `v*.*.*` and on `workflow_dispatch` with an explicit `tag` input,
which re-runs delivery for an existing tag.

**Permissions.** The workflow-level block is `contents: read` — least privilege by default.
The `deliver` job declares its own `permissions`:

```yaml
permissions:
  contents: read              # least privilege by default; the deliver job elevates below

jobs:
  deliver:
    runs-on: ubuntu-latest
    permissions:
      contents: write         # create the GitHub Release and attach the image asset
      packages: write         # push to GHCR
```

`packages: write` is what makes the token used by `docker/login-action` and `docker push`
carry the package scope, and `contents: write` is what allows the release to be created and
the image asset to be attached with the default `GITHUB_TOKEN`.

**The delivery channel as a job output.** The `deliver` job declares `outputs` sourced from
the `meta` and `publish` steps:

```yaml
    outputs:
      channel: ${{ steps.publish.outputs.channel }}   # ghcr | release-asset
      image: ${{ steps.meta.outputs.image }}
      tag: ${{ steps.meta.outputs.tag }}
      asset: ${{ steps.publish.outputs.asset }}
```

`channel` is `ghcr` when the image reached the registry and `release-asset` when the push
did not complete and the image was delivered as a release asset.

**What a job output is, and is not.** A job output is consumable only inside the workflow:
a downstream job reads it as `needs.deliver.outputs.channel` (and `.image`, `.tag`,
`.asset`). It is **not** an observable surface of the run on its own — the GitHub REST job
resource has no `outputs` field, so
`GET /repos/{owner}/{repo}/actions/runs/{run_id}/jobs` does not return it, and the run UI
does not display job outputs. `deliver` is currently the only job in the workflow, so
nothing consumes these outputs yet; the block is kept as a machine-readable record of the
delivery channel for a downstream job added later. What makes the channel visible in the
run itself is the pair of channel-specific steps and their notices described in step 6
below.

**One resolution of the tag and the image name.** A `meta` step resolves both once, and
every later step consumes its outputs:

```yaml
      - name: Resolve the version tag and the image name
        id: meta
        env:
          INPUT_TAG: ${{ github.event.inputs.tag }}
          REF_NAME: ${{ github.ref_name }}
        run: |
          set -euo pipefail
          TAG="${INPUT_TAG:-$REF_NAME}"
          IMAGE="ghcr.io/${GITHUB_REPOSITORY,,}"
          echo "tag=$TAG" >> "$GITHUB_OUTPUT"
          echo "image=$IMAGE" >> "$GITHUB_OUTPUT"
```

The build, the push, the verification and the release step all read
`steps.meta.outputs.tag` / `steps.meta.outputs.image`, so the artefact that is verified is
provably the one that was pushed. The tag reaches every step through `env:` and is never
interpolated into a `run:` script.

The flow, in order:

1. **Checkout.** `actions/checkout@v4` with `ref: ${{ github.event.inputs.tag || github.ref }}`
   and `fetch-depth: 0`, so the release notes can be generated from the full history.
2. **Gate.** `bash scripts/test` runs before anything is published, so a tag that does not
   pass the full suite never produces an image or a release.
3. **Log in to GHCR** with `docker/login-action@v3` and the default `GITHUB_TOKEN`.
4. **Inspect the GHCR package.** A non-fatal diagnostic step queries
   `/orgs/<owner>/packages/container/taskaty` and `/user/packages/container/taskaty` with
   `gh api` and prints whether the package exists and whether it is reported as linked to
   the repository. It never fails the job; it exists so that a denied push can be diagnosed
   from the log.
5. **Build and publish.** `docker build -t "$IMAGE:$TAG" -t "$IMAGE:latest" .`, then both
   pushes are wrapped in a single condition:

   ```bash
   if docker push "$IMAGE:$TAG" && docker push "$IMAGE:latest"; then
     echo "channel=ghcr" >> "$GITHUB_OUTPUT"
     echo "Published $IMAGE:$TAG to GHCR."
   else
     echo "::warning::The registry push did not complete; delivering the image as a release asset instead."
     ASSET="taskaty-${TAG}-image.tar.gz"
     docker save "$IMAGE:$TAG" | gzip -9 > "$ASSET"
     echo "channel=release-asset" >> "$GITHUB_OUTPUT"
     echo "asset=$ASSET" >> "$GITHUB_OUTPUT"
     echo "Saved the image to $ASSET."
   fi
   ```

   **GHCR is the primary delivery channel.** The `&&` short-circuits, so a denied push of
   the version tag means `latest` is not pushed either — and because both pushes sit inside
   the `if` condition, the failure does not trip `set -e`: the step takes the `else` branch
   and **does not fail**. It emits a `::warning::`, `docker save`s the image, gzips it to
   `taskaty-<tag>-image.tar.gz` and records `channel=release-asset` and the asset name as
   step outputs, so the image is delivered as a GitHub Release asset instead. Only a
   failure outside that condition — the `docker build`, or the `docker save` — fails the
   step.
6. **Channel-specific step names.** Two conditional steps follow the publish step, and
   exactly one of them runs:

   ```yaml
      - name: Delivery channel: GHCR
        if: steps.publish.outputs.channel == 'ghcr'
        ...
      - name: Delivery channel: release asset
        if: steps.publish.outputs.channel == 'release-asset'
        ...
   ```

   The step list of the run therefore names the channel that delivered the image: the step
   that ran is green and the other one is reported as skipped. Neither step pushes or
   uploads anything — the push happens in `Build and publish` and the asset is attached to
   the release in step 8 — so the names describe the channel, not an action performed
   there. Each step also emits a `::notice::` annotation naming the channel and the image
   reference (`$IMAGE:$TAG`, plus the asset name on the fallback), so the run's annotations
   state the channel as well.

   Both notices are emitted **before** `Verify the delivered image` runs, so they state
   only what has happened at that point — the image was pushed to GHCR, or saved as the
   release asset, and verification follows — and never that the run succeeded: a run whose
   verification or release step fails still carries the notice. The fallback notice says
   the registry push did not complete rather than that GHCR denied it, because the `&&` in
   the publish step also takes the `else` branch when only the `latest` push fails.

   The channel is therefore visible in the run's step list and in its annotations, in
   addition to the job summary below and the release notes; a green `deliver` job no longer
   hides which channel was used.
7. **Verify the delivered image.** The step pulls `$IMAGE:$TAG` from GHCR, or `docker load`s
   the release asset when that was the channel, and starts *that* reference — never the
   local build output. It checks that the image declares a `HEALTHCHECK`, waits for it to
   report `healthy`, checks `GET /healthz` and that `GET /` serves the compiled frontend,
   and then runs `bash scripts/smoke http://127.0.0.1:8000` — the container smoke suite of
   §11.4 — against the delivered image. A `trap cleanup EXIT` removes the container even
   when a check fails, printing the last 100 lines of `docker logs` first.
8. **Create the GitHub Release.** The step first maps the delivery channel to a label and
   fails when the publish step reported no channel at all:

   ```bash
   case "$CHANNEL" in
     ghcr)          DELIVERY_CHANNEL="GitHub Container Registry (GHCR)" ;;
     release-asset) DELIVERY_CHANNEL="GitHub Release asset \`$ASSET\`" ;;
     *)             echo "The publish step reported no delivery channel; no release is created." >&2
                    exit 1 ;;
   esac
   ```

   The release is created with the generated notes only —
   `gh release create "$TAG" --generate-notes --title "Taskaty $TAG"` — with **no notes text
   on the same call**, so the generated notes are never overwritten. The body is then read
   back with `gh release view "$TAG" --json body --jq '.body // ""'` into a temporary file,
   and a `## Delivery` block naming the delivery channel and the image reference is appended
   with `gh release edit "$TAG" --notes-file`, **only when the marker `Delivery channel:`
   is absent** from the body.

   The step is idempotent in three cases: no release for the tag yet → create it and append
   the block; a release exists without the block → append it, which repairs a release left
   behind by a half-failed run; a release exists with the block → nothing is written. When
   the image was delivered as a release asset, it is attached with
   `gh release upload --clobber`.
9. **Report the delivery channel.** A final step with `if: always()` writes the version, the
   image reference and which channel delivered the image (GHCR, the release asset, or
   nothing when the publish step did not complete) to the job summary.

The container is started with the bootstrap administrator variables (§11.2) and the same
credentials are passed to the smoke step as `TASKATY_ADMIN_EMAIL` /
`TASKATY_ADMIN_PASSWORD`, so the deadline-alert sweep check runs against the published
image instead of skipping.

### 12.4 Versioning

The API reports its version at `/healthz`. Releases are tagged `vMAJOR.MINOR.PATCH`;
`v1.0.0` is the first release that covers issues #1–#12. Pushing the tag runs `cd.yml`
(§12.3): the image is published to `ghcr.io/futurxcompany/taskaty` with the version tag and
`latest`, the delivered artefact is verified, and the GitHub Release is created for the tag.

---

## 13. Out of scope for v1.0.0

These are deliberately deferred. None of them is required by the acceptance criteria, and
each would add infrastructure that would slow the first release down.

- **Push-based real-time updates.** v1.0.0 polls (§9). The SSE endpoint
  `GET /api/projects/{id}/events` is designed but not built.
- **Email and push notifications.** Notifications are in-app only; the `notifications`
  table is the delivery record; an email transport can be added behind it later.
- **Password reset, email verification, OAuth/SSO and multi-factor authentication.**
  v1.0.0 has email + password sign-up and sign-in with bearer tokens.
- **File previews and virus scanning.** Attachments are stored and downloadable with their
  metadata; there is no thumbnail generation or content scanning.
- **Recurring tasks, custom fields, custom workflows and configurable board columns.**
  The four stages and four priorities are fixed.
- **Gantt-style dependency scheduling and automatic date propagation.** Dependencies are
  recorded and displayed, and cycles are rejected, but dates are never auto-shifted.
- **Cross-project and cross-workspace dashboards.** Analytics are per project.
- **Scheduled report delivery.** CSV export is on demand only.
- **Full-text search across tasks and comments.** List endpoints filter by field, not by
  free text.
- **Audit log UI.** `task_status_changes` is recorded and queryable in the database, but
  there is no screen for it.
- **Mobile native apps.** The responsive web UI is the only client.
- **Horizontal scaling of the attachment store.** Local disk under `ATTACHMENT_DIR` is the
  v1.0.0 store; an object-store backend is a later change behind the same
  `attachments` service interface.
- **Assistive features** such as task summarisation, effort-estimate suggestions and
  semantic search. Not part of v1.0.0 and not on the critical path of any endpoint.
