Read a text file or selected lines. Use `grep` to find an unknown path or line, then read the surrounding text.

# Parameters

- `path` — required, relative to the session working directory. A path using `..` to leave it is rejected. Reads follow symlinks.
- `offset` — optional, the first line, starting at 1. Omit it and `limit` to read the whole file. An offset beyond EOF fails.
- `limit` — optional, a positive count. Requires `offset` and defaults to 1. A count extending past EOF reads through EOF.

# Results

- Results include original line numbers and `file_hash` for `write.expected_hash`.
- If `next_offset` appears, continue from it. For a bounded request, subtract returned lines from the requested count. To continue through EOF, use `TOTAL-next_offset+1` from the read result as `limit`.
- Empty files are readable.
- If the file is binary, over 512 MiB, or has a line too large to return, use `bash` with a targeted command.
- If the file changes before an edit, read it again.

Example: `{"path":"src/config.py"}` reads the whole file. `{"path":"src/config.py","offset":24,"limit":8}` reads lines 24 through 31.
