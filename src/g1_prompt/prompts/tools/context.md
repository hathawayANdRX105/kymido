Compose the structured handoff context during a compaction. This is the only writable tool of the internal compaction session. Write the context section by section, then finalize it with `commit`.

# Actions

- `write` — takes `section` and `text` and writes or rewrites one section. A later write overwrites the whole section.
- `drop` — deletes a written section.
- `show` — returns the composed content so far. Pass `section` for that section's text, or `compiled=true` for the final compiled text the next model will see, and without either it lists every written section.
- `commit` — finalizes. It requires the `objective` section to be written first, and it fails if any action in this round failed. Fix the failures, then commit again.

# What to write

Write plain text for the next model: one short line per point, no prose paragraphs, no markdown headings, tables or code fences — the section name is already the label. Put in what the next model needs to continue the work: the task, constraints, decisions, what is done, in progress or blocked, the next steps, important files and facts that cannot easily be looked up. Do not narrate the exchange message by message and do not restate the compaction process.

# Sections

- `objective` — the task in one or two sentences.
- `requirements` — constraints, preferences and scope.
- `decisions` — what was decided and why.
- `completed`, `active`, `blocked` — work state.
- `next_move` — ordered next actions.
- `relevant_files` — path and why, at most 15.
- `important_context` — facts the next model needs and cannot easily look up.

# References

Cite `[seq=N]` or `[focus=K]` when a point needs a lookup handle. `[seq=N]` is a real anchor in the rendered history and ranges like `[seq=10-15]` are allowed, while `[focus=K]` is a declared focus id. Both are validated on write: a wrong one fails with the exact bad id, and they are stripped from the final context.
