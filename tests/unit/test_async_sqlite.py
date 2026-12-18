import asyncio
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from agent_company_core.contracts import Mission, MissionCreate, MissionStatus, RiskLevel
from agent_company_core.permissions import ApprovalRequest
from agent_company_core.persistence import AsyncSQLiteStore, SQLiteStore


def request(title: str) -> MissionCreate:
    return MissionCreate(title=title, objective="test persistence", idempotency_key=title)


async def test_concurrent_retries_checkpoints_and_approval(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    async with AsyncSQLiteStore(path) as store:
        created = await asyncio.gather(*(store.create_mission(request("same")) for _ in range(8)))
        assert len({mission.id for mission in created}) == 1
        mid = created[0].id
        await store.set_status(mid, MissionStatus.QUEUED)
        await store.set_status(mid, MissionStatus.RUNNING)
        await asyncio.gather(*(store.checkpoint(mid, str(i)) for i in range(5)))
        await store.assign_agents(mid, ["planner"])
        events = await store.events(mid)
        assert [event.sequence for event in events] == list(range(1, 10))
        assert (await store.get_mission(mid)).checkpoint == events[-2].payload["checkpoint"]

        approval = ApprovalRequest.create(
            action="deploy",
            target="staging",
            arguments={},
            risk=RiskLevel.HIGH,
            requested_by="planner",
            mission_id=mid,
        )
        await store.save_approval(approval)
        assert await store.list_approvals(mid) == [await store.get_approval(approval.id)]
        await store.resolve_approval(
            approval.id, approved=True, resolved_by="operator", request_hash=approval.request_hash
        )
        assert (await store.get_approval(approval.id))["status"] == "approved"
    assert SQLiteStore(path).get_mission(mid).assigned_agents == ["planner"]


async def test_event_failure_rolls_back_and_worker_recovers(tmp_path: Path) -> None:
    path = tmp_path / "store.db"
    async with AsyncSQLiteStore(path) as store:
        mission = await store.create_mission(request("one"))
        # Fail on the event INSERT after the status UPDATE, in the same transaction.
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TRIGGER reject_event BEFORE INSERT ON mission_events
                WHEN NEW.event_type = 'mission.queued'
                BEGIN SELECT RAISE(ABORT, 'event rejected'); END
            """)
        with pytest.raises(sqlite3.IntegrityError, match="event rejected"):
            await store.set_status(mission.id, MissionStatus.QUEUED)
        assert (await store.get_mission(mission.id)).status == MissionStatus.RECEIVED
        assert len(await store.events(mission.id)) == 1
        await store.checkpoint(mission.id, "recovered")
        assert len(await store.events(mission.id)) == 2


@pytest.mark.parametrize("cancel_waiters", [True, False])
async def test_cancel_and_shutdown(monkeypatch: pytest.MonkeyPatch, cancel_waiters: bool) -> None:
    started, release = threading.Event(), threading.Event()
    original = SQLiteStore.create_mission
    workers: list[threading.Thread] = []

    def blocked(store: SQLiteStore, value: MissionCreate) -> Mission:
        workers.append(threading.current_thread())
        started.set()
        assert release.wait(timeout=10)
        return original(store, value)

    monkeypatch.setattr(SQLiteStore, "create_mission", blocked)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "store.db"
        store = AsyncSQLiteStore(path)
        first = asyncio.create_task(store.create_mission(request("running")))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            assert workers[0] is not threading.current_thread()
            queued = asyncio.create_task(store.create_mission(request("queued")))
            await asyncio.sleep(0)  # submit the second call while the worker is blocked
            if cancel_waiters:
                queued.cancel()
                first.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await first
            close = asyncio.create_task(store.aclose())
            await asyncio.sleep(0)  # enter aclose even if queued was already cancelled
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(queued, timeout=5)
            assert not close.done()
            with pytest.raises(RuntimeError, match="closed"):
                await store.list_missions()
            if cancel_waiters:
                close.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await close
        finally:
            release.set()
            await asyncio.wait_for(store.aclose(), timeout=5)
        if not cancel_waiters:
            await close
            assert (await first).title == "running"
        assert len(workers) == 1
        assert not workers[0].is_alive()
        assert [m.title for m in SQLiteStore(path).list_missions()] == ["running"]
    assert not path.exists()


async def test_failed_enter_closes_worker(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("occupied", encoding="utf-8")
    store = AsyncSQLiteStore(blocker / "db")
    with pytest.raises(OSError):
        async with store:
            pytest.fail("initialization should fail")
    with pytest.raises(RuntimeError, match="closed"):
        await store.list_missions()


def test_sqlite_store_connect_closes_connection_on_pragma_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = False
    real_connect = sqlite3.connect

    class _FailingPragmaConnection(sqlite3.Connection):
        def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
            if "PRAGMA foreign_keys" in sql:
                raise sqlite3.OperationalError("pragma failed")
            return super().execute(sql, parameters)

        def close(self) -> None:
            nonlocal closed
            closed = True
            super().close()

    def _connect(path: Path) -> sqlite3.Connection:
        return real_connect(path, factory=_FailingPragmaConnection)

    monkeypatch.setattr(sqlite3, "connect", _connect)
    with pytest.raises(sqlite3.OperationalError, match="pragma failed"):
        SQLiteStore(tmp_path / "state.sqlite3")
    assert closed is True
