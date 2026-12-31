Track what this session is working on: one long-term target and the current sub-task focus. The target is the whole job, and each focus is one part of it.

Call `goal` when the task is clear and takes more than a step or two. A simple question or a short reply needs no goal.

# Actions

- `set` — open the target with a `title` and an optional `brief`. It is refused while a target is still open: cancel it first, or end the session with `done`.
- `update` — rewrite the target's title and brief. Give `title`, `brief` or both, and the fields you leave out keep their value.
- `show` — list the target and the most recent focuses. `limit` defaults to 20, `offset` counts back from the newest, and the output states the total.
- `focus_next` — close the current focus and open the next one, with a `title` and an optional `brief`. Only one focus is open at a time.
- `focus_extend` — keep the same focus and add `count` extra tool calls, from 0 up to {{extend_max}}. Each focus may extend only once, and omitting `count` adds the maximum.
- `cancel` — give up the target and the active focus.

# Focus budget

- A focus starts with a budget of {{budget}} tool calls, counted from when it opens. Every tool call except `goal` counts toward it.
- When the budget runs out, other tool calls are refused, while `goal`, `help` and `done` still work. Move on with `focus_next`, or extend the current focus once with `focus_extend`.

Example, one call per line:
```json
{"action":"set","title":"fix the login timeout"}
{"action":"focus_next","title":"read the auth client"}
```
To end the session, call the `done` tool, not `goal`.
