Look up this session's tools. Call it when a tool call failed or when you are unsure which tool, action or argument to use.

# Actions

- `list` — names every tool available right now with a one-line summary. Omitting `action` does the same as `list`.
- `query` — takes `tool`, a tool name from `list`, and returns that tool's full description, examples and parameter table with each parameter's name, type, whether it is required or optional, allowed values and meaning.

An unknown tool name fails and names the tools that exist.

Example, one call per line:
```json
{"action":"list"}
{"action":"query","tool":"goal"}
```
