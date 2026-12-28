# Taskaty container smoke suite

Drives a **running** Taskaty server — the process the container image ships — through
every use case of the product over real HTTP. Unlike `tests/acceptance/`, which calls the
FastAPI app in-process on an in-memory database, this suite never calls the application
in-process: every request goes through `httpx` to the deployed service, so it exercises
the container entrypoint, the migrations against the `/data` volume, the environment
configuration, the real HTTP server, the attachment store and the compiled frontend
bundle.

## Running

```bash
bash scripts/smoke                      # against http://127.0.0.1:8000
bash scripts/smoke http://host:8000     # against another base URL
```

`scripts/smoke` takes the base URL as its first argument (default
`http://127.0.0.1:8000`), exports it as `TASKATY_BASE_URL`, runs the suite and exits
non-zero when a check fails. It bootstraps `.venv` the same way `scripts/test` does, so
it works on a bare runner; set `TASKATY_SKIP_INSTALL=1` to reuse an existing environment.

To run the suite directly from the repository root:

```bash
TASKATY_BASE_URL=http://127.0.0.1:8000 .venv/bin/python -m pytest tests/container -q
```

## The `TASKATY_BASE_URL` contract

| Variable | Default | Purpose |
| --- | --- | --- |
| `TASKATY_BASE_URL` | unset | Base URL of the running Taskaty server. **When it is unset the suite is skipped, not failed**, so `bash scripts/test` stays green without a running server. |
| `TASKATY_ADMIN_EMAIL` | unset | Email of an existing account with the global `admin` role, used to run the deadline-alert sweep. |
| `TASKATY_ADMIN_PASSWORD` | unset | Password of that account. |

`POST /api/jobs/deadline-alerts` is a global-admin endpoint and Taskaty has no HTTP
endpoint that grants the global admin role, so the sweep can only be driven over HTTP
with the credentials of an administrator that already exists. When
`TASKATY_ADMIN_EMAIL` and `TASKATY_ADMIN_PASSWORD` are unset, that one check is skipped
with a message saying so; every other use case still runs.

The image creates that administrator at startup when `TASKATY_BOOTSTRAP_ADMIN_EMAIL` and
`TASKATY_BOOTSTRAP_ADMIN_PASSWORD` are set, so a container started for a smoke run can
provide the account the sweep check needs:

```bash
docker run -d --name taskaty \
  -e TASKATY_BOOTSTRAP_ADMIN_EMAIL=admin@example.com \
  -e TASKATY_BOOTSTRAP_ADMIN_PASSWORD=admin-password-123 \
  -p 8000:8000 taskaty:local

TASKATY_ADMIN_EMAIL=admin@example.com \
TASKATY_ADMIN_PASSWORD=admin-password-123 \
bash scripts/smoke
```

## Running against a live server

Two things behave differently from the in-process acceptance suite, and the checks are
written for the live behaviour:

- **The server sweeps on its own timer.** The image runs the deadline-alert sweep every
  `ALERT_INTERVAL_SECONDS` (900 by default), so a reminder or an overdue notification the
  sweep check expects can already exist when its own sweep runs; the sweep then reports
  it as a skipped duplicate. The check therefore asserts on what each recipient ends up
  with — exactly one reminder for the task due soon, exactly one overdue notification per
  overdue task — and on the sweep accounting for all six notifications, rather than on
  the counters of the first run alone.
- **Dates come from the runner's clock.** Every start date, due date and reminder window
  in the journey is computed from the clock of the machine running the suite, and the
  server compares them with its own. Run the suite against the container started on the
  same machine, or against a server whose clock agrees with the runner's.

## Use cases

| File | Use case |
| --- | --- |
| `test_smoke_journey.py` | Sign up a manager and two members, sign in and read the current user; create a workspace, invite both members with their roles and list them; create a project with a target deadline and a milestone; create a task with a description, priority, estimated hours, due date, two assignees, a subtask, a dependency and an attachment; move it through To Do → In Progress → Under Review → Completed and read the board, list and timeline views; comment with an `@mention`, flag a blocker, record a quick approval and read the notifications; log a manual time entry, run the start/stop timer and read the logged total; run the deadline-alert sweep and check the reminder and overdue notifications including idempotency on a second run; read the analytics (workload with capacity ratio, completion and velocity metrics, milestone progress, JSON and CSV status report); confirm a plain member is denied a manager-only action with `403`. |
| `test_smoke_frontend.py` | `GET /` returns the single-page-app shell, a deep client route such as `/workspaces` returns `index.html` instead of a `404`, the bundle the shell points at is served from the image, and an unknown API route is still a JSON `404`. |
| `test_container_suite_contract.py` | The suite is wired into `scripts/smoke` and `scripts/test`, is documented here, and a failed check raises a readable message. Needs no running server. |

## Failure messages

Every expectation goes through `smoke_support.expect()`, which raises `SmokeError` with a
message naming the use case and what was expected, for example:

```
CONTAINER SMOKE CHECK NOT MET — use case 5 — workflow, board, list and timeline: the task should move to Under Review
```

A red run therefore says which feature of the shipped image broke, not just which line
failed.
