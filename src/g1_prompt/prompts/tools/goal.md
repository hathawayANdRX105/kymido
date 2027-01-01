Track what this session is working on: one long-term target and the current sub-task focus. Call it when the task is clear and takes more than a step or two. A simple question or a short reply needs no goal.

When a target or focus already exists, its state is in the system prompt as `target:` and `Recent focuses`, so act on it directly instead of calling `show` first.

- `set` opens the target, its `title` naming the task this session is doing. A target already open must be cancelled first, or closed with `goal(action="done")`.
- `update` rewrites the open target's `title` or `brief` when the work turns out to be different.
- `focus_next` closes the current focus and opens the next one, its `title` naming that next sub-task. Only one focus is open at a time.
- `show` lists the target and the recent focuses. `cancel` gives the target and the active focus up.
- Each focus has a budget of {{budget}} tool calls, and moving to the next focus resets it.
- `done` (`goal(action="done")`) closes the target and focus when the work is finished, and `cancel` gives them up. Then reply to the user.

Example, one call per line:
```json
{"action":"set","title":"Fix the login timeout"}
{"action":"focus_next","title":"Read the auth client"}
{"action":"update","title":"Fix the session timeout on mobile"}
```
