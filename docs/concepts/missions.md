# Missions

`MissionCreate` describes an objective. `MissionEngine.create_mission` stores
it in SQLite and emits an audit event. `run_mission` moves it through queued
and running states before applying a validated decision.

Mission state includes:

- status and append-only events;
- assigned agent IDs;
- an optional checkpoint;
- an optional idempotency key;
- timestamps and a priority.

`SQLiteStore` is the small local implementation. The interface is intentionally
replaceable; PostgreSQL and Temporal integrations are not silently substituted
for the local store.

## SQLite from an asyncio application

Use `AsyncSQLiteStore` from `agent_company_core.persistence` for direct storage
calls. The synchronous `SQLiteStore`, `MissionEngine` and CLI keep their existing
interfaces. The [offline example](../../examples/async_sqlite/main.py) creates
one mission from concurrent retries and reads back its ordered events.

Use one instance per event loop and database file. Each instance runs schema
setup and subsequent calls in order on one worker thread. Each call delegates
to the synchronous store, which opens a fresh connection, commits or rolls back,
and closes it on that thread. Multiple calls are separate transactions. Other
instances or processes writing the same file are outside this queue.

Prefer `async with`. On exit, `await store.aclose()` rejects new work, cancels
queued calls and waits for the active transaction and worker to finish without
blocking the loop. You can await it again if shutdown was interrupted.

Cancelling an await tries to cancel queued work. An operation already running
can still commit. After cancellation, wait for shutdown before removing the
file. If retrying a creation, reuse its idempotency key.
