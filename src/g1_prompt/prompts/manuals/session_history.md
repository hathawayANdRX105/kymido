Look up the session history that compaction has replaced. It becomes available only after a compaction, because the live context then keeps only the summary and recent exchanges.

# Actions

- `summary` — an outline of the latest compaction summary, built from the same summary shown as `[context summary]`: one line per section with the section's first line and line count. Pass `section` to read that section's full body.
- `list` — a one-line index of every record by `seq`, oldest first. It is paginated: pass `limit`, default 20, and `offset`. The header states the total count.
- `query` — search record contents for a case-insensitive substring `pattern`, like grep. It searches user, assistant and reasoning text, tool calls, tool results and summaries. Pass `pattern` and optionally `limit` and `offset`. Each match shows its `seq` and a snippet.
- `read` — the full text of one record by its `seq` from `list` or `query`.

A `seq` is a record id from `list` or `query`, and a seq that does not exist fails.

Example, one call per line:
```json
{"action":"summary"}
{"action":"query","pattern":"timeout"}
{"action":"read","seq":42}
```
