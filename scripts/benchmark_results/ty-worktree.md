# ty session and worktree startup

We measured stock Rust 1.100.0 and published Ohm 1.100.0-17 on Linux. The session replays a fix to ty’s override diagnostics. Worktree startup covers creation and the first test run after the parent has built that test. [Replayed change](https://github.com/astral-sh/ruff/pull/29327)

| Workload                 | Rust 1.100.0 | Ohm 1.100.0-17 | Time saved |
| ------------------------ | ------------ | -------------- | ---------- |
| ty session               | 347.43 s     | 172.97 s       | 50.21%     |
| Worktree startup (ext4)  | 113.48 s     | 58.15 s        | 48.76%     |
| Worktree startup (Btrfs) | 132.60 s     | 61.08 s        | 53.94%     |

The session result is the mean of four replays; startup results are medians of three runs per configuration. Ohm uses a shared build directory and both trust opt-ins. Btrfs runs on a loopback filesystem backed by ext4.

## Session

The replay adds a failing Markdown test, expands it, applies the Rust fix, runs focused and package tests, rebuilds ty, checks its diagnostics, and runs Clippy. It keeps the original `opt-level = 1` and the different features used by the CLI, tests, and Clippy. The initial CLI build is excluded from the session total.

| Command                                  | Rust    | Ohm     | Time saved | Compiler launches (Rust / Ohm) |
| ---------------------------------------- | ------- | ------- | ---------- | ------------------------------ |
| Build unchanged baseline CLI             | 0.65 s  | 1.46 s  | -122.50%   | 0 / 2                          |
| Verify original diagnostics and save CLI | 0.41 s  | 0.34 s  | 18.88%     | 0 / 0                          |
| First failing focused mdtest             | 99.59 s | 61.05 s | 38.70%     | 116 / 117                      |
| Repeat after Markdown-only edit          | 1.79 s  | 1.40 s  | 21.96%     | 0 / 0                          |
| Focused mdtest after Rust fix            | 29.86 s | 12.64 s | 57.68%     | 3 / 3                          |
| Full semantic package tests              | 96.14 s | 51.54 s | 46.39%     | 2 / 2                          |
| Rebuild CLI with its original features   | 31.53 s | 13.73 s | 56.47%     | 6 / 6                          |
| Compare 24 diagnostic results            | 3.12 s  | 2.98 s  | 4.39%      | 0 / 0                          |
| Clippy with all targets and features     | 82.25 s | 25.89 s | 68.52%     | 209 / 41                       |

Command timings are medians. Each compiler count records a driver launch; the amount of work per launch can differ. We compute each complete session total before taking its mean.

Session ranges are 338.08–363.98 s for Rust and 164.21–180.98 s for Ohm. Initial CLI build medians are 139.85 s and 103.78 s.

## Worktree startup

We build the focused `liskov.md` test in a parent checkout, then time worktree creation and the first run of that test in the child. Stock Rust uses `git worktree add`; Ohm uses `cargo worktree add`. Each child has its own target directory. Parent preparation is excluded from the total. We compute each complete startup time before taking its median.

### ext4

| Configuration                      | Creation | First validation | Total    | Total range     | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | --------------- | ----------------- | -------------------------- |
| Rust                               | 1.41 s   | 112.17 s         | 113.48 s | 112.25–117.46 s | 304               | 117.39 s                   |
| Ohm + shared build                 | 1.55 s   | 59.32 s          | 60.87 s  | 60.57–61.85 s   | 80                | 72.88 s                    |
| Ohm + shared build + trust opt-ins | 1.68 s   | 56.56 s          | 58.15 s  | 57.47–58.66 s   | 36                | 74.95 s                    |

### Btrfs loopback

| Configuration                      | Creation | First validation | Total    | Total range     | Compiler launches | Untimed parent preparation |
| ---------------------------------- | -------- | ---------------- | -------- | --------------- | ----------------- | -------------------------- |
| Rust                               | 1.69 s   | 130.55 s         | 132.60 s | 119.97–132.80 s | 304               | 117.79 s                   |
| Ohm + shared build                 | 1.80 s   | 66.32 s          | 68.12 s  | 64.42–68.64 s   | 80                | 78.73 s                    |
| Ohm + shared build + trust opt-ins | 4.73 s   | 56.34 s          | 61.08 s  | 58.57–67.06 s   | 15                | 78.96 s                    |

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
