Create a text file, replace the whole file, or edit a range of lines.

# Parameters

- `path` — required, relative to the session working directory. A path using `..` to leave it is rejected.
- `content` — required replacement text. Without range fields it replaces the whole file. In range mode it replaces the selected lines and may hold any number of lines. Empty text deletes the selected range, or empties the whole file when no range is given.
- `offset` — optional, the first line, starting at 1. It needs an existing file. Omit it and `limit` to replace the whole file.
- `limit` — optional, how many lines the range covers, and zero is allowed. It needs `offset`, and defaults to 1. Zero inserts `content` before `offset`. The range must fit in the file.
- `expected_hash` — required for an existing file, the `file_hash` from `read` or from the last successful write. Omit it only when creating a new file.

# Behavior

- To append, pass `offset` one past the last line and `limit` zero. The header from `read` gives the total line count.
- Copy content from `read` without its line-number prefixes.
- Range edits keep nearby line endings and the file's final newline state.
- A successful write returns the new `file_hash` for the next edit. If the hash or the range is stale, read again and retry.
- Files and content must be UTF-8 text without NUL bytes and stay within 512 MiB.
- A new-file write fails if the destination exists. A symlink at the destination is refused, while symlinks in parent directories are followed.
- Use `bash` with a targeted command for binary files or data over the limit.

Example, one call per line:
```json
{"path":"note.txt","content":"hello\n"}
{"path":"note.txt","offset":2,"limit":2,"content":"first\nsecond\nthird","expected_hash":"<file_hash from read>"}
```
The first creates the file and its missing parent directories. The second replaces two lines with three.
