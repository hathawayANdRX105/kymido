Read a text file or selected lines. Use `grep` to find an unknown path or line, then read the surrounding text.

# Parameters

- `path` — required, relative to the session working directory. A path using `..` to leave it is rejected. Reads follow symlinks.
- `offset` — optional, the first line, starting at 1. Omit it and `limit` to read the whole file. An offset beyond EOF fails.
- `limit` — optional, how many lines to return. It needs `offset`, and defaults to 1 when you give `offset` alone. A count extending past EOF reads through EOF.

# Results

- The header gives the `file_hash` for `write.expected_hash`, the line range, and the file's total line count after a slash, as in `lines: 24-31/200`.
- When the result has `next_offset`, more lines follow: read again with that value as `offset`.
- To read to the end of a file from an offset, pass a `limit` larger than the lines left, for example the total count from the header.
- Empty files are readable.
- If the file is binary, over 512 MiB, or has a line too large to return, use `bash` with a targeted command.
- If the file changes before an edit, read it again.

Example, one call per line:
```json
{"path":"src/config.py"}
{"path":"src/config.py","offset":24,"limit":8}
```
