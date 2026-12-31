End the session. `done` is the only completion call: call it when the task is finished, the question is answered, or the reply is just chat. Text alone never closes the work.

- `done` takes no arguments. The report is never passed to it: it is the text of the response, so the user reads it as the reply.
- Normal ending: write the final report as the text of the response that also calls `done`. Report and call arrive together, and `done` is the only tool call in that response.
- If the report is already written in an earlier response, call `done` with no text. That earlier report becomes the final one.
- Do not send the report alone first, and do not reply again after calling `done`.
- Ending while a goal is still open: call `done` as usual. It closes the active target and focus itself, so no `focus_next` or `cancel` is needed, and it succeeds when there is nothing to close.

Example of a normal ending, with the final report as the response text:
```json
{}
```
The `done` call and the final report go in the same response.
