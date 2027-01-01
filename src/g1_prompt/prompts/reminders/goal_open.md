You stopped while the session's goal is still open. Do not finish or hand off yet. Continue working until the goal is closed.

- When the goal is actually done, call `goal(action="done")` to close the target and focus.
- If the goal should be abandoned, call `goal(action="cancel")`.
- Then write your final reply to the user. A stop without that close is not accepted as the final reply.
