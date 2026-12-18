"""Run SQLite persistence off the event loop with AsyncSQLiteStore."""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_company_core import MissionCreate
from agent_company_core.persistence import AsyncSQLiteStore


async def main() -> None:
    with TemporaryDirectory(prefix="agent-company-async-sqlite-") as temporary:
        path = Path(temporary) / "state.sqlite3"
        async with AsyncSQLiteStore(path) as store:
            request = MissionCreate(
                title="Async mission",
                objective="Persist safely off the event loop",
                idempotency_key="async-demo-1",
            )
            first, second = await asyncio.gather(
                store.create_mission(request),
                store.create_mission(request),
            )
            assert first.id == second.id
            await store.checkpoint(first.id, "prepared")
            print([event.event_type for event in await store.events(first.id)])


if __name__ == "__main__":
    asyncio.run(main())
