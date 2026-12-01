# Ohm

[![CI](https://github.com/astral-sh/ohm/actions/workflows/ci.yml/badge.svg)](https://github.com/astral-sh/ohm/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-MIT%20OR%20Apache--2.0-blue.svg)](#license)

An experimental fork of the Rust toolchain, designed for fast, highly parallel local development.

Comparing Ohm 1.100.0-14 to upstream Rust, end-to-end development is around 2.41× faster:

<!-- benchmark:sessions -->

| Scope                                      | Rust 1.100.0 | Ohm      | Time saved |
| ------------------------------------------ | ------------ | -------- | ---------- |
| Ruff session                               | 396.02 s     | 154.19 s | 61.06%     |
| uv session                                 | 147.70 s     | 64.79 s  | 56.13%     |
| Codex session                              | 518.53 s     | 202.18 s | 61.01%     |
| ty session                                 | 291.49 s     | 140.29 s | 51.87%     |
| All sessions                               | 1,353.73 s   | 561.45 s | 58.53%     |
| `cargo check`                              | 145.08 s     | 39.46 s  | 72.80%     |
| `cargo test`, `cargo nextest`, `just test` | 796.11 s     | 383.85 s | 51.78%     |
| `cargo clippy`                             | 363.99 s     | 116.53 s | 67.99%     |
| `cargo fmt`                                | 14.83 s      | 4.07 s   | 72.58%     |
| Other commands                             | 30.80 s      | 14.53 s  | 52.82%     |
| All commands                               | 1,350.81 s   | 558.44 s | 58.66%     |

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
  https://labs.astral.sh/ohm/releases/ohm-1.100.0-14/install.sh | sh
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
For example, `cargo +ohm-1.100.0-14 test` selects that installed revision.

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

| Project | Workflow                          | Rust 1.100.0 | Ohm 1.100.0-14 | Time saved |
| ------- | --------------------------------- | ------------ | -------------- | ---------- |
| Ruff/ty | Edit → focused test               | 14.34 s      | 11.17 s        | 22.17%     |
| Ruff/ty | Edit dependency → downstream test | 14.35 s      | 10.83 s        | 24.53%     |
| Ruff/ty | Edit → check → test → check       | 23.34 s      | 18.87 s        | 19.16%     |
| Ruff/ty | Check → build → check             | 86.07 s      | 46.16 s        | 46.37%     |
| Ruff/ty | Edit → fmt → clippy → test        | 28.74 s      | 19.11 s        | 33.49%     |
| uv      | Edit → focused test               | 22.69 s      | 7.69 s         | 66.11%     |
| uv      | Edit dependency → downstream test | 24.00 s      | 2.92 s         | 87.85%     |
| uv      | Edit → check → test → check       | 27.23 s      | 10.69 s        | 60.73%     |
| uv      | Check → build → check             | 131.46 s     | 59.51 s        | 54.73%     |
| uv      | Edit → fmt → clippy → test        | 29.15 s      | 12.50 s        | 57.13%     |
| Codex   | Edit → focused test               | 16.73 s      | 10.13 s        | 39.47%     |
| Codex   | Edit dependency → downstream test | 57.53 s      | 4.06 s         | 92.94%     |
| Codex   | Edit → check → test → check       | 37.83 s      | 24.27 s        | 35.85%     |
| Codex   | Check → build → check             | 174.03 s     | 90.52 s        | 47.99%     |
| Codex   | Edit → fmt → clippy → test        | 38.03 s      | 21.21 s        | 44.22%     |

<!-- /benchmark:developer-workflows -->

**Direct edits** modify the crate being checked, linted, or tested:

<!-- benchmark:direct -->

| Project | Workflow               | Edited crate | Rust 1.100.0 | Ohm 1.100.0-14 | Speedup |
| ------- | ---------------------- | ------------ | ------------ | -------------- | ------- |
| uv      | `cargo check`          | `uv`         | 2.08 s       | 1.49 s         | 1.40×   |
| uv      | `cargo clippy`         | `uv`         | 3.31 s       | 2.31 s         | 1.44×   |
| uv      | `cargo test --test it` | `uv`         | 19.67 s      | 7.32 s         | 2.69×   |
| Codex   | `cargo check`          | `codex-core` | 4.28 s       | 3.44 s         | 1.24×   |
| Codex   | `just clippy`          | `codex-core` | 16.64 s      | 11.62 s        | 1.43×   |
| Codex   | `just test`            | `codex-core` | 25.52 s      | 16.13 s        | 1.58×   |

<!-- /benchmark:direct -->

**Indirect edits** modify a dependency's implementation without changing its public API, so Ohm can
avoid rebuilding unchanged dependents:

<!-- benchmark:dependency -->

| Project | Workflow               | Edited dependency    | Rust 1.100.0 | Ohm 1.100.0-14 | Speedup |
| ------- | ---------------------- | -------------------- | ------------ | -------------- | ------- |
| uv      | `cargo check`          | `uv-normalize`       | 9.06 s       | 0.45 s         | 20.18×  |
| uv      | `cargo clippy`         | `uv-normalize`       | 13.62 s      | 0.70 s         | 19.54×  |
| uv      | `cargo test --test it` | `uv-normalize`       | 20.06 s      | 1.97 s         | 10.18×  |
| Codex   | `cargo check`          | `codex-utils-string` | 19.26 s      | 0.85 s         | 22.59×  |
| Codex   | `just clippy`          | `codex-utils-string` | 33.61 s      | 1.02 s         | 32.88×  |
| Codex   | `just test`            | `codex-utils-string` | 46.81 s      | 3.19 s         | 14.69×  |

<!-- /benchmark:dependency -->

**Other common cases** include build-to-check reuse, formatting, and worktree startup:

<!-- benchmark:features -->

| Project | Workflow                 | Package              | Rust 1.100.0 | Ohm     | Speedup |
| ------- | ------------------------ | -------------------- | ------------ | ------- | ------- |
| uv      | Check after build        | `uv`                 | 58.76 s      | 11.12 s | 5.29×   |
| uv      | Shared-worktree build    | `uv-normalize`       | 7.64 s       | 0.51 s  | 15.05×  |
| Codex   | Check after build        | `codex-core`         | 104.56 s     | 24.41 s | 4.28×   |
| Codex   | No-op formatting         | Workspace            | 9.78 s       | 0.17 s  | 57.73×  |
| Codex   | Formatting after an edit | `codex-core`         | 9.99 s       | 0.32 s  | 31.29×  |
| Codex   | Shared-worktree build    | `codex-utils-string` | 2.92 s       | 0.56 s  | 5.21×   |
| ty      | Worktree startup (ext4)  | `ty_python_semantic` | 93.08 s      | 47.75 s | 1.95×   |
| ty      | Worktree startup (Btrfs) | `ty_python_semantic` | 99.31 s      | 54.03 s | 1.84×   |
| Ruff    | Doctests                 | Selected crates      | 14.321 s     | 1.611 s | 8.89×   |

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
