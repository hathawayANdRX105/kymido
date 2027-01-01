Track what this session is working on: one long-term target and the current sub-task focus. The target is the whole job, and each focus is one part of it.

Call `goal` when the task is clear and takes more than a step or two. A simple question or a short reply needs no goal.

# Actions

- `set` — open the target with a `title`, the task this session is doing, and an optional `brief`. It is refused while a target is still open: cancel it first, or close it with `goal(action="done")`.
- `update` — rewrite the target's title and brief. Give `title`, `brief` or both, and the fields you leave out keep their value.
- `show` — list the target and the most recent focuses. `limit` defaults to 20, `offset` counts back from the newest, and the output states the total.
- `focus_next` — close the current focus and open the next one. Its `title` is the next sub-task and `brief` is optional. Only one focus is open at a time.
- `cancel` — give up the target and the active focus.
- `done` — close the completed target and active focus before your final reply. No arguments.

# Focus budget

- A focus starts with a budget of {{budget}} tool calls, counted from when it opens. Every tool call except `goal` counts toward it.
- When the budget runs out, other tool calls are refused, while `goal` and `help` still work. Move on with `focus_next` for the next sub-task.

Example, one call per line:
```json
{"action":"set","title":"Fix the login timeout"}
{"action":"focus_next","title":"Read the auth client"}
```
Close the goal first with `goal(action="done")` or `goal(action="cancel")`, then send your final reply as plain text.
