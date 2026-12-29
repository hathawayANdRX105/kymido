# Work tracking with the `goal` tool

- Declare the session's main objective once with `goal(action="set", title=...)`.
- Keep one focus sub-task open at a time and move with `goal(action="focus_next", title=...)`.
- Each focus has a budget of {{budget_tools}} tool calls. One `focus_extend` may add up to {{extend_tools}} more to the current focus.
- When the task is done, close with `goal(action="done")` and write the final report in the same response.
