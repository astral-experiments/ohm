# ty session and worktree startup

We measured stock Rust 1.100.0 and published Ohm 1.100.0-18 on Linux. The session replays a fix to ty’s override diagnostics. Worktree startup covers creation and the first test run after the parent has built that test. [Replayed change](https://github.com/astral-sh/ruff/pull/29327)

| Workload                 | Rust 1.100.0 | Ohm 1.100.0-18 | Time saved |
| ------------------------ | ------------ | -------------- | ---------- |
| ty session               | 375.12 s     | 196.79 s       | 47.54%     |
| Worktree startup (ext4)  | 139.58 s     | 69.89 s        | 49.93%     |
| Worktree startup (Btrfs) | 141.27 s     | 71.77 s        | 49.20%     |

The session result is the mean of four replays; startup results are medians of three runs per configuration. Ohm uses a shared build directory and both trust opt-ins. Btrfs runs on a loopback filesystem backed by ext4.

## Session

The replay adds a failing Markdown test, expands it, applies the Rust fix, runs focused and package tests, rebuilds ty, checks its diagnostics, and runs Clippy. It keeps the original `opt-level = 1` and the different features used by the CLI, tests, and Clippy. The initial CLI build is excluded from the session total.

| Command                                  | Rust     | Ohm     | Time saved | Compiler launches (Rust / Ohm) |
| ---------------------------------------- | -------- | ------- | ---------- | ------------------------------ |
| Build unchanged baseline CLI             | 0.73 s   | 1.91 s  | -163.06%   | 0 / 2                          |
| Verify original diagnostics and save CLI | 0.71 s   | 0.53 s  | 25.11%     | 0 / 0                          |
| First failing focused mdtest             | 106.41 s | 73.61 s | 30.83%     | 116 / 117                      |
| Repeat after Markdown-only edit          | 1.87 s   | 1.64 s  | 12.19%     | 0 / 0                          |
| Focused mdtest after Rust fix            | 32.77 s  | 14.85 s | 54.70%     | 3 / 3                          |
| Full semantic package tests              | 104.98 s | 59.13 s | 43.67%     | 2 / 2                          |
| Rebuild CLI with its original features   | 33.96 s  | 14.07 s | 58.57%     | 6 / 6                          |
| Compare 24 diagnostic results            | 3.04 s   | 2.90 s  | 4.52%      | 0 / 0                          |
| Clippy with all targets and features     | 87.63 s  | 26.93 s | 69.27%     | 209 / 41                       |

Command timings are medians. Each compiler count records a driver launch; the amount of work per launch can differ. We compute each complete session total before taking its mean.

Session ranges are 354.59–390.78 s for Rust and 191.91–199.00 s for Ohm. Initial CLI build medians are 150.67 s and 116.57 s.

## Worktree startup

We build the focused `liskov.md` test in a parent checkout, then time worktree creation and the first run of that test in the child. Stock Rust uses `git worktree add`; Ohm uses `cargo worktree add`. Each child has its own target directory. Parent preparation is excluded from the total. We compute each complete startup time before taking its median.

### ext4

| Configuration                      | Creation | First validation | Total    | Total range     | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | --------------- | ----------------- | -------------------------- |
| Rust                               | 1.85 s   | 137.76 s         | 139.58 s | 127.58–140.51 s | 304               | 130.91 s                   |
| Ohm + shared build                 | 1.88 s   | 67.27 s          | 69.36 s  | 66.68–73.78 s   | 80                | 80.83 s                    |
| Ohm + shared build + trust opt-ins | 2.12 s   | 67.77 s          | 69.89 s  | 69.83–70.01 s   | 36                | 91.17 s                    |

### Btrfs loopback

| Configuration                      | Creation | First validation | Total    | Total range     | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | --------------- | ----------------- | -------------------------- |
| Rust                               | 2.07 s   | 139.20 s         | 141.27 s | 140.60–146.88 s | 304               | 141.34 s                   |
| Ohm + shared build                 | 2.13 s   | 75.32 s          | 77.40 s  | 75.81–77.59 s   | 80                | 95.33 s                    |
| Ohm + shared build + trust opt-ins | 6.40 s   | 64.74 s          | 71.77 s  | 68.17–72.48 s   | 15                | 91.37 s                    |

The trusted Btrfs runs seed 5515 files, including 5477 reflinked files. Each filesystem has its own stock comparison.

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
