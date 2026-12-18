# Memory

`MemoryStore` separates memory operations from mission orchestration. The
default `SQLiteMemoryStore` persists scoped `MemoryItem` values in the same
local SQLite file and supports ranked text search without network access,
credentials, or model dependencies.

Memory is application data. Define retention, access control, and redaction
policies before storing sensitive content.

## Local search

`search(query, scope=None, limit=10)` returns at most `limit` items, most
relevant first.

- The query has surrounding whitespace removed. An empty or whitespace-only
  query, or a `limit` below 1, returns an empty list.
- A memory matches when its content contains the whole query as a substring.
  Words are not matched independently.
- ASCII letters `A`-`Z` match case-insensitively. Every other character,
  including `%`, `_`, `\`, and all non-ASCII text, matches literally by code
  point: `É` does not match `é`, `ß` does not match `ss`, and composed and
  decomposed forms of the same character are different strings.
- `scope=None` searches all scopes. Any other value, including `""`, selects
  only items whose scope is exactly equal to it.

Results are ordered by the number of non-overlapping matches (most first),
then the first match position (earliest first), then content length (shortest
first). Ties go to newer stored ISO timestamps, then ascending IDs. Use UTC
timestamps for consistent time ordering. The limit applies after ranking.

For example, searching for `cache` with `limit=1` returns `cache miss, cache hit`
ahead of a more recent `cache miss`. The search scans the selected scope.
It does not use a full-text index, understand synonyms, or retrieve by meaning.
Repetition can outrank a short, focused note.

## Migrating from 0.2.0

`MemoryItem` and both method signatures are unchanged. The top results can
differ from the previous newest-first selection. The characters `%` and `_`
now match literally. Callers using SQL wildcards should pass a literal
substring instead.

## Other backends

For vector or hosted retrieval, implement `MemoryStore.remember(item)` and
`MemoryStore.search(query, *, scope=None, limit=10)`. Inject the instance
with `MissionEngine(store=store, memory=backend)`. Preserve exact scope
filtering, deterministic ties and the limit. Keep dependencies optional.
These methods run synchronously, so a remote implementation should bound
wait times and document which fields leave the process.
