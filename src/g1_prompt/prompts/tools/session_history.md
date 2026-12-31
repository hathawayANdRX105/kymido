Look up the session history that compaction has replaced. It becomes available only after a compaction, because the live context then keeps only the summary and recent exchanges.

# Actions

- `summary` — the latest compaction summary as an outline, the same text shown as `[context summary]`. One line per section with its first line and line count. Pass `section` to read that section's full body.
- `list` — a one-line index of every record by `seq`, oldest first. It is paginated: pass `limit`, default 20, and `offset`. The header states the total count.
- `query` — search record contents for a case-insensitive substring `pattern`, like grep. It searches user, assistant and reasoning text, tool calls, tool results and summaries. Pass `pattern` and optionally `limit` and `offset`. Each match shows its `seq` and a snippet.
- `read` — the full text of one record by its real `seq`.

A `seq` is the record id shown as `[seq=N]` in the compacted history, and a seq that does not exist fails.

Example, one call per line:
```json
{"action":"summary"}
{"action":"query","pattern":"timeout"}
{"action":"read","seq":42}
```
