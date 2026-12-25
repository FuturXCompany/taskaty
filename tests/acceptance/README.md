# Taskaty acceptance suite

End-to-end scenarios that drive the real HTTP API of Taskaty — routers, services and
database — through `httpx` against the FastAPI app, on a fresh in-memory SQLite database
per test. The application, database and client fixtures come from `tests/conftest.py`.

## Running

```bash
bash scripts/test
```

`scripts/test` is the single command that runs every Taskaty test suite — backend,
acceptance, frontend type check and UI tests — and exits non-zero when one fails. It runs
this suite with:

```bash
.venv/bin/python -m pytest tests/acceptance -q
```

To run only the acceptance scenarios, use that second command from the repository root
after `bash scripts/test` has bootstrapped `.venv`.

## Scenarios

| File | Use case |
| --- | --- |
| `test_scenario_1_onboarding.py` | Sign up a manager and two members, create a workspace, invite both members with their roles, create a project with a target deadline and a milestone. |
| `test_scenario_2_task_lifecycle.py` | Break an objective into tasks and subtasks, multi-assign, set priority, estimate hours and a due date, link a dependency, upload an attachment, move the task through To Do → In Progress → Under Review → Completed, and check the notifications and the board, list and timeline views. |
| `test_scenario_3_collaboration.py` | Comment with an `@mention`, flag a blocker, record a quick approval and check the resulting notifications. |
| `test_scenario_4_time_tracking.py` | Log hours, use the start/stop timer, check the total logged hours and the overdue flag, then run the deadline-alert sweep and check the reminder and overdue notifications, including idempotency on a second run. |
| `test_scenario_5_analytics.py` | Individual workload with its capacity ratio, completion and velocity metrics over a period, milestone progress percentages, and the JSON and CSV status report. |
| `test_scenario_6_rbac.py` | A plain member is denied manager-only actions, a non-member gets `403` on every workspace resource, and workspaces stay isolated. |
| `test_suite_contract.py` | The suite is wired into `scripts/test` and a failed criterion fails with a readable message. |

## Failure messages

Every expectation goes through `support.expect()`, which raises `AcceptanceError` with a
message naming the acceptance criterion and what was expected, for example:

```
ACCEPTANCE CRITERION NOT MET — Scenario 2 — task lifecycle: the task should move to Under Review
```

A red build therefore says which use case broke, not just which line failed.
