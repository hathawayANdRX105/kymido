Track what this session is working on: one long-term target and the current sub-task focus. Call it when the task is clear and takes more than a step or two. A simple question or a short reply needs no goal.

- `set` opens the target with a title. A target already open must be cancelled first, or closed by `done`.
- `focus_next` closes the current focus and opens the next one, one at a time.
- Each focus has a budget of {{budget}} tool calls, and `focus_extend` adds up to {{extend_max}} more once.
- When the work ends, call `done`: it closes the target and focus itself.
