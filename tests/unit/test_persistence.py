from pathlib import Path
from uuid import uuid4

import pytest

from agent_company_core import MissionCreate, MissionStatus
from agent_company_core.memory import MemoryItem, SQLiteMemoryStore
from agent_company_core.persistence import SQLiteStore


def test_mission_idempotency_and_event_sequence(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    request = MissionCreate(title="Build", objective="An objective", idempotency_key="same")
    first = store.create_mission(request)
    second = store.create_mission(request)
    assert first.id == second.id
    store.set_status(first.id, MissionStatus.QUEUED)
    store.set_status(first.id, MissionStatus.RUNNING)
    assert [event.sequence for event in store.events(first.id)] == [1, 2, 3]


def test_event_filters_preserve_mission_and_sequence(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    mission = store.create_mission(MissionCreate(title="Build", objective="Build an app"))
    other = store.create_mission(MissionCreate(title="Test", objective="Test the app"))
    for mission_id in (other.id, mission.id):
        store.set_status(mission_id, MissionStatus.QUEUED)
        store.set_status(mission_id, MissionStatus.RUNNING)
        store.set_status(mission_id, MissionStatus.COMPLETED)

    events = store.events(mission.id)
    kinds = ["mission.completed", "mission.queued", "mission.running"]
    assert store.events(mission.id, event_types="mission.running") == [events[2]]
    assert store.events(mission.id, event_types=kinds, limit=2) == events[1:3]
    assert store.events(mission.id, event_types=kinds, after_sequence=2) == events[2:]
    assert store.events(mission.id, after_sequence=2, limit=1) == [events[2]]
    assert store.events(mission.id, event_types=[]) == []
    assert store.events(mission.id, event_types=["mission.unknown"]) == []
    assert store.events(uuid4(), event_types=kinds) == []
    assert store.events(mission.id) == events


def test_event_query_rejects_invalid_bounds(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="after_sequence"):
        store.events(uuid4(), after_sequence=-1)
    for limit in (0, -1):
        with pytest.raises(ValueError, match="limit"):
            store.events(uuid4(), limit=limit)


def test_memory_survives_new_store_instance(tmp_path: Path) -> None:
    path = tmp_path / "state.sqlite3"
    SQLiteMemoryStore(path).remember(MemoryItem(content="durable fact", scope="project"))
    matches = SQLiteMemoryStore(path).search("durable", scope="project")
    assert len(matches) == 1
