Track what this session is working on: one long-term target and the current sub-task focus. The target is the whole job, and each focus is one part of it.

# Actions

- `set` — open the target with a `title` and an optional `brief`. It is refused while a target is still open: close it first with `done`, or give it up with `cancel`.
- `update` — rewrite the target's title and brief.
- `show` — list the target and the most recent focuses. `limit` defaults to 20, `offset` counts back from the newest, and the output states the total.
- `focus_next` — close the current focus and open the next one. It takes a `title` and an optional `brief`.
- `focus_extend` — keep the same focus and add `count` extra tool calls, up to {{extend_max}}. Each focus may extend only once.
- `done` — the only completion call. It closes the target and the focus.

# Focus budget

- A focus starts with a budget of {{budget}} tool calls, counted from when it opens. Every tool call other than `goal` counts toward it.
- When the budget runs out, tool calls are refused until you move on with `focus_next`, or extend the current focus once with `focus_extend`.

# Completion

`done` is the only completion call. Write the final report in the text of the same response that makes the call, and call no other tool there. Example, one call per line:
```json
{"action":"set","title":"fix the login timeout"}
{"action":"focus_next","title":"read the auth client"}
{"action":"done"}
```
The `done` call and the final report go in the same response.
