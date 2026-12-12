# ty session and worktree startup

We measured stock Rust 1.100.0 and published Ohm 1.100.0-16 on Linux. The session replays a fix to ty’s override diagnostics. Worktree startup covers creation and the first test run after the parent has built that test. [Replayed change](https://github.com/astral-sh/ruff/pull/29327)

| Workload                 | Rust 1.100.0 | Ohm 1.100.0-16 | Time saved |
| ------------------------ | ------------ | -------------- | ---------- |
| ty session               | 372.59 s     | 181.35 s       | 51.33%     |
| Worktree startup (ext4)  | 125.34 s     | 62.50 s        | 50.14%     |
| Worktree startup (Btrfs) | 134.83 s     | 63.40 s        | 52.98%     |

The session result is the mean of four replays; startup results are medians of three runs per configuration. Ohm uses a shared build directory and both trust opt-ins. Btrfs runs on a loopback filesystem backed by ext4.

## Session

The replay adds a failing Markdown test, expands it, applies the Rust fix, runs focused and package tests, rebuilds ty, checks its diagnostics, and runs Clippy. It keeps the original `opt-level = 1` and the different features used by the CLI, tests, and Clippy. The initial CLI build is excluded from the session total.

| Command                                  | Rust     | Ohm     | Time saved | Compiler launches (Rust / Ohm) |
| ---------------------------------------- | -------- | ------- | ---------- | ------------------------------ |
| Build unchanged baseline CLI             | 0.52 s   | 1.67 s  | -218.12%   | 0 / 2                          |
| Verify original diagnostics and save CLI | 0.43 s   | 0.39 s  | 9.75%      | 0 / 0                          |
| First failing focused mdtest             | 109.57 s | 66.28 s | 39.51%     | 116 / 117                      |
| Repeat after Markdown-only edit          | 1.84 s   | 1.72 s  | 6.50%      | 0 / 0                          |
| Focused mdtest after Rust fix            | 32.92 s  | 14.14 s | 57.04%     | 3 / 3                          |
| Full semantic package tests              | 102.88 s | 52.70 s | 48.78%     | 2 / 2                          |
| Rebuild CLI with its original features   | 32.80 s  | 14.38 s | 56.15%     | 6 / 6                          |
| Compare 24 diagnostic results            | 2.93 s   | 3.15 s  | -7.49%     | 0 / 0                          |
| Clippy with all targets and features     | 85.04 s  | 24.73 s | 70.92%     | 209 / 41                       |

Command timings are medians. Each compiler count records a driver launch; the amount of work per launch can differ. We compute each complete session total before taking its mean.

Session ranges are 367.39–386.58 s for Rust and 177.54–185.05 s for Ohm. Initial CLI build medians are 146.14 s and 106.06 s.

## Worktree startup

We build the focused `liskov.md` test in a parent checkout, then time worktree creation and the first run of that test in the child. Stock Rust uses `git worktree add`; Ohm uses `cargo worktree add`. Each child has its own target directory. Parent preparation is excluded from the total. We compute each complete startup time before taking its median.

### ext4

| Configuration                      | Creation | First validation | Total    | Total range     | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | --------------- | ----------------- | -------------------------- |
| Rust                               | 1.75 s   | 123.59 s         | 125.34 s | 120.10–126.03 s | 304               | 124.08 s                   |
| Ohm + shared build                 | 1.74 s   | 61.53 s          | 63.27 s  | 60.88–65.36 s   | 80                | 77.93 s                    |
| Ohm + shared build + trust opt-ins | 2.02 s   | 59.95 s          | 62.50 s  | 59.01–63.76 s   | 36                | 78.94 s                    |

### Btrfs loopback

| Configuration                      | Creation | First validation | Total    | Total range     | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | --------------- | ----------------- | -------------------------- |
| Rust                               | 2.02 s   | 132.64 s         | 134.83 s | 132.16–150.55 s | 304               | 123.16 s                   |
| Ohm + shared build                 | 2.15 s   | 67.96 s          | 69.99 s  | 66.57–70.60 s   | 80                | 84.64 s                    |
| Ohm + shared build + trust opt-ins | 5.33 s   | 58.06 s          | 63.40 s  | 63.13–63.54 s   | 15                | 82.48 s                    |

The trusted Btrfs runs seed 5114 files, including 5076 reflinked files. Each filesystem has its own stock comparison.

After timing, we change only each child’s Markdown regression and run its original test executable directly. All 18 children fail with the changed test data and pass after restoration. The parent sources and executable hashes remain unchanged.

## Configuration

- 32-CPU AMD EPYC-Genoa Processor Linux devbox, eight Cargo jobs, Nextest 0.9.140.
- `opt-level = 1`, line-table debug information, LTO off, and the source's dependency profile overrides.
- Cargo runs offline with verbose logging on both toolchains.
- The session and trusted startup runs set `CARGO_UNSTABLE_OHM_PROC_MACRO_TRUST=all` and `CARGO_UNSTABLE_OHM_NATIVE_TOOL_TRUST=all`.
- Each repetition starts with fresh artifacts. Session runs alternate the order of stock and Ohm; worktree configurations rotate.

Runs wait for an idle host and restart if CPU monitoring detects interference. The [JSON report](ty-worktree.json) records the thresholds, samples, source checks, and rejected attempts. These measurements compare complete toolchains; they do not isolate individual optimizations or changes between Ohm releases.

## Reproduce

See the [session](../session_replays/README.md#ty-diagnostic-suppression-session) and [worktree startup](../session_replays/README.md#worktree-startup) commands. The fixture starts at [4d6a7db78713](https://github.com/astral-sh/ruff/commit/4d6a7db787130c5a4a95bd835369babd78e4a1f6) and reproduces [e221f3e9b5b2](https://github.com/astral-sh/ruff/commit/e221f3e9b5b22b81b0ce4e7c730ac1f5c990adf0). The measured harness is Ohm commit `04c83d53483607aec4f93fd2bb55b412f101d677`.
