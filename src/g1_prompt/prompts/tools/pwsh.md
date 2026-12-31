Run PowerShell 7 commands for builds, tests, package operations and other command-line work in the session working directory.

# Parameters

- `command` — required, the complete script. Use `$env:NAME` for environment variables, single quotes for literal strings and `-LiteralPath` when a path contains wildcard characters.
- `timeout` — optional, in milliseconds. Defaults to 180000 for 3 minutes, maximum 600000 for 10 minutes. Raise it for long builds or test runs.

# Behavior

- Each call starts a fresh noninteractive process without loading a profile, so directory changes and variables do not persist between calls.
- Commands may read or modify paths outside the working directory.
- Each output stream is limited to 32 KiB.
- PowerShell errors stop the script, the last native command's exit code becomes the process exit code, and stderr is included in the result.

Example, one call per line:
```json
{"command":"Get-ChildItem -LiteralPath ."}
```
