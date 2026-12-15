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

## Read a page of events

Use the last sequence number you processed to resume reading one mission.
For example, to retrieve the next ten matching events after sequence 2:

```python
events = store.events(
    mission.id,
    event_types=["mission.running", "mission.completed"],
    after_sequence=2,
    limit=10,
)
```

`event_types` accepts a single event name or a sequence of names. An empty
sequence matches nothing. The cursor is exclusive and starts at zero. The
limit must be positive and applies after filtering. Calling `store.events(mission.id)`
still returns the full history in sequence order.
