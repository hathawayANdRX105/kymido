Run terminal commands for builds, tests, package operations and other command-line work in the session working directory. Required command contains the complete script. Example, one call per line:
```json
{"command":"printf '%s\n' hello"}
```
Quote paths with spaces and use commands installed on the execution host. Each call starts a fresh process, so directory changes and variables do not persist between calls. Commands may read or modify paths outside the working directory. Calls time out after 3 minutes by default, and pass `timeout` in milliseconds to change it up to 10 minutes. Each output stream is limited to 32 KiB. A nonzero exit code marks the result failed, and stderr is returned separately in the output.