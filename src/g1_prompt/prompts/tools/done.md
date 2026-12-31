End the session. Call `done` when the task is finished, the question is answered, or the reply is just chat. It is the only completion call, and text alone never closes the work.

- Normal ending: the final report is the text of the response that calls `done`, and `done` is its only tool call. The report is never an argument to `done`.
- If the report was already written in an earlier response, call `done` with no text.
- `done` takes no arguments. It closes an active goal and focus itself, so ending with a goal still open needs no `focus_next` or `cancel`.
