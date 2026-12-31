Search file contents to locate symbols, references, imports, configuration keys, errors, or TODOs. Use `read` to inspect a known file.

# Parameters

- `pattern` — required, a regular expression. Set `fixed_strings=true` for literal text.
- `path` — required, a single file, or a directory scanned recursively inside the session cwd. Keep it narrow.
- `glob` — required, the candidate-file filter. `*` can cross directory separators, at most one `**`, and a `!` prefix excludes. It filters files rather than directory traversal, so narrow `path` first.
- `fixed_strings` — optional, treat `pattern` as literal text instead of a regex.
- `context` — optional, include this many surrounding lines on each side, defaults to 0, maximum 100.
- `limit` — optional, maximum output lines to return, context lines included, defaults to 200, which is also the cap.
- `case_insensitive` — optional, match without case sensitivity, defaults to true.
- `include_hidden_and_ignored` — optional, include hidden paths and ignore-excluded files together, still confined to the required path and glob. Defaults to false.

# Limits

- Each search has a 3-minute cooperative budget, 100,000 traversal entries, 10,000 files, and 64 MiB total input. One blocking filesystem or regex operation may overrun the budget.
- Limits produce incomplete or truncated results, not proof of no matches. Before retrying, narrow `path` and `glob` and check hidden and ignore filtering, and enable inclusion only in that narrowed scope when needed.

Example, one call per line:
```json
{"pattern":"TODO","path":"src/tool","glob":"*.py"}
{"pattern":"timeout","path":"src/.config","glob":"*.toml","include_hidden_and_ignored":true}
```
