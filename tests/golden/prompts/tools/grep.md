Search file contents to locate symbols, references, imports, configuration keys, errors, or TODOs. Use read to inspect a known file. Every call MUST include `pattern` as a regex, `path` as a file or directory inside the session cwd, and `glob` as the candidate-file filter. Directories are searched recursively, and `glob` filters files rather than directory traversal, so narrow path first. Example, one call per line:
```json
{"pattern":"TODO","path":"src/tool","glob":"*.py"}
```
Optional: `fixed_strings=true` matches literal text, `context=N` adds surrounding lines, and `limit=N` caps returned output lines with context, default 200. Matching is case-insensitive by default, and `case_insensitive=false` gives exact case. Directory traversal skips hidden and ignore-excluded entries by default. `include_hidden_and_ignored=true` includes both within the same path and glob, without lifting binary, size or fixed directory exclusions. Example, one call per line:
```json
{"pattern":"timeout","path":"src/.config","glob":"*.toml","include_hidden_and_ignored":true}
```
Each search has a 3-minute cooperative budget, 100,000 traversal entries, 10,000 files, and 64 MiB total input. One blocking filesystem or regex operation may overrun the budget. Limits produce incomplete or truncated results, not proof of no matches. Before retrying, narrow path/glob and check hidden/ignore filtering, and enable inclusion only in that narrowed scope when needed.