from pathlib import Path

import pytest

from agent_company_core import MissionCreate, MissionEngine, MissionStatus, RiskLevel
from agent_company_core.memory import SQLiteMemoryStore
from agent_company_core.permissions import ApprovalRequest, ApprovalResolution
from agent_company_core.persistence import InMemoryStore


def test_isolated_missions_and_ordered_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with InMemoryStore() as store, InMemoryStore() as other:
        request = MissionCreate(title="Demo", objective="Test storage", idempotency_key="demo")
        first = store.create_mission(request)
        assert store.create_mission(request).id == first.id
        assert not other.list_missions()
        assert other.create_mission(request).id != first.id

        with pytest.raises(ValueError, match="invalid mission transition"):
            store.set_status(first.id, MissionStatus.COMPLETED)
        store.set_status(first.id, MissionStatus.QUEUED)
        store.assign_agents(first.id, ["reviewer"])
        store.checkpoint(first.id, "stage-one")
        latest = store.create_mission(MissionCreate(title="Next", objective="List missions"))
        assert [m.id for m in store.list_missions()] == [latest.id, first.id]
        saved = store.get_mission(first.id)
        assert saved.assigned_agents == ["reviewer"]
        assert saved.checkpoint == "stage-one"
        assert [e.sequence for e in store.events(first.id)] == [1, 2, 3, 4]
    assert not list(tmp_path.iterdir())


def test_approval_resolution_keeps_exact_hash_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with InMemoryStore() as store:
        engine = MissionEngine(store=store, memory=SQLiteMemoryStore(tmp_path / "memory.db"))
        request = ApprovalRequest.create(
            action="review",
            target="draft",
            arguments={},
            risk=RiskLevel.HIGH,
            requested_by="reviewer",
            mission_id=None,
        )
        store.save_approval(request)
        with pytest.raises(PermissionError, match="exactly match"):
            engine.resolve_approval(
                request.id,
                ApprovalResolution(approved=True, resolved_by="owner", request_hash="wrong"),
            )
        assert store.get_approval(request.id)["status"] == "pending"
        engine.resolve_approval(
            request.id,
            ApprovalResolution(
                approved=True, resolved_by="owner", request_hash=request.request_hash
            ),
        )
        assert store.list_approvals()[0]["status"] == "approved"
