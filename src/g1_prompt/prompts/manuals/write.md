Create a text file, replace the whole file, or edit a range of lines.

# Parameters

- `path` — required, relative to the session working directory. A path using `..` to leave it is rejected.
- `content` — required replacement text. Without range fields, replaces the whole file. In range mode, replaces the selected lines and may contain any number of lines. Empty text deletes the selected range or empties the whole file when no range is given.
- `offset` — optional, the first line, starting at 1. Requires an existing file. Omit it and `limit` to replace the whole file.
- `limit` — optional, a nonnegative count. Requires `offset` and defaults to 1. Zero inserts before `offset`. For append, use `total_lines+1` from `read` with zero. The range must fit in the file.
- `expected_hash` — required for an existing file. Use the 64-character `file_hash` from `read` or the last successful write. Omit when creating a new file.

# Behavior

- For an existing file, read it first and pass its `file_hash` as `expected_hash`.
- Copy content without `read`'s line-number prefixes.
- Range edits keep nearby line endings and the file's final newline state.
- Writes are atomic, and success returns a `file_hash` for the next edit. If the hash or range is stale, read again and retry.
- Files and content must be UTF-8 text without NUL bytes and stay within 512 MiB.
- New-file writes fail if the destination exists. A symlink at the destination is refused, while parent-directory symlinks are followed.
- Use `bash` with a targeted command for binary files or data over the limit.

Example: `{"path":"note.txt","content":"hello\n"}` creates a file and missing parent directories. `{"path":"note.txt","offset":2,"limit":2,"content":"first\nsecond\nthird","expected_hash":"<file_hash>"}` replaces two lines with three.
