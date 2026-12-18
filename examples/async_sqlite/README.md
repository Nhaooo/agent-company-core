# Async SQLite

Run `python examples/async_sqlite/main.py` from the repository root. Two concurrent
requests share an idempotency key. The example prints a single `mission.created`
event followed by `mission.checkpointed`. It closes the worker before removing
the temporary database and requires no provider or credentials.
