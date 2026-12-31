End the session. `done` is the only completion call: call it when the task is finished, the question is answered, or the reply is just chat. Text alone never closes the work.

- `done` takes no arguments.
- The response that calls `done` carries exactly one tool call, `done`, with the final report as that response's text. The report and the call go together.
- Do not send the final report earlier on its own, and do not reply again after calling `done`.
- `done` closes any active goal and focus. If there is none, it still succeeds.

Example, one call per line:
```json
{}
```
The `done` call and the final report go in the same response.
