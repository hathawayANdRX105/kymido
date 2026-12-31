Run terminal commands for builds, tests, package operations and other command-line work in the session working directory.

# Parameters

- `command` — required, the complete script. Quote paths with spaces.
- `timeout` — optional, in milliseconds. Defaults to 180000 for 3 minutes, maximum 600000 for 10 minutes. Raise it for long builds or test runs.

# Behavior

- Each call starts a fresh process, so directory changes and variables do not persist between calls.
- Commands may read or modify paths outside the working directory.
- Each output stream is limited to 32 KiB.
- A nonzero exit code marks the result failed, and stderr is returned separately in the output.
- Use commands installed on the execution host.

Example, one call per line:
```json
{"command":"printf '%s\n' hello"}
```
