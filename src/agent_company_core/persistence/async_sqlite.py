"""Optional asyncio interface to the local mission store."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import TracebackType
from typing import Any, TypeVar
from uuid import UUID

from agent_company_core.contracts import Mission, MissionCreate, MissionEvent, MissionStatus
from agent_company_core.permissions import ApprovalRequest

from .sqlite import SQLiteStore

T = TypeVar("T")


class AsyncSQLiteStore:
    """Serialize SQLiteStore calls on one worker. Use from a single event loop.

    Each call keeps the original connection and transaction boundary. Cancellation
    stops waiting but cannot roll back work that has already started on the worker.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mission-sqlite")
        self._store: SQLiteStore | None = None
        self._closed = False

    def _invoke(self, operation: Callable[[SQLiteStore], T]) -> T:
        # Schema initialization is I/O too. Only the worker ever touches _store.
        if self._store is None:
            self._store = SQLiteStore(self.path)
        return operation(self._store)

    async def _run(self, operation: Callable[[SQLiteStore], T]) -> T:
        if self._closed:
            raise RuntimeError("AsyncSQLiteStore is closed")
        return await asyncio.get_running_loop().run_in_executor(
            self._executor, self._invoke, operation
        )

    async def aclose(self) -> None:
        """Reject new calls, cancel queued ones and join the worker off the event loop."""
        if not self._closed:
            self._closed = True
            self._executor.shutdown(wait=False, cancel_futures=True)
        # Repeated closes also wait, even if a previous waiter was cancelled.
        await asyncio.to_thread(self._executor.shutdown, wait=True)

    async def __aenter__(self) -> AsyncSQLiteStore:
        try:
            await self._run(lambda _store: None)
        except BaseException:
            await self.aclose()
            raise
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def create_mission(self, value: MissionCreate) -> Mission:
        return await self._run(lambda store: store.create_mission(value))

    async def get_mission(self, mission_id: UUID) -> Mission:
        return await self._run(lambda store: store.get_mission(mission_id))

    async def list_missions(self) -> list[Mission]:
        return await self._run(lambda store: store.list_missions())

    async def set_status(
        self, mission_id: UUID, status: MissionStatus, *, payload: dict[str, object] | None = None
    ) -> Mission:
        return await self._run(lambda store: store.set_status(mission_id, status, payload=payload))

    async def assign_agents(self, mission_id: UUID, agent_ids: list[str]) -> Mission:
        return await self._run(lambda store: store.assign_agents(mission_id, agent_ids))

    async def checkpoint(self, mission_id: UUID, value: str) -> Mission:
        return await self._run(lambda store: store.checkpoint(mission_id, value))

    async def events(self, mission_id: UUID) -> list[MissionEvent]:
        return await self._run(lambda store: store.events(mission_id))

    async def save_approval(self, request: ApprovalRequest) -> None:
        await self._run(lambda store: store.save_approval(request))

    async def get_approval(self, approval_id: UUID) -> dict[str, Any]:
        return await self._run(lambda store: store.get_approval(approval_id))

    async def list_approvals(self, mission_id: UUID | None = None) -> list[dict[str, Any]]:
        return await self._run(lambda store: store.list_approvals(mission_id))

    async def resolve_approval(
        self,
        approval_id: UUID,
        *,
        approved: bool,
        resolved_by: str,
        request_hash: str,
        arguments: dict[str, object] | None = None,
    ) -> None:
        await self._run(
            lambda store: store.resolve_approval(
                approval_id,
                approved=approved,
                resolved_by=resolved_by,
                request_hash=request_hash,
                arguments=arguments,
            )
        )
