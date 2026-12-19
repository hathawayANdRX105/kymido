# Harness benchmarks

This directory mirrors the upstream `mi-harness/benchmark` boundary. The native
benchmark executable measures the production `Tool.invoke` path; Python
scripts provide optional grep comparisons and ACP/SkillOpt description
evaluation.

Run commands from the repository root:

```sh
zig build -Doptimize=ReleaseFast benchmark -- schema
zig build -Doptimize=ReleaseFast benchmark -- search "$PWD" '{"pattern":"pub const registry","path":"src/g2-harness-tools/src","glob":"*.zig"}'
zig build -Doptimize=ReleaseFast benchmark -- bench "$PWD" '{"pattern":"fn\\s+invoke","path":"src/g2-harness-tools/src","glob":"*.zig"}' 9
zig build -Doptimize=ReleaseFast benchmark -- read-write
```

`search` prints the production grep result. `bench` reports first-call,
minimum, median and maximum invocation times and checks that output remains
deterministic. `read-write` measures first reads, repeated two-line reads and
atomic one-line replacements for 64 KiB, 5 MiB and 32 MiB files. It reports
JSON, uses a temporary directory under `.zig-cache/tmp`, and labels its
measurements as warm OS cache results.

## Compare grep with ripgrep

Build the native benchmark first, then run the fixture comparison:

```sh
python src/g2-harness/benchmark/run_native.py \
  --out .tmp/grep-benchmark/native-run \
  --files 2000 \
  --iterations 9
```

The script generates a separate source corpus and checks ten shared search
cases against `rg`. It records result equality and separately reports
`Tool.invoke` timing and process timing. The `rg` executable is required only
for this benchmark and is not a Harness runtime dependency. An optional
`--flashgrep-example` argument compares locations from an independently built
FlashGrep example; its indexed query timings have a different measurement
boundary from the production scan.

## Evaluate the grep description with ACP and SkillOpt

The natural-language tasks live in `tasks-natural/`. Run this only when a model
endpoint and a local SkillOpt checkout are available. The run sends prompts and
the copied source corpus to the configured model endpoint, makes real model
requests, and writes session data into its selected output directory.

Build both binaries, create a virtual environment, and install the local
SkillOpt package:

```sh
zig build -Doptimize=ReleaseFast --prefix src/g2-harness/zig-out benchmark
zig build -Doptimize=ReleaseFast benchmark
uv venv --system-site-packages .tmp/grep-skillopt-venv
uv pip install --python .tmp/grep-skillopt-venv/bin/python -e /path/to/SkillOpt
```

Set the API key named by `--api-key-env`, then start the evaluation with a new
output directory for each run:

```sh
.tmp/grep-skillopt-venv/bin/python src/g2-harness/benchmark/run_skillopt.py \
  --harness src/g2-harness/zig-out/bin/mi-harness-benchmark \
  --native zig-out/bin/mi-harness-benchmark \
  --out .tmp/grep-benchmark/skillopt-run
```

Add `--evaluate-only` to skip description training and run the baseline task
set. `run_skillopt.py` checks source hashes before and after the evaluation so
the copied corpus cannot silently change during a run.

The ACP score gives a hard pass only when the turn completes, every expected
fact appears in the answer, a grep call succeeds, and every tool call uses
`grep` or `read`. The soft score reports expected-fact recall for completed
turns.
