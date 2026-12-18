import unicodedata
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from agent_company_core.memory import MemoryItem, SQLiteMemoryStore

BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)


def _item(
    number: int,
    content: str,
    *,
    scope: str = "default",
    minutes: int = 0,
) -> MemoryItem:
    return MemoryItem(
        content=content,
        scope=scope,
        id=UUID(int=number),
        created_at=BASE_TIME + timedelta(minutes=minutes),
    )


@pytest.fixture
def store(tmp_path: Path) -> SQLiteMemoryStore:
    return SQLiteMemoryStore(tmp_path / "memory.sqlite3")


def _contents(items: list[MemoryItem]) -> list[str]:
    return [item.content for item in items]


def _ids(items: list[MemoryItem]) -> list[int]:
    return [item.id.int for item in items]


def test_ranks_by_occurrences_then_position_then_length(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "notes mention cache once", minutes=5))
    store.remember(_item(2, "cache cache twice", minutes=0))
    store.remember(_item(3, "cache first but longer text", minutes=1))
    store.remember(_item(4, "cache first", minutes=2))
    store.remember(_item(5, "unrelated", minutes=9))

    assert _contents(store.search("cache")) == [
        "cache cache twice",
        "cache first",
        "cache first but longer text",
        "notes mention cache once",
    ]


def test_ties_break_by_newest_then_id(store: SQLiteMemoryStore) -> None:
    store.remember(_item(3, "same fact", minutes=1))
    store.remember(_item(2, "same fact", minutes=1))
    store.remember(_item(1, "same fact", minutes=0))
    store.remember(_item(4, "same fact", minutes=2))

    assert _ids(store.search("fact")) == [4, 2, 3, 1]
    assert _ids(store.search("fact")) == [4, 2, 3, 1]


def test_occurrences_are_non_overlapping(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "aaa", minutes=1))
    store.remember(_item(2, "aa aa", minutes=0))

    # "aaa" contains one non-overlapping "aa"; "aa aa" contains two.
    assert _ids(store.search("aa")) == [2, 1]


def test_limit_is_applied_after_ranking(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "deploy deploy deploy", minutes=0))
    for number in range(2, 12):
        store.remember(_item(number, f"deploy note {number}", minutes=number))

    assert _ids(store.search("deploy", limit=1)) == [1]
    assert len(store.search("deploy", limit=3)) == 3
    assert len(store.search("deploy")) == 10
    assert len(store.search("deploy", limit=100)) == 11


@pytest.mark.parametrize("limit", [0, -1])
def test_non_positive_limit_returns_nothing(store: SQLiteMemoryStore, limit: int) -> None:
    store.remember(_item(1, "fact"))
    assert store.search("fact", limit=limit) == []


def test_scope_filter_is_exact(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "shared fact", scope="project", minutes=1))
    store.remember(_item(2, "shared fact", scope="Project", minutes=2))
    store.remember(_item(3, "shared fact", scope="", minutes=3))
    store.remember(_item(4, "shared fact", scope="project-archive", minutes=4))

    assert _ids(store.search("fact")) == [4, 3, 2, 1]
    assert _ids(store.search("fact", scope="project")) == [1]
    assert _ids(store.search("fact", scope="")) == [3]
    assert store.search("fact", scope="missing") == []


@pytest.mark.parametrize("query", ["", "   ", "\t\n", "\u3000"])
def test_empty_or_whitespace_query_returns_nothing(store: SQLiteMemoryStore, query: str) -> None:
    store.remember(_item(1, "fact with spaces"))
    assert store.search(query) == []


def test_query_strips_outer_whitespace_but_keeps_inner(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "release plan"))
    store.remember(_item(2, "release  plan"))

    assert _ids(store.search("  release plan\n")) == [1]
    assert _ids(store.search("release  plan")) == [2]


@pytest.mark.parametrize("query", ["%", "_", "100%", "a_b", "\\"])
def test_like_wildcards_match_literally(store: SQLiteMemoryStore, query: str) -> None:
    store.remember(_item(1, "plain text without wildcards"))
    store.remember(_item(2, "progress is 100% for a_b in folder\\temp"))

    assert _ids(store.search(query)) == [2]


def test_ascii_letters_are_case_insensitive(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "Durable FACT"))

    assert _ids(store.search("durable fact")) == [1]
    assert _ids(store.search("DURABLE")) == [1]


def test_non_ascii_text_matches_by_exact_code_point(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "Café ÉTÉ", minutes=1))
    store.remember(_item(2, "記憶の検索は決定的です", minutes=2))
    store.remember(_item(3, "Straße 🚀 launch", minutes=3))

    assert _ids(store.search("café")) == [1]
    assert _ids(store.search("été")) == []
    assert _ids(store.search("ÉTÉ")) == [1]
    assert _ids(store.search("検索")) == [2]
    assert _ids(store.search("🚀")) == [3]
    assert _ids(store.search("strasse")) == []
    assert _ids(store.search("STRAßE")) == [3]


def test_unicode_is_not_normalized(store: SQLiteMemoryStore) -> None:
    composed = unicodedata.normalize("NFC", "café")
    decomposed = unicodedata.normalize("NFD", "café")
    store.remember(_item(1, composed))

    assert _ids(store.search(composed)) == [1]
    assert store.search(decomposed) == []


def test_text_after_embedded_nul_is_searchable(store: SQLiteMemoryStore) -> None:
    store.remember(_item(1, "before\x00after"))

    assert _contents(store.search("after")) == ["before\x00after"]


def test_round_trips_item_fields(store: SQLiteMemoryStore) -> None:
    item = MemoryItem(
        content="ranked fact",
        scope="project",
        key="k1",
        metadata={"source": "fixture", "n": 1},
        id=UUID(int=7),
        created_at=BASE_TIME,
    )
    store.remember(item)

    assert store.search("ranked", scope="project") == [item]
