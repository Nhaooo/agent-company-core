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

## Isolated mission storage for tests

```python
from agent_company_core import MissionCreate
from agent_company_core.persistence import InMemoryStore

with InMemoryStore() as store:
    mission = store.create_mission(MissionCreate(title="Demo", objective="Test a checkpoint"))
    store.checkpoint(mission.id, "ready")
    assert store.get_mission(mission.id).checkpoint == "ready"
```

Each instance has a private in-memory SQLite database and uses the same
schema, transactions, transition checks and approval records as the file
store. Transactions on one instance are serialized. Closing the store or
restarting the process loses all missions, events and approvals. There is
no shared state or on-disk migration. Keep the file-backed store for recovery.

This isolates mission persistence only. For a full `MissionEngine` test,
configure the independent memory, audit and STOP components separately in
a temporary directory. In particular, pass a separate `memory` implementation
because the default memory backend opens a new connection for each operation.
