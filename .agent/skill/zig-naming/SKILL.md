---
name: zig-naming
description: Zig naming conventions for types, functions, values, files, errors and tags. Use when writing or reviewing Zig identifiers, or when a name drifts from the codebase style.
---

# Zig naming

## Casing

| Element | Case | Example |
| --- | --- | --- |
| Type, struct, enum, union, opaque | TitleCase | `PromptStream`, `ToolsetBuilder` |
| Function | camelCase | `prepareTurn`, `readU32Be` |
| Function that returns a `type` | TitleCase | `ArrayList` |
| Variable, field, parameter, constant | snake_case | `context_window`, `max_attempts` |
| Namespace struct (zero fields) or file | snake_case | `std.mem`, `harness_config` |
| Error name | TitleCase | `ModelRequired`, `InvalidPath` |
| Enum field | snake_case | `round_robin`, `low` |
| Generic parameter | `T` or a short TitleCase noun | `ChildType` |
| Comptime constant / tag | UPPER_SNAKE | `SCROLL_SECTION_LIMIT` |

Acronyms are words: `XmlParser`, `parseUrl`, `HttpClient`, `api_url` - never
`XMLParser`, `parseURL`, `HTTPclient`. Keep established external spellings
(`ENOENT`, `EOFB`).

## Build names from meaning

- Do not abbreviate: `allocator`, `request`, `context`. `gpa` and `arena` are
  good because they say *which* allocator. Loop indices `i`, `j` are the only
  routine exception.
- Put the most significant word first, then units and qualifiers:
  `latency_ms_max` (not `max_latency_ms`), `message_size_max`,
  `retry_budget_ms`.
- Give sibling names the same length when practical: `source` / `target`,
  `source_offset` / `target_offset`.
- Booleans read as predicates: `is_running`, `has_children`, `can_retry` -
  not `running_flag`.
- Functions are verb phrases: `setPinned`, `cancel`, `listSessions`. A plain
  getter may be a noun: `status`, `head`.
- A callback takes its caller's name as a prefix: `read_sector` ->
  `read_sector_callback`, and callbacks go last in the parameter list.
- Test names state the behaviour: `test "prepareTurn rejects an empty model"`.

## Remove noise

- Drop words that are true of everything: `Value`, `Data`, `Context`,
  `Manager`, `utils`, `misc`, `helper`, initials.
- Do not repeat the namespace: `json.Value`, not `json.JsonValue`;
  `storage.Storage`, not `storage.StorageStore`.
- Prefer the domain word to a generic one: `entries`, not `items_list`;
  `channels`, not `channel_data`.

## Files and directories

- Directories and ordinary files are `snake_case` (`host_runtime.zig`,
  `model_config.zig`).
- A file whose reason to exist is one type may be `TitleCase.zig`
  (`ArrayList.zig`).
- One concept per file: a Zig file is a struct, so its name is part of the API.

## Review checklist

- [ ] Types TitleCase, functions camelCase, values snake_case.
- [ ] No acronym shouting, no pointless abbreviation.
- [ ] Units and qualifiers at the end, consistent across sibling names.
- [ ] No `Value` / `Data` / `Manager` / `utils` in a public name.
- [ ] File name matches what the file exports.
