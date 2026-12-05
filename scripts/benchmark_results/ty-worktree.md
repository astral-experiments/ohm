# ty session and worktree startup

We measured stock Rust 1.100.0 and published Ohm 1.100.0-15 on Linux. The session replays a fix to ty’s override diagnostics. Worktree startup covers creation and the first test run after the parent has built that test. [Replayed change](https://github.com/astral-sh/ruff/pull/29327)

| Workload                 | Rust 1.100.0 | Ohm 1.100.0-15 | Time saved |
| ------------------------ | ------------ | -------------- | ---------- |
| ty session               | 285.87 s     | 143.66 s       | 49.75%     |
| Worktree startup (ext4)  | 96.90 s      | 46.99 s        | 51.51%     |
| Worktree startup (Btrfs) | 106.20 s     | 50.69 s        | 52.27%     |

The session result is the mean of four replays; startup results are medians of three runs per configuration. Ohm uses a shared build directory and both trust opt-ins. Btrfs runs on a loopback filesystem backed by ext4.

## Session

The replay adds a failing Markdown test, expands it, applies the Rust fix, runs focused and package tests, rebuilds ty, checks its diagnostics, and runs Clippy. It keeps the original `opt-level = 1` and the different features used by the CLI, tests, and Clippy. The initial CLI build is excluded from the session total.

| Command                                  | Rust    | Ohm     | Time saved | Compiler launches (Rust / Ohm) |
| ---------------------------------------- | ------- | ------- | ---------- | ------------------------------ |
| Build unchanged baseline CLI             | 0.46 s  | 0.53 s  | -14.32%    | 0 / 0                          |
| Verify original diagnostics and save CLI | 0.39 s  | 0.28 s  | 27.38%     | 0 / 0                          |
| First failing focused mdtest             | 80.23 s | 51.80 s | 35.43%     | 116 / 117                      |
| Repeat after Markdown-only edit          | 1.42 s  | 1.43 s  | -0.65%     | 0 / 0                          |
| Focused mdtest after Rust fix            | 24.49 s | 11.44 s | 53.28%     | 3 / 3                          |
| Full semantic package tests              | 78.48 s | 40.93 s | 47.85%     | 2 / 2                          |
| Rebuild CLI with its original features   | 26.72 s | 12.99 s | 51.37%     | 6 / 6                          |
| Compare 24 diagnostic results            | 2.36 s  | 2.25 s  | 4.57%      | 0 / 0                          |
| Clippy with all targets and features     | 69.20 s | 20.23 s | 70.77%     | 209 / 41                       |

Command timings are medians. Each compiler count records a driver launch; the amount of work per launch can differ. We compute each complete session total before taking its mean.

Session ranges are 268.99–308.49 s for Rust and 138.50–148.92 s for Ohm. Initial CLI build medians are 113.04 s and 82.71 s.

## Worktree startup

We build the focused `liskov.md` test in a parent checkout, then time worktree creation and the first run of that test in the child. Stock Rust uses `git worktree add`; Ohm uses `cargo worktree add`. Each child has its own target directory. Parent preparation is excluded from the total. We compute each complete startup time before taking its median.

### ext4

| Configuration                      | Creation | First validation | Total   | Total range    | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | ------- | -------------- | ----------------- | -------------------------- |
| Rust                               | 1.64 s   | 95.30 s          | 96.90 s | 92.94–101.18 s | 304               | 96.88 s                    |
| Ohm + shared build                 | 1.69 s   | 47.98 s          | 49.66 s | 48.53–50.39 s  | 80                | 59.98 s                    |
| Ohm + shared build + trust opt-ins | 1.86 s   | 45.16 s          | 46.99 s | 45.68–47.97 s  | 36                | 60.41 s                    |

### Btrfs loopback

| Configuration                      | Creation | First validation | Total    | Total range    | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | -------------- | ----------------- | -------------------------- |
| Rust                               | 1.96 s   | 104.24 s         | 106.20 s | 96.58–111.89 s | 304               | 104.03 s                   |
| Ohm + shared build                 | 2.04 s   | 49.53 s          | 51.37 s  | 51.26–57.56 s  | 80                | 61.32 s                    |
| Ohm + shared build + trust opt-ins | 4.80 s   | 46.12 s          | 50.69 s  | 50.00–55.75 s  | 15                | 61.48 s                    |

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
