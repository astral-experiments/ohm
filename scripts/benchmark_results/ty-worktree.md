# ty session and worktree startup

We measured stock Rust 1.100.0 and published Ohm 1.100.0-14 on Linux. The session replays a fix to ty’s override diagnostics. Worktree startup covers creation and the first test run after the parent has built that test. [Replayed change](https://github.com/astral-sh/ruff/pull/29327)

| Workload                 | Rust 1.100.0 | Ohm 1.100.0-14 | Time saved |
| ------------------------ | ------------ | -------------- | ---------- |
| ty session               | 291.49 s     | 140.29 s       | 51.87%     |
| Worktree startup (ext4)  | 93.08 s      | 47.75 s        | 48.70%     |
| Worktree startup (Btrfs) | 99.31 s      | 54.03 s        | 45.59%     |

The session result is the mean of four replays; startup results are medians of three runs per configuration. Ohm uses a shared build directory and both trust opt-ins. Btrfs runs on a loopback filesystem backed by ext4.

## Session

The replay adds a failing Markdown test, expands it, applies the Rust fix, runs focused and package tests, rebuilds ty, checks its diagnostics, and runs Clippy. It keeps the original `opt-level = 1` and the different features used by the CLI, tests, and Clippy. The initial CLI build is excluded from the session total.

| Command                                  | Rust    | Ohm     | Time saved | Compiler launches (Rust / Ohm) |
| ---------------------------------------- | ------- | ------- | ---------- | ------------------------------ |
| Build unchanged baseline CLI             | 0.51 s  | 0.56 s  | -8.41%     | 0 / 0                          |
| Verify original diagnostics and save CLI | 0.33 s  | 0.30 s  | 9.52%      | 0 / 0                          |
| First failing focused mdtest             | 82.35 s | 51.17 s | 37.86%     | 116 / 117                      |
| Repeat after Markdown-only edit          | 1.38 s  | 1.17 s  | 15.23%     | 0 / 0                          |
| Focused mdtest after Rust fix            | 25.50 s | 9.96 s  | 60.95%     | 3 / 3                          |
| Full semantic package tests              | 78.79 s | 40.49 s | 48.61%     | 2 / 2                          |
| Rebuild CLI with its original features   | 27.49 s | 11.51 s | 58.12%     | 6 / 6                          |
| Compare 24 diagnostic results            | 2.45 s  | 2.02 s  | 17.39%     | 0 / 0                          |
| Clippy with all targets and features     | 69.13 s | 21.16 s | 69.40%     | 209 / 41                       |

Command timings are medians. Each compiler count records a driver launch; the amount of work per launch can differ. We compute each complete session total before taking its mean.

Session ranges are 286.25–296.88 s for Rust and 132.79–146.48 s for Ohm. Initial CLI build medians are 117.15 s and 87.58 s.

## Worktree startup

We build the focused `liskov.md` test in a parent checkout, then time worktree creation and the first run of that test in the child. Stock Rust uses `git worktree add`; Ohm uses `cargo worktree add`. Each child has its own target directory. Parent preparation is excluded from the total. We compute each complete startup time before taking its median.

### ext4

| Configuration                      | Creation | First validation | Total   | Total range    | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | ------- | -------------- | ----------------- | -------------------------- |
| Rust                               | 1.68 s   | 91.36 s          | 93.08 s | 89.51–102.62 s | 304               | 93.21 s                    |
| Ohm + shared build                 | 1.80 s   | 50.26 s          | 52.06 s | 51.05–53.01 s  | 80                | 61.79 s                    |
| Ohm + shared build + trust opt-ins | 1.93 s   | 45.70 s          | 47.75 s | 46.86–49.79 s  | 36                | 61.68 s                    |

### Btrfs loopback

| Configuration                      | Creation | First validation | Total   | Total range    | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | ------- | -------------- | ----------------- | -------------------------- |
| Rust                               | 1.70 s   | 97.60 s          | 99.31 s | 98.19–112.79 s | 304               | 100.24 s                   |
| Ohm + shared build                 | 2.14 s   | 55.84 s          | 57.97 s | 56.56–59.68 s  | 80                | 63.05 s                    |
| Ohm + shared build + trust opt-ins | 4.39 s   | 48.97 s          | 54.03 s | 47.71–54.06 s  | 15                | 67.80 s                    |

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
