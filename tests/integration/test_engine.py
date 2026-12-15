from pathlib import Path

import pytest

from agent_company_core import MissionCreate, MissionStatus
from agent_company_core.models import FakeModel
from agent_company_core.orchestration import MissionEngine
from agent_company_core.persistence import SQLiteStore


@pytest.mark.asyncio
async def test_fake_model_workflow_is_durable(tmp_path: Path) -> None:
    path = tmp_path / "state.sqlite3"
    engine = MissionEngine(
        store=SQLiteStore(path),
        providers={
            "fast": FakeModel("finished"),
            "reasoning": FakeModel("finished"),
            "vision": FakeModel("finished"),
        },
    )
    mission = engine.create_mission(
        MissionCreate(title="Example", objective="Complete a harmless example")
    )
    result = await engine.run_mission(mission.id)
    assert result.status is MissionStatus.COMPLETED
    assert SQLiteStore(path).get_mission(mission.id).status is MissionStatus.COMPLETED


@pytest.mark.asyncio
async def test_stop_prevents_new_model_work(tmp_path: Path) -> None:
    model = FakeModel()
    engine = MissionEngine(
        store=SQLiteStore(tmp_path / "state.sqlite3"),
        providers={"fast": model, "reasoning": model, "vision": model},
    )
    mission = engine.create_mission(MissionCreate(title="Stopped", objective="Should not run"))
    engine.request_stop("operator request")
    result = await engine.run_mission(mission.id)
    assert result.status is MissionStatus.STOPPED
    assert not model.requests


@pytest.mark.asyncio
async def test_scripted_approval_and_fallback(tmp_path: Path) -> None:
    primary = FakeModel(script=["approval", "failure"])
    fallback = FakeModel("recovered", script=["success"])
    engine = MissionEngine(
        store=SQLiteStore(tmp_path / "missions.db"),
        providers={"fast": primary, "reasoning": fallback},
    )

    first = engine.create_mission(MissionCreate(title="Review", objective="First step"))
    result = await engine.run_mission(first.id)
    assert result.status is MissionStatus.WAITING_APPROVAL
    assert len(engine.store.list_approvals(first.id)) == 1
    assert not fallback.requests

    second = engine.create_mission(MissionCreate(title="Retry", objective="Second step"))
    result = await engine.run_mission(second.id)
    assert result.status is MissionStatus.COMPLETED
    assert result.summary == "recovered"
    assert len(fallback.requests) == 1


@pytest.mark.asyncio
async def test_stop_does_not_consume_scripted_step(tmp_path: Path) -> None:
    model = FakeModel(script=["approval"])
    engine = MissionEngine(store=SQLiteStore(tmp_path / "missions.db"), providers={"fast": model})
    mission = engine.create_mission(MissionCreate(title="Stop", objective="Pending work"))
    engine.request_stop()
    assert (await engine.run_mission(mission.id)).status is MissionStatus.STOPPED
    assert not model.requests

    engine.clear_stop()
    # STOP is terminal for the original mission. A new one still gets step one.
    next_mission = engine.create_mission(MissionCreate(title="Next", objective="Review work"))
    assert (await engine.run_mission(next_mission.id)).status is MissionStatus.WAITING_APPROVAL
