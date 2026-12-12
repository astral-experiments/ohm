# Ohm

[![CI](https://github.com/astral-sh/ohm/actions/workflows/ci.yml/badge.svg)](https://github.com/astral-sh/ohm/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-MIT%20OR%20Apache--2.0-blue.svg)](#license)

An experimental fork of the Rust toolchain, designed for fast, highly parallel local development.

Comparing Ohm 1.100.0-16 to upstream Rust, end-to-end development is around 2.36× faster:

<!-- benchmark:sessions -->

| Scope                                      | Rust 1.100.0 | Ohm      | Time saved |
| ------------------------------------------ | ------------ | -------- | ---------- |
| Ruff session                               | 559.54 s     | 220.48 s | 60.60%     |
| uv session                                 | 189.39 s     | 87.28 s  | 53.92%     |
| Codex session                              | 681.48 s     | 273.94 s | 59.80%     |
| ty session                                 | 372.59 s     | 181.35 s | 51.33%     |
| All sessions                               | 1,803.01 s   | 763.05 s | 57.68%     |
| `cargo check`                              | 189.13 s     | 49.16 s  | 74.01%     |
| `cargo test`, `cargo nextest`, `just test` | 1,059.46 s   | 523.79 s | 50.56%     |
| `cargo clippy`                             | 493.65 s     | 160.94 s | 67.40%     |
| `cargo fmt`                                | 20.07 s      | 5.79 s   | 71.15%     |
| Other commands                             | 37.22 s      | 19.62 s  | 47.28%     |
| All commands                               | 1,799.53 s   | 759.30 s | 57.81%     |

<!-- /benchmark:sessions -->

And disk usage (on APFS) decreases by around 55%:

<!-- benchmark:disk -->

| Scope                 | Rust 1.99.0 | Ohm 1.99.0-11 | Space saved |
| --------------------- | ----------- | ------------- | ----------- |
| Ruff/ty session       | 5.82 GiB    | 3.49 GiB      | 40.06%      |
| Ruff/ty, 2 worktrees  | 10.07 GiB   | 5.91 GiB      | 41.25%      |
| Ruff/ty, 10 worktrees | 52.98 GiB   | 26.46 GiB     | 50.05%      |
| uv session            | 12.09 GiB   | 7.76 GiB      | 35.83%      |
| uv, 2 worktrees       | 16.25 GiB   | 8.55 GiB      | 47.37%      |
| uv, 10 worktrees      | 79.41 GiB   | 32.31 GiB     | 59.31%      |

<!-- /benchmark:disk -->

Compared to upstream, Ohm:

- Enables (by default) existing experimental features (e.g., parallel compiler frontends).
- Implements experimental, performance-oriented features proposed upstream (e.g.,
  [Relink, don't rebuild](https://github.com/rust-lang/compiler-team/issues/790)).
- Fixes various performance bugs and regressions (e.g., around `target/` size increases).
- Implements additional optimizations identified by Codex (e.g., reusing build artifacts between
  `cargo build` and `cargo check`, avoiding rustfmt on unchanged files).

**Warning:** Ohm includes backported and experimental Rust, Cargo, and Clippy optimizations that may
be unsound. This README is human-edited, but all code changes, PR summaries, and additional
documentation were authored entirely by GPT in Codex.

## Installation

Ohm supports Apple Silicon macOS and x86_64 Linux. Install [rustup](https://rustup.rs/), then
install the latest Ohm release with our standalone installer:

```console
curl --proto '=https' --tlsv1.2 -LsSf \
  https://labs.astral.sh/ohm/install.sh | sh
```

Ohm's installer verifies its embedded archive checksum, installs the complete Rust toolchain, and
registers an exact version and a moving `ohm` alias with rustup, enabling `cargo +ohm` invocations
(e.g., `cargo +ohm check`).

To install an exact version:

```console
curl --proto '=https' --tlsv1.2 -LsSf \
  https://labs.astral.sh/ohm/releases/ohm-1.100.0-16/install.sh | sh
```

Each Ohm release targets a specific upstream Rust release. When a Rust version becomes available,
we replay the optimizations that remain relevant and drop those that have already landed upstream.
Multiple Ohm revisions may target the same Rust release; for example, `ohm-1.97.1-20` and
`ohm-1.97.1-21`.

## Usage

Use rustup's `+toolchain` syntax to select Ohm:

```console
cargo +ohm test
cargo +ohm check
cargo +ohm clippy
cargo +ohm fmt
```

Exact toolchain names have the form `ohm-<rust-version>-<ohm-revision>`.
For example, `cargo +ohm-1.100.0-16 test` selects that installed revision.

Ohm enables dependency-aware rebuild reduction, cached relinking, parallel compiler frontends,
and reuse of previously built registry and workspace dependencies by default.
Opt out with `-Zohm-defaults=no`:

```console
cargo +ohm -Zohm-defaults=no test
```

Run Ohm's garbage collector from any directory to clean up unused build artifacts in idle worktrees
and shared caches.

```console
cargo +ohm gc
```

### `AGENTS.md`

To teach Codex about Ohm, consider adding the following to your `~/.codex/AGENTS.md`:

```markdown
## Ohm Rust toolchain

- Use `cargo +ohm <command>` for all local Cargo commands, including `check`, `test`, `clippy`,
  `fmt`, `metadata`, and external subcommands. Use `rustc +ohm` for direct compiler calls and
  `RUSTUP_TOOLCHAIN=ohm just <recipe>` for task runners.
- Ohm automatically enables `-Zrelink-only`, `-Zpublic-api-hash`, and `-Zthreads=8` when compiling.
  Cargo supplies these flags for you. Direct `rustc +ohm` uses its own defaults.
- Keep a stable, distinct `CARGO_TARGET_DIR` for each worktree. Set `CARGO_BUILD_BUILD_DIR` to a
  separate shared path for all trusted local projects and worktrees using the same Ohm toolchain.
  Keep the shared build directory separate from every worktree target directory, and do not delete
  it when cleaning up an individual project or worktree.
- Create worktrees for local Rust development from an existing Cargo workspace with
  `cargo +ohm worktree add -b <branch> <path> <base>` to seed reusable build state automatically. If
  using custom target directories, pass the new worktree's target directory via `--target-dir`.
- Set `CARGO_UNSTABLE_OHM_PROC_MACRO_TRUST=all` to maximize authenticated registry procedural-macro
  reuse across worktrees. On `cargo +ohm worktree add`, this also opts into importing snapshots
  containing local procedural macros. This opt-in is potentially unsound; avoid it for CI, releases,
  etc.
- Set `CARGO_UNSTABLE_OHM_NATIVE_TOOL_TRUST=all` to maximize reuse of authenticated registry build
  scripts and native-tool helpers across worktrees. This opt-in is potentially unsound; avoid it for
  CI, releases, etc.
- Use `cargo +ohm -Zohm-defaults=no <command>` to disable Ohm's automatic experimental defaults. Use
  plain `cargo <command>` and the repository's normal toolchain for CI and production builds.
```

## Philosophy

Rust's compile times and disk usage are emerging as bottlenecks in day-to-day development,
especially as agents enable us to parallelize across (dozens of) worktrees.

Ohm enables experimental optimizations to improve Rust's iteration speed and throughput. This is a
deliberate tradeoff: we accept the risks of experimental implementations in local development, where
the blast radius of bugs is comparatively limited and the benefits of faster iteration are
substantial (while continuing to use the official toolchain for production builds).

Ohm is authored entirely by the GPT model series in Codex. Agents lower the cost of implementing,
testing, and refining ideas. When an optimization proves useful, we can propose it upstream. To
keep that path open, Ohm avoids _fundamental_ changes to the Rust toolchain, such as introducing a
stateful development server.

For details on the optimizations Ohm enables and their measured impact, see
[Optimizations](docs/optimizations.md).

Ohm's patches are maintained in the following repositories:

- [`ohm-rust`](https://github.com/astral-sh/ohm-rust): Rust compiler and standard library.
- [`ohm-cargo`](https://github.com/astral-sh/ohm-cargo): Cargo.
- [`ohm-rust-clippy`](https://github.com/astral-sh/ohm-rust-clippy): Clippy.
- [`ohm-rustfmt`](https://github.com/astral-sh/ohm-rustfmt): rustfmt.

## Benchmarks

See the [benchmark guide](BENCHMARKS.md) for details.

<!-- benchmark:developer-workflows -->

| Project | Workflow                          | Rust 1.100.0 | Ohm 1.100.0-16 | Time saved |
| ------- | --------------------------------- | ------------ | -------------- | ---------- |
| Ruff/ty | Edit → focused test               | 19.97 s      | 14.14 s        | 29.19%     |
| Ruff/ty | Edit dependency → downstream test | 19.28 s      | 13.64 s        | 29.25%     |
| Ruff/ty | Edit → check → test → check       | 28.05 s      | 20.73 s        | 26.08%     |
| Ruff/ty | Check → build → check             | 109.14 s     | 57.84 s        | 47.01%     |
| Ruff/ty | Edit → fmt → clippy → test        | 33.90 s      | 20.81 s        | 38.61%     |
| uv      | Edit → focused test               | 29.88 s      | 12.22 s        | 59.11%     |
| uv      | Edit dependency → downstream test | 29.15 s      | 5.22 s         | 82.08%     |
| uv      | Edit → check → test → check       | 29.04 s      | 14.15 s        | 51.25%     |
| uv      | Check → build → check             | 164.00 s     | 72.02 s        | 56.08%     |
| uv      | Edit → fmt → clippy → test        | 35.93 s      | 21.31 s        | 40.70%     |
| Codex   | Edit → focused test               | 33.32 s      | 19.82 s        | 40.50%     |
| Codex   | Edit dependency → downstream test | 95.70 s      | 6.90 s         | 92.79%     |
| Codex   | Edit → check → test → check       | 60.47 s      | 38.90 s        | 35.68%     |
| Codex   | Check → build → check             | 197.08 s     | 108.99 s       | 44.70%     |
| Codex   | Edit → fmt → clippy → test        | 60.95 s      | 33.26 s        | 45.43%     |

<!-- /benchmark:developer-workflows -->

**Direct edits** modify the crate being checked, linted, or tested:

<!-- benchmark:direct -->

| Project | Workflow               | Edited crate | Rust 1.100.0 | Ohm 1.100.0-16 | Speedup |
| ------- | ---------------------- | ------------ | ------------ | -------------- | ------- |
| uv      | `cargo check`          | `uv`         | 2.62 s       | 1.74 s         | 1.51×   |
| uv      | `cargo clippy`         | `uv`         | 4.23 s       | 3.01 s         | 1.41×   |
| uv      | `cargo test --test it` | `uv`         | 21.80 s      | 8.36 s         | 2.61×   |
| Codex   | `cargo check`          | `codex-core` | 7.22 s       | 5.87 s         | 1.23×   |
| Codex   | `just clippy`          | `codex-core` | 33.98 s      | 25.59 s        | 1.33×   |
| Codex   | `just test`            | `codex-core` | 48.06 s      | 28.08 s        | 1.71×   |

<!-- /benchmark:direct -->

**Indirect edits** modify a dependency's implementation without changing its public API, so Ohm can
avoid rebuilding unchanged dependents:

<!-- benchmark:dependency -->

| Project | Workflow               | Edited dependency    | Rust 1.100.0 | Ohm 1.100.0-16 | Speedup |
| ------- | ---------------------- | -------------------- | ------------ | -------------- | ------- |
| uv      | `cargo check`          | `uv-normalize`       | 11.53 s      | 0.56 s         | 20.68×  |
| uv      | `cargo clippy`         | `uv-normalize`       | 17.40 s      | 0.84 s         | 20.71×  |
| uv      | `cargo test --test it` | `uv-normalize`       | 28.57 s      | 2.86 s         | 9.97×   |
| Codex   | `cargo check`          | `codex-utils-string` | 37.61 s      | 2.06 s         | 18.29×  |
| Codex   | `just clippy`          | `codex-utils-string` | 69.83 s      | 2.27 s         | 30.78×  |
| Codex   | `just test`            | `codex-utils-string` | 107.27 s     | 7.16 s         | 14.99×  |

<!-- /benchmark:dependency -->

**Other common cases** include build-to-check reuse, formatting, and worktree startup:

<!-- benchmark:features -->

| Project | Workflow                 | Package              | Rust 1.100.0 | Ohm     | Speedup |
| ------- | ------------------------ | -------------------- | ------------ | ------- | ------- |
| uv      | Check after build        | `uv`                 | 74.14 s      | 15.94 s | 4.65×   |
| uv      | Shared-worktree build    | `uv-normalize`       | 9.39 s       | 0.59 s  | 15.94×  |
| Codex   | Check after build        | `codex-core`         | 207.06 s     | 43.20 s | 4.79×   |
| Codex   | No-op formatting         | Workspace            | 13.15 s      | 0.21 s  | 62.90×  |
| Codex   | Formatting after an edit | `codex-core`         | 14.55 s      | 0.39 s  | 37.53×  |
| Codex   | Shared-worktree build    | `codex-utils-string` | 4.89 s       | 0.85 s  | 5.77×   |
| ty      | Worktree startup (ext4)  | `ty_python_semantic` | 125.34 s     | 62.50 s | 2.01×   |
| ty      | Worktree startup (Btrfs) | `ty_python_semantic` | 134.83 s     | 63.40 s | 2.13×   |
| Ruff    | Doctests                 | Selected crates      | 20.384 s     | 2.272 s | 8.97×   |

<!-- /benchmark:features -->

## License

Ohm is licensed under either of

- Apache License, Version 2.0, ([LICENSE-APACHE](LICENSE-APACHE) or
  <https://www.apache.org/licenses/LICENSE-2.0>)
- MIT license ([LICENSE-MIT](LICENSE-MIT) or <https://opensource.org/licenses/MIT>)

at your option.

Unless you explicitly state otherwise, any contribution intentionally submitted for inclusion in Ohm
by you, as defined in the Apache-2.0 license, shall be dually licensed as above, without any
additional terms or conditions.
