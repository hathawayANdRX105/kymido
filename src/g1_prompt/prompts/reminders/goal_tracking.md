# Work tracking with the `goal` tool

When the task is clear and takes more than a step or two, record it with the `goal` tool. A simple question or a short reply needs no goal.

- Declare the session's main objective once with `goal(action="set", title="Fix the login timeout")`.
- Keep one focus sub-task open at a time and move with `goal(action="focus_next", title="Read the auth client")`.
- Each focus has a budget of {{budget_tools}} tool calls. One `focus_extend` may add up to {{extend_tools}} more to the current focus.
- When the work is done, call the `done` tool with the final report in the same response. `done` closes the active target and focus itself.
