# Optimizations

Ohm 1.100.0-17 builds on Rust 1.100.0 and LLVM 23.1.5. It includes the following changes to Rust, Cargo, LLVM, Clippy, and rustfmt.

## Cargo and builds

### 1. Avoid rebuilding dependents after private changes

**Status:** New optimization.

Cargo normally recompiles downstream crates when a dependency changes. Ohm computes a hash of the
interface exposed by eligible libraries and avoids rebuilding dependents when that interface is
unchanged. (The changed library is still compiled, but its dependents can be reused.) If the
interface changes, Cargo starts downstream compilation once the new metadata is ready, without
waiting for the rest of the dependency's build. Ohm also uses a compact metadata graph to reduce the
work needed to compute the interface hash.

For example, assume that `linter` depends on `parser`. If you fix a bug in a private parser helper
without changing the exposed interface, Ohm recompiles `parser` but can reuse `linter`. An
executable using them still needs to be relinked to pick up the change. If `linter` produces a
static library, Cargo rebuilds the archive because it contains the parser's code. This also applies
when `linter` produces both a static library and an `rlib`.

Ohm can leave private implementation details out of the interface hash while retaining the trait
headers and source locations that downstream crates need. This also applies when a crate exports a
macro. For native builds, Ohm tracks re-exported locations and identifies macro expansions across
edits, so renumbering an unrelated expansion does not necessarily force a rebuild. A change to a
location used by a caller still invalidates the cached metadata. If a procedural macro observes a
source span from another crate, Cargo reruns the affected compiler unit on subsequent builds. The
interface hash also covers reachable types and traits, macro aliases, documentation links, and
source locations that callers can observe.
Rustc can hash private method declarations for Clippy without including private helper types.
It still follows opaque return types, including those of async methods.

When a selected library supplies metadata only to binaries, moving a declaration in the library
need not trigger another check of those binaries. For a final, non-test binary check, Cargo can
reuse the result after a build script runs if its output, generated files and other inputs match.
If a dependency needs rebuilding, Cargo can verify local files once, after it finishes.

In a uv benchmark, we made a private change to uv's JSON parser in `uv-pypi-types`, then checked the
dependent `uv-client` crate, which took a median of 4.93 seconds without public API hashing and 2.16
seconds with it.

In a separate experiment, the compact metadata graph reduced the time to check Ruff after an edit by
3.0%.

See:

- [Rust #751](https://github.com/astral-experiments/ohm-rust/pull/751)
- [Rust #708](https://github.com/astral-experiments/ohm-rust/pull/708)
- [Cargo #773](https://github.com/astral-experiments/ohm-cargo/pull/773)
- [Rust #753](https://github.com/astral-experiments/ohm-rust/pull/753)
- [Cargo #717](https://github.com/astral-experiments/ohm-cargo/pull/717)
- [Cargo #720](https://github.com/astral-experiments/ohm-cargo/pull/720)
- [Cargo #722](https://github.com/astral-experiments/ohm-cargo/pull/722)
- [Rust #854](https://github.com/astral-experiments/ohm-rust/pull/854)
- [Cargo #849](https://github.com/astral-experiments/ohm-cargo/pull/849)
- [Cargo #850](https://github.com/astral-experiments/ohm-cargo/pull/850)
- [Cargo #851](https://github.com/astral-experiments/ohm-cargo/pull/851)

### 2. Relink executables without recompiling them

**Status:** Rust proposal, implemented in Ohm.

Ohm implements the [Relink, don't rebuild](https://github.com/rust-lang/compiler-team/issues/790)
approach for eligible executables and test binaries. When a dependency changes but the executable's
compiled code is still valid, Ohm reuses that code and reruns the linker to include the updated
dependency. Before relinking, Cargo verifies the list of link inputs and the contents of each
saved object file. If an input is missing or a checksum fails, Cargo recompiles the target.
Changes involving procedural macros, build scripts, or native libraries may also require
recompilation. Use `-Zrelink-only=no` to disable relinking reuse.

On x86-64 GNU/Linux, `-Zohm-split-limited-debuginfo` can keep library debug records out of repeated
links for eligible development builds with limited debug information. It is off by default. The
debugger needs the matching `.dwo` files at their original paths, and cleaning or rebuilding can
remove them.

Ohm keeps saved link objects separate from the incremental cache. If inline assembly can read a
file, the compiler rebuilds the affected code; it can reuse code containing supported register-only
assembly. A procedural macro can also remain fresh when a dependency contains such assembly.

A build script can declare a native library or search directory with `cargo::rerun-if-changed`.
Custom linkers must also declare files they read through the build script. Cargo uses modification
times to decide when to rerun the script and checks recorded link inputs before reusing an
executable. If it cannot establish the inputs, it runs the linker again. For example, an unchanged
executable can skip the linker, while replacing a declared static archive makes Cargo relink it.
Cargo also tracks watched paths that disappear, reappear, or resolve to another file or directory.

This helps most when an edit to a dependency would otherwise force an expensive executable or test
binary to recompile.

In the `linter` and `parser` example above, the linker combines their compiled code into the
`linter` executable. After the private parser fix, Ohm can link the rebuilt parser with the linter's
existing compiled code. The resulting executable includes the fix even though Ohm did not recompile
the linter's own code.

In a release benchmark, we changed a dependency, then rebuilt and ran a uv integration test. The median
time for the command fell from 24.36 to 2.41 seconds.

See:

- [Cargo #718](https://github.com/astral-experiments/ohm-cargo/pull/718)
- [Cargo #717](https://github.com/astral-experiments/ohm-cargo/pull/717)
- [Cargo #724](https://github.com/astral-experiments/ohm-cargo/pull/724)
- [Cargo #775](https://github.com/astral-experiments/ohm-cargo/pull/775)
- [Rust #754](https://github.com/astral-experiments/ohm-rust/pull/754)
- [Rust #755](https://github.com/astral-experiments/ohm-rust/pull/755)
- [Rust #756](https://github.com/astral-experiments/ohm-rust/pull/756)
- [Cargo #778](https://github.com/astral-experiments/ohm-cargo/pull/778)
- [Cargo #779](https://github.com/astral-experiments/ohm-cargo/pull/779)
- [Cargo #816](https://github.com/astral-experiments/ohm-cargo/pull/816)
- [Cargo #829](https://github.com/astral-experiments/ohm-cargo/pull/829)
- [Cargo #830](https://github.com/astral-experiments/ohm-cargo/pull/830)
- [Cargo #831](https://github.com/astral-experiments/ohm-cargo/pull/831)
- [Cargo #832](https://github.com/astral-experiments/ohm-cargo/pull/832)
- [Cargo #834](https://github.com/astral-experiments/ohm-cargo/pull/834)

### 3. Reuse builds during checks

**Status:** New optimization.

A build already produces some of the information that `cargo check` and Clippy need. Ohm can reuse
results from compatible builds of libraries, binaries, and tests after checking that the compiler,
build inputs, and saved files are compatible. Ohm also replays cached warnings and keeps earlier
check results when you build tests, so switching between testing and checking can reuse work from
both.

For example, suppose you run `cargo +ohm build`, then `cargo +ohm check` in the same workspace. The
build has already checked and compiled a dependency such as `memchr`. If its inputs still match, Ohm
can use the metadata from that build instead of checking `memchr` again. Similarly, after
`cargo +ohm build --bin parser`, a subsequent `cargo +ohm check --bin parser` can reuse the build
results if the inputs still match. If you check, build, and then check again, Ohm can also reuse
the first check's results.

If one compiler invocation would see both a native and a checked copy of the same library, Cargo
checks the dependencies that would introduce the conflicting copy. Other roots and host procedural
macros can still reuse their native artifacts. Cargo also reruns a check when its saved outputs are
incomplete rather than replaying stale diagnostics. If a selected target loses its metadata file,
Cargo repairs that output while retaining dependencies it already verified. After `cargo clean -p`,
it validates surviving dependencies before rebuilding the cleaned package.

For standalone checks, opt into `-Zohm-terminal-checks` to avoid writing library metadata when no
other target needs it. Checking a dependent later can require another compilation. JSON clients that
only read diagnostics can opt into `-Zohm-terminal-checks=diagnostics`, which may report an empty
`filenames` array. Leave this setting off if another tool reads the metadata file.

In the release benchmarks, we built each project and then timed a check. The uv check took 75.16
seconds with stock Rust and 12.36 seconds with Ohm. The Codex check took 139.31 and 31.42 seconds,
respectively.

In a Linux uv experiment, reusing native dependencies reduced the median time for the first check
after `cargo test --no-run` from 36.1 to 22.2 seconds.

See:

- [Cargo #735](https://github.com/astral-experiments/ohm-cargo/pull/735)
- [Cargo #741](https://github.com/astral-experiments/ohm-cargo/pull/741)
- [Cargo #753](https://github.com/astral-experiments/ohm-cargo/pull/753)
- [Cargo #760](https://github.com/astral-experiments/ohm-cargo/pull/760)
- [Cargo #756](https://github.com/astral-experiments/ohm-cargo/pull/756)
- [Cargo #803](https://github.com/astral-experiments/ohm-cargo/pull/803)
- [Cargo #776](https://github.com/astral-experiments/ohm-cargo/pull/776)
- [Cargo #817](https://github.com/astral-experiments/ohm-cargo/pull/817)

### 4. Reuse checks during builds

**Status:** New optimization, enabled by default for eligible debug builds.

A native build repeats type checking and borrow checking that a preceding `cargo check` may have
already done. Ohm saves the results of a check and reuses them in compatible builds. It also keeps
the build's generated objects for later incremental builds.

For example, after checking a parser change, you can build the parser and reuse some of the work
from that check. Release builds, test targets, procedural macros, build scripts, and unsupported
compiler configurations retain ordinary behavior. The extra checkpoints consume disk space. Use
`-Zohm-shared-stages=no` on both commands to opt out.

If a shared checkpoint contains invalid nodes, Ohm discards it and falls back to the ordinary
incremental graph. Rust 1.100 reads the previous incremental session separately from the session
it is writing. Ohm publishes a shared checkpoint after writing its files. If the fallback graph
is missing its query cache, Ohm starts a fresh compilation.

In a prototype, a first build after a check fell from 104.44 to 80.66 seconds. A separate uv
warm-cycle comparison was slightly slower with sharing, at 5.80 versus 5.72 seconds.

See:

- [Cargo #751](https://github.com/astral-experiments/ohm-cargo/pull/751)
- [Rust #740](https://github.com/astral-experiments/ohm-rust/pull/740)

### 5. Share compiled dependencies across worktrees

**Status:** New optimization.

Set `CARGO_BUILD_BUILD_DIR` to the same directory across projects or worktrees to let Ohm share
their compiled registry dependencies. Cargo verifies that the package, compiler, configuration, and
build inputs match before it reuses a dependency, and uses locks to coordinate concurrent builds.

Each worktree keeps its incremental compiler state, documentation, scratch files, and final
outputs in its own target directory. The shared build directory holds eligible registry artifacts
and reusable ThinLTO objects. Additional trust settings allow reuse of procedural macros and
native tools, but that reuse can be unsound. Set `CARGO_UNSTABLE_OHM_PROC_MACRO_TRUST=all` or
`CARGO_UNSTABLE_OHM_NATIVE_TOOL_TRUST=all` only if you trust those tools to track every input.

For example, suppose you build your project on `main`, then build a fix in a second worktree. Both
worktrees use the same version of `memchr` with the same features and build settings. If they share
a build directory, Ohm can reuse the compiled `memchr` from the first worktree in the second.

If you turn off Ohm's defaults, both worktrees can still point to the same external build directory.
As long as each has its own target directory, Cargo keeps their intermediate files separate. Each
worktree's build scripts get their own `OUT_DIR`, and running `cargo clean` in one worktree
preserves the other's files.

In the release benchmarks, building uv's `uv-normalize` in a second worktree took 9.29 seconds with
stock Rust and 0.56 seconds with Ohm. Building Codex's `codex-utils-string` took 4.17 and 0.62
seconds, respectively.

See:

- [Cargo #736](https://github.com/astral-experiments/ohm-cargo/pull/736)
- [Cargo #737](https://github.com/astral-experiments/ohm-cargo/pull/737)
- [Cargo #756](https://github.com/astral-experiments/ohm-cargo/pull/756)
- [Cargo #765](https://github.com/astral-experiments/ohm-cargo/pull/765)
- [Cargo #766](https://github.com/astral-experiments/ohm-cargo/pull/766)

### 6. Seed new worktrees from an existing build

**Status:** New optimization.

`cargo +ohm worktree add` can copy compiled workspace crates and incremental compiler state into a
new worktree. It uses copy-on-write to share storage until one copy changes.

Continuing that example, suppose your project also contains a `parser` library and a `linter`
executable. Creating the second worktree with `cargo +ohm worktree add` can bring over their build
state too. When you make a small parser edit, the new worktree can start from the previous build and
reuse compatible artifacts and incremental state.

In a macOS experiment, creating a worktree and completing its first build took 23.95 seconds without
copied build state and 3.59 seconds with it. When we made a small edit before building, the times
were 25.08 and 8.33 seconds.

See:

- [Cargo #745](https://github.com/astral-experiments/ohm-cargo/pull/745)
- [Rust #756](https://github.com/astral-experiments/ohm-rust/pull/756)

### 7. Start checking dependent crates earlier

**Status:** New optimization.

Ohm uses the idea behind [Headstart](https://github.com/PowderworksCode/headstart) to check
dependent crates sooner. The compiler publishes metadata describing a library's interface before it
finishes checking every function body; Cargo can then use that metadata to start checking dependent
crates while the library's remaining checks run.

For example, suppose `parser` exposes a function `parse(&str) -> SyntaxTree`, which `linter` calls.
Once the compiler has published the parser's interface, it can start checking how the linter uses
`parse` while it continues checking the parser's function bodies. It still checks both crates; their
work overlaps.

Cargo rechecks dependents when a dependency's metadata is still provisional. If a library fails
after a dependent used its metadata, Cargo rebuilds that dependent on the next attempt.

When rechecking first-party crates while reusing pre-compiled third-party dependencies, Ruff's check
time went from 22.89 to 18.17 seconds (20.6% faster) and rust-analyzer's went from 25.28 to 18.72
seconds (26.1% faster).

See:

- [Rust #733](https://github.com/astral-experiments/ohm-rust/pull/733)
- [Cargo #749](https://github.com/astral-experiments/ohm-cargo/pull/749)
- [Cargo #776](https://github.com/astral-experiments/ohm-cargo/pull/776)
- [Cargo #773](https://github.com/astral-experiments/ohm-cargo/pull/773)

### 8. Reuse integration tests that do not use a changed library

**Status:** New optimization.

Ruff has an integration test that runs `ruff config lint.select` and checks its output. Cargo builds
two programs for this test: the `ruff` executable and a test executable that launches it. Only the
`ruff` executable includes Ruff's library code.

When you edit Ruff's library, Ohm updates the `ruff` executable and reuses the test executable. The
test still runs and checks the updated program's output. Before reusing a test executable, Ohm uses
the compiler's record from a successful build to verify that it does not link the changed library,
either directly or through another dependency.

The library can still affect what the test observes at runtime, as Ruff's library does here. That
does not require new code in the test executable; the test runs again against the updated program.
Changes to the test, a used dependency, or native link inputs still prevent reuse, as does a missing
or stale compiler record. Ohm cannot discover arbitrary inputs that a build script reads without
declaring them; those inputs have the same tracking limits as in ordinary Cargo builds.

In a Ruff experiment, the time to rebuild and run tests after an edit to the package's library fell
from 8.26 to 5.14 seconds. After an edit to another unused workspace library, it fell from 7.20 to
4.41 seconds.

See:

- [Cargo #724](https://github.com/astral-experiments/ohm-cargo/pull/724)

### 9. Start compiling integration tests earlier

**Status:** New optimization, enabled by default for eligible native tests.

An integration test that launches a package's executable may not use the package's library itself.
Ohm can compile such a test while the library compiles, including on the first native build. It
accepts the early result only when the compiler confirms that the test does not use the library and
the library builds successfully. Otherwise, Cargo retries after the library finishes successfully.

After a test has built without using the library, Ohm can also compile it early on later edits. The
optimization requires Headstart and at least two build jobs; `-Zohm-early-tests=no` disables it.
Tests still wait until all requested libraries and executables are built. The option below can start
tests sooner.

If the library has already finished, Cargo compiles the integration test against it immediately.

See:

- [Cargo #752](https://github.com/astral-experiments/ohm-cargo/pull/752)

### 10. Skip unused dev-dependency rebuilds in targeted tests

**Status:** New optimization, enabled by default for eligible native library-test rebuilds.

A library's test target can declare a workspace dev dependency without using it. After an edit,
ordinary Cargo may rebuild that dependency and the normal library it depends on before compiling
the tests. Ohm can skip those rebuilds when the previous test executable recorded the dependency
as unused. If the compiler can't confirm that the dependency is still unused, Cargo rebuilds the
test with all its dependencies.

For example, `cargo +ohm test -p parser --lib` can rebuild the parser's unit tests without
rebuilding an unused test helper. Cargo still builds dependencies used elsewhere or with build
scripts, and falls back to the full dependency graph for unsupported native inputs. Initial builds
and unsupported targets follow Cargo's usual behavior.

Skipped dependencies are not compiled, so their errors and warnings won't appear. Use
`-Zohm-defer-dev-deps=no` to build all declared dev dependencies.

In a warm build, rebuilding ty's unit tests took 37.72 seconds with this optimization and 72.22
seconds without it; uv's took 26.22 and 30.97 seconds, respectively.

See:

- [Cargo #759](https://github.com/astral-experiments/ohm-cargo/pull/759)

### 11. Run ready test binaries while compilation continues

**Status:** New experiment, opt-in.

Run `cargo +ohm -Zohm-ready-tests test` to start tests while Cargo is still compiling. Test binaries
run one at a time, with their ordinary arguments and environment. Build scripts, application
executables, and all static and dynamic library outputs must finish before tests start. Unsupported
platforms, custom runners, and incompatible terminal configurations retain ordinary execution.

On Linux and macOS, Cargo detects when a background test stops to read the terminal, even if a
relayed stop signal is missed, so the shell can resume the job with `fg`.

Running tests alongside compilation can shorten the command, but it can also slow it down if they
compete for CPU, memory, or disk bandwidth. Tests may run in a different order and can make changes
before a later compilation failure.

You can also opt in with `CARGO_UNSTABLE_OHM_READY_TESTS=true`, or pass `-Zohm-ready-tests=no` to
disable it.

In a prototype ty comparison, the full command fell from 43.19 to 34.05 seconds while running the
same 868 tests.

See:

- [Cargo #755](https://github.com/astral-experiments/ohm-cargo/pull/755)

### 12. Reduce build artifact disk usage

**Status:** New optimization.

Ohm removes old incremental snapshots once newer ones replace them. It also keeps the names of
retained debug object files stable, so rebuilds replace those files instead of leaving old copies
behind. Ohm stores compiler metadata more compactly and avoids storing duplicate metadata in
eligible registry and Git libraries.

For example, after an edit and rebuild, a new incremental snapshot can replace the previous one. Ohm
removes that superseded snapshot, so repeated edits do not leave a growing collection of old
snapshots for the same build.

When worktrees share a `CARGO_BUILD_BUILD_DIR`, each keeps its own mutable incremental state, so
cleanup in one cannot remove another's snapshots. Shared registry artifacts are keyed by their build
inputs and protected by locks: incompatible builds get separate artifacts, though concurrent builds
of the same artifact may wait.

`cargo clean` removes the selected project's private state. Removing a worktree also removes its
default target directory, but a target directory outside the checkout can remain on disk.

On Linux and macOS, `cargo +ohm gc` can reclaim build outputs in idle target directories as well
as unused shared dependencies, compiler caches, and ThinLTO objects. By default, Cargo waits at
least an hour after a target's last use. Builds, checks, and `cargo +ohm worktree add` all count
as uses. After an upgrade, Cargo can remove obsolete compiler intermediates immediately.

For example, run `cargo +ohm gc --max-age 2d --dry-run` to see how much space you could reclaim
from builds last used at least two days ago. Omit `--dry-run` to remove the eligible files. If an
active build holds a lock, Cargo skips that part of the cleanup and continues elsewhere. Use `-v`
to see which lock it encountered.

On Linux, garbage collection stops at mount boundaries inside target directories and the shared
cache, so it does not delete files reached through a bind mount.

In a macOS benchmark, we ran the same development tasks with Ohm and stock Rust. Ohm used 40% less
disk space for Ruff and 35% less for uv.

See:

- [Cargo #731](https://github.com/astral-experiments/ohm-cargo/pull/731)
- [Cargo #757](https://github.com/astral-experiments/ohm-cargo/pull/757)
- [Cargo #756](https://github.com/astral-experiments/ohm-cargo/pull/756)
- [Cargo #758](https://github.com/astral-experiments/ohm-cargo/pull/758)
- [Cargo #761](https://github.com/astral-experiments/ohm-cargo/pull/761)
- [Cargo #763](https://github.com/astral-experiments/ohm-cargo/pull/763)
- [Cargo #764](https://github.com/astral-experiments/ohm-cargo/pull/764)
- [Cargo #770](https://github.com/astral-experiments/ohm-cargo/pull/770)
- [Cargo #736](https://github.com/astral-experiments/ohm-cargo/pull/736)
- [Rust #718](https://github.com/astral-experiments/ohm-rust/pull/718)
- [Rust #756](https://github.com/astral-experiments/ohm-rust/pull/756)
- [Rust #721](https://github.com/astral-experiments/ohm-rust/pull/721)

### 13. Use line tables by default

**Status:** Existing stable Rust feature, enabled by default in Ohm.

For development and test builds, Ohm records file and line numbers in the debug information by
default. These line tables let backtraces point to your source, but omit the type and variable
information that an interactive debugger needs. To retain full debug information for development
builds, set `debug = true` in `[profile.dev]`. Explicit profile, configuration, and environment
settings take precedence over Ohm's default.

For example, a panic backtrace can still point to `parser.rs:42`. If you stop there in a debugger
and want to inspect a local variable such as `tokens`, rebuild with full debug information. Cargo
retains the original compilation directory and skips automatic worktree seeding for full-debug
units so the debugger finds the right checkout. `-Zohm-worktree-seeds=yes` overrides that safeguard.

See:

- [Cargo #747](https://github.com/astral-experiments/ohm-cargo/pull/747)
- [Cargo #807](https://github.com/astral-experiments/ohm-cargo/pull/807)

### 14. Use Wild for Linux linking

**Status:** Existing linker, bundled and enabled by default in Ohm.

The linker combines compiled code into the final executable. On native x86-64 Linux GNU builds,
Ohm uses Wild unless you choose a different linker. Wild reads archive members in parallel and
uses up to 32 threads by default.

Wild performs a full link each time it runs. After a dependency changes, Ohm can pass saved
object files to Wild. It can also reuse an integration test executable if the test does not
link the changed dependency. If the output file has another hard link, Wild replaces the file
at the output path so the other link still opens the previous executable.

See:

- [Cargo #746](https://github.com/astral-experiments/ohm-cargo/pull/746)
- [Ohm #112](https://github.com/astral-sh/ohm/pull/112)
- [Ohm #181](https://github.com/astral-sh/ohm/pull/181)

### 15. Avoid repeated Cargo preparation work

**Status:** New optimization.

Cargo resolves the workspace's dependencies before many commands. Ohm saves that result and reuses
it when the relevant manifest contents, lockfile, configuration, and toolchain have not changed.
Cargo can reuse the selected versions after edits confined to trailing profile tables or workspace
Rust and Clippy lint tables, while still applying the new settings. Cargo can also reuse validated
package and feature selections for the current command, and keeps two recent resolutions for branch
switches. Changes to the selected roots or features invalidate the affected selection.
For Git patches, Cargo verifies the locked versions, revisions and dependency edges before
reusing a selection. A version mismatch forces a fresh resolution, even at the same commit.

For example, fixing a bug in `parse_number` leaves the workspace's dependency versions unchanged.
The next check can reuse the saved resolution. Adding a dependency to `Cargo.toml` invalidates it,
so Cargo resolves the dependencies again.

Cargo stores lockfile dependencies as compact lists until it needs the full graph. It indexes
workspace members, collects package IDs once per selection, and shares dependency lists across
scheduling and fingerprint checks. On Unix, it can reuse the text of some manifest warnings while
still evaluating each lint.
Cargo borrows fields from v4 lockfiles it generates and shares inherited lint flags across members.

Cargo shares inherited dependency declarations across workspace members. On Unix, it also caches
parsed registry manifests in Cargo home. If two projects use the same published crate, the second
can reuse the manifest parsed by the first. Cargo checks that the contents and parser version
match. On a cache miss, it parses the TOML and reports errors against the original file.
For published crates that list their targets explicitly, Cargo can also reuse validated build
settings and load custom metadata on demand.

Ohm avoids repeated filesystem checks and skips work the command doesn't need, such as initializing
Git or generating a software bill of materials. On Unix, when Cargo needs at least 128 uncached
checksums to tell whether a build is up to date, it can hash the source files in parallel. It uses
up to four of the build's job slots and releases them before running compilers or build scripts.

Rustc hashes each input using its original filename. If two Unix filenames have an ambiguous
spelling in a dependency file, rustc omits the ambiguous checksum rather than using the wrong input.
Cargo checks the contents of compiler argument files such as `@flags` before reusing a result.
It puts compiler options before `--` and honors `--crate-version` in rustdoc argument files.
Rustc and rustdoc combine repeated `--remap-path-scope` options.

Cargo also avoids parsing the same registry URL for every package in a lockfile, copying workspace
lint tables that a member does not inherit, and scanning explicit workspace members when there are
no exclusions to override. It caches registry manifest warnings alongside the parsed manifest and
reuses the lockfile bytes it has just encoded. When a build script needs a list of package files,
Cargo can recognize a Git index it has already verified. It still walks the working tree, so new
untracked files are visible.

See:

- [Cargo #725](https://github.com/astral-experiments/ohm-cargo/pull/725)
- [Cargo #786](https://github.com/astral-experiments/ohm-cargo/pull/786)
- [Cargo #774](https://github.com/astral-experiments/ohm-cargo/pull/774)
- [Cargo #756](https://github.com/astral-experiments/ohm-cargo/pull/756)
- [Cargo #772](https://github.com/astral-experiments/ohm-cargo/pull/772)
- [Cargo #787](https://github.com/astral-experiments/ohm-cargo/pull/787)
- [Cargo #727](https://github.com/astral-experiments/ohm-cargo/pull/727)
- [Cargo #730](https://github.com/astral-experiments/ohm-cargo/pull/730)
- [Cargo #762](https://github.com/astral-experiments/ohm-cargo/pull/762)
- [Cargo #729](https://github.com/astral-experiments/ohm-cargo/pull/729)
- [Cargo #785](https://github.com/astral-experiments/ohm-cargo/pull/785)
- [Cargo #773](https://github.com/astral-experiments/ohm-cargo/pull/773)
- [Rust #739](https://github.com/astral-experiments/ohm-rust/pull/739)
- [Cargo #823](https://github.com/astral-experiments/ohm-cargo/pull/823)
- [Cargo #824](https://github.com/astral-experiments/ohm-cargo/pull/824)
- [Cargo #825](https://github.com/astral-experiments/ohm-cargo/pull/825)
- [Cargo #826](https://github.com/astral-experiments/ohm-cargo/pull/826)
- [Cargo #827](https://github.com/astral-experiments/ohm-cargo/pull/827)
- [Cargo #833](https://github.com/astral-experiments/ohm-cargo/pull/833)
- [Cargo #841](https://github.com/astral-experiments/ohm-cargo/pull/841)
- [Cargo #842](https://github.com/astral-experiments/ohm-cargo/pull/842)
- [Cargo #843](https://github.com/astral-experiments/ohm-cargo/pull/843)
- [Cargo #844](https://github.com/astral-experiments/ohm-cargo/pull/844)
- [Cargo #845](https://github.com/astral-experiments/ohm-cargo/pull/845)
- [Cargo #846](https://github.com/astral-experiments/ohm-cargo/pull/846)
- [Cargo #847](https://github.com/astral-experiments/ohm-cargo/pull/847)
- [Cargo #848](https://github.com/astral-experiments/ohm-cargo/pull/848)
- [Cargo #852](https://github.com/astral-experiments/ohm-cargo/pull/852)
- [Rust #848](https://github.com/astral-experiments/ohm-rust/pull/848)

### 16. Cache unchanged ThinLTO objects

**Status:** New optimization, enabled by default for eligible Linux builds.

ThinLTO optimizes code across compilation units. In supported non-incremental native builds, Ohm
can reuse the finished object for an unchanged unit, avoiding repeated LLVM optimization and code
generation. Cache keys cover the compiler, target, options, bitcode, and the cross-unit information
that affects optimization. This preserves the build's selected optimization settings.

With a shared build directory, Cargo shares these objects between compatible builds and cleans them
with `cargo +ohm gc`. If Cargo can't track where the cached objects came from, it keeps new objects
private. Private caches are pruned after builds; explicitly configured compiler cache directories
retain their own cleanup policy.

Unsupported compiler configurations, instrumentation, and wrappers keep ordinary compilation, as do
cache misses or failures. Use `-Zohm-thinlto-cache=no` to disable this default, or
`-Zohm-defaults=no` to disable it with Ohm's other defaults.

See:

- [Cargo #750](https://github.com/astral-experiments/ohm-cargo/pull/750)
- [Cargo #761](https://github.com/astral-experiments/ohm-cargo/pull/761)
- [Rust #734](https://github.com/astral-experiments/ohm-rust/pull/734)

## rustfmt

### 17. Format only what changed

**Status:** New optimization.

After a successful run, Ohm's `cargo fmt` remembers which workspace packages it formatted. It can
skip those packages on the next run if their sources, configuration, and formatter have not changed.
When a module changes, Ohm can format or verify just that module if it can determine which crate
owns it and how the modules connect. Otherwise, it formats the whole crate. Set `OHM_INCREMENTAL_FMT=0`
to disable the cache. Ohm validates the files rustfmt read, including runtime libraries, and
falls back to a full pass when inputs change concurrently or it cannot verify the module graph.
When manifest and source edits affect only some targets, it can check those targets separately.

For `cargo fmt --check`, the wrapper distinguishes the check flag from option values such as
a file named `--check`. It inserts the flag before rustfmt's end-of-options marker (`--`).
It preserves `fmt` as a package name, reports invalid UTF-8 and recognizes grouped flags like
`-ql`. If a signal interrupts a help, version or configuration request, the command fails.

Ohm also reduces filesystem and parsing work during formatting. For example, on Linux it can resolve
eligible paths with a single filesystem lookup, and it can skip scanning for comments when the text
contains no `/` character.

In the Codex benchmark, checking formatting on unchanged sources took 12.94 seconds with
stock Rust and 0.20 seconds with Ohm. After an edit, it took 13.23 and 0.34 seconds, respectively.
Ohm's formatting cache was already warm in both cases. Filling the cache can make a first run slower.

See:

- [rustfmt #121](https://github.com/astral-experiments/ohm-rustfmt/pull/121)
- [rustfmt #123](https://github.com/astral-experiments/ohm-rustfmt/pull/123)
- [rustfmt #124](https://github.com/astral-experiments/ohm-rustfmt/pull/124)
- [rustfmt #125](https://github.com/astral-experiments/ohm-rustfmt/pull/125)
- [rustfmt #126](https://github.com/astral-experiments/ohm-rustfmt/pull/126)
- [rustfmt #134](https://github.com/astral-experiments/ohm-rustfmt/pull/134)
- [rustfmt #133](https://github.com/astral-experiments/ohm-rustfmt/pull/133)
- [rustfmt #135](https://github.com/astral-experiments/ohm-rustfmt/pull/135)
- [rustfmt #136](https://github.com/astral-experiments/ohm-rustfmt/pull/136)
- [rustfmt #137](https://github.com/astral-experiments/ohm-rustfmt/pull/137)
- [rustfmt #138](https://github.com/astral-experiments/ohm-rustfmt/pull/138)
- [rustfmt #139](https://github.com/astral-experiments/ohm-rustfmt/pull/139)
- [rustfmt #140](https://github.com/astral-experiments/ohm-rustfmt/pull/140)

## Rust compiler

Ohm builds rustc on the development channel to enable experimental options, while retaining stable
Rust's type checking and borrow checking defaults.

### 18. Run the compiler frontend in parallel

**Status:** Existing experimental Rust feature, enabled by default in Ohm.

When Cargo invokes the compiler, Ohm enables Rust's experimental parallel frontend. The compiler can
then use up to eight threads to parse and analyze a crate. You can choose a thread count explicitly
or disable Ohm's defaults with `-Zohm-defaults=no`. Invoking `rustc` directly does not enable this
default. More threads can also increase memory use.

For incremental debug checks on x86-64 Linux, Cargo uses one frontend thread for small workspace
crates. It uses the previous successful check's dependency file to identify them. The first check
keeps the usual thread count, as do larger crates. Explicit compiler flags take precedence.

For example, a build may reach a large parser crate after all its dependencies have finished. Even
if Cargo has no other crates ready to compile, the compiler can check independent function bodies in
the parser on several threads. In a native build, one thread can also start encoding the parser's
metadata while another works out which symbols it exports.

In an experiment, we changed only the frontend thread setting and ran development sessions for Ruff,
uv, and Codex. Their combined time fell from 1,032 to 720 seconds, about 30%.

See:

- [Cargo #742](https://github.com/astral-experiments/ohm-cargo/pull/742)
- [Cargo #771](https://github.com/astral-experiments/ohm-cargo/pull/771)
- [Rust #743](https://github.com/astral-experiments/ohm-rust/pull/743)
- [Rust #771](https://github.com/astral-experiments/ohm-rust/pull/771)

### 19. Compile codegen units in batches

**Status:** New optimization.

The compiler divides generated code into units that LLVM can compile separately. Ohm compiles later
units in batches of up to two, rather than processing them one at a time. This bounds the amount of
intermediate code waiting for LLVM while allowing more work to proceed in parallel.

In a benchmark that replayed development commits, the batches made ty 7.6% faster and ripgrep 2.0%
faster, but uv 0.9% slower. CPU use rose in all three, and ty's peak memory use rose 6.2%.

See:

- [Rust #742](https://github.com/astral-experiments/ohm-rust/pull/742)

### 20. Reuse compiler work across incremental builds

**Status:** New optimization.

The compiler groups generated code into units that it can compile separately. Ohm keeps these
groups stable across edits and reuses compatible decisions about where generic code belongs. It also
retains cached query results from those decisions so they can be reused after a later edit. This can
increase the size of the query cache; set `OHM_RETAIN_MONO_QUERY_VALUES=0` to disable the retention.

For incremental builds at optimization levels 0 and 1, Ohm can split large codegen units into
smaller stable groups. A later edit may then need to recompile only one group. Splitting can
increase stored object size and affect runtime performance. Use `-Zohm-cgu-split-limit` to change
the maximum number of groups, or `-Zohm-split-large-cgus=no` to disable splitting.

For built-in x86-64 and AArch64 GNU Linux targets using LLVM without LTO, Ohm can reuse object
code for units that cannot read an external assembly input, while recompiling units that can. Ohm
also recognizes supported assembly that reads no files, including some register-only instructions
and literal Linux system calls. Changes to a private item's native export name invalidate the
relevant cached metadata.

On x86-64 Linux, LLVM can also reuse a verified object when source lines, caller locations, or
supported symbol references change. It updates the applicable runtime and debug records together,
and recompiles when the input, settings, or mapping cannot be verified. Cache misses and eviction
add work, and retaining objects across branches uses disk space.

Rustc and LLVM can verify caller locations and debug lines from one record and reuse the updated
object on the next edit. Adding an enum variant can also leave an object reusable if the code only
tests whether an optional value is `None`.
On x86-64 Linux, LLVM can retarget a call when only a generic method’s `impl` number changes.
With line tables only, it can also update references to a renamed hidden static. It verifies
each affected relocation.

Rustc tracks which fields, methods, and trait implementations each query reads, so unrelated edits
can leave type and borrow checking reusable. It can restore parsed syntax for unchanged modules,
validate completed checks across compatible dependency updates, and refresh library metadata after
checking its inputs. Failed verification falls back to ordinary compilation.
For example, moving a sibling field need not invalidate the result of type checking `packet.data`.
Rustc hashes the layout of a type without the seed used to randomize it. It recomputes
randomized layouts on each incremental build. Callers can also share the result of a successful
global trait check, including any outstanding lifetime obligations.

Ohm also reuses part of the metadata it has already encoded when its inputs have not changed. This
includes source-written exported macros when their text and source locations match. Generated macros
or changed locations require fresh encoding; `-Zohm-metadata-macro-reuse=no` disables this metadata
reuse for macros. If an incremental query cache cannot be loaded, Ohm discards the matching
dependency graph and recomputes it.

For example, suppose a test binary calls `parse::<u32>` and `parse::<u64>`. Changing an error
message in one test may leave both generated versions of `parse` and their dependencies unchanged.
Ohm can reuse its previous decisions about which compilation group contains each version, while
still compiling the edited test.

When rustc loads an unchanged query result from disk, it can keep the encoded bytes for the next
build. If it recomputes the result, it saves the new value even when its fingerprint matches the
old one. That matters when an edit moves the line an error points to without changing anything
else about the result. When replacing its private query cache and dependency graph, rustc unlinks
the old files first. On ext4 this can avoid waiting for writes to files it is about to discard.

In a Codex TUI experiment, we repeatedly made and reverted one edit, then rebuilt the test binary.
Reusing the compiler's grouping decisions reduced average code generation time from 8.67 to 7.06
seconds.

In one uv comparison from the same starting state, retaining query results reduced an edited test
from 18.96 to 15.49 seconds. Including the preceding compiler refresh, the cycle fell from 24.53 to
20.80 seconds.

In an edit-and-rebuild experiment at optimization level 1, splitting reduced times by 32.8% for ty
and 45.8% for uv. Splitting also made ty's tests about 3–4% slower and increased uv's cold-build
time by 5.7% in separate comparisons.

See:

- [Rust #711](https://github.com/astral-experiments/ohm-rust/pull/711)
- [Rust #713](https://github.com/astral-experiments/ohm-rust/pull/713)
- [Rust #731](https://github.com/astral-experiments/ohm-rust/pull/731)
- [Rust #742](https://github.com/astral-experiments/ohm-rust/pull/742)
- [Rust #743](https://github.com/astral-experiments/ohm-rust/pull/743)
- [Rust #736](https://github.com/astral-experiments/ohm-rust/pull/736)
- [Rust #739](https://github.com/astral-experiments/ohm-rust/pull/739)
- [Rust #744](https://github.com/astral-experiments/ohm-rust/pull/744)
- [Rust #755](https://github.com/astral-experiments/ohm-rust/pull/755)
- [Rust #757](https://github.com/astral-experiments/ohm-rust/pull/757)
- [LLVM #80](https://github.com/astral-experiments/ohm-llvm/pull/80)
- [LLVM #90](https://github.com/astral-experiments/ohm-llvm/pull/90)
- [Rust #801](https://github.com/astral-experiments/ohm-rust/pull/801)
- [Rust #803](https://github.com/astral-experiments/ohm-rust/pull/803)
- [Rust #781](https://github.com/astral-experiments/ohm-rust/pull/781)
- [Rust #836](https://github.com/astral-experiments/ohm-rust/pull/836)
- [Rust #837](https://github.com/astral-experiments/ohm-rust/pull/837)
- [Rust #839](https://github.com/astral-experiments/ohm-rust/pull/839)
- [LLVM #101](https://github.com/astral-experiments/ohm-llvm/pull/101)
- [LLVM #103](https://github.com/astral-experiments/ohm-llvm/pull/103)
- [LLVM #104](https://github.com/astral-experiments/ohm-llvm/pull/104)
- [LLVM #107](https://github.com/astral-experiments/ohm-llvm/pull/107)
- [LLVM #108](https://github.com/astral-experiments/ohm-llvm/pull/108)
- [Rust #850](https://github.com/astral-experiments/ohm-rust/pull/850)
- [Rust #851](https://github.com/astral-experiments/ohm-rust/pull/851)

### 21. Reuse async code after it moves

**Status:** New optimization.

Moving async code to another line can invalidate compiled code even when its behavior stays the
same. Ohm tracks the source locations used by debuggers separately from the layout used to generate
code, so the compiler can reuse more of its previous output. By default, debug information omits
declaration locations for the generated coroutine states. Pass `-Zdebug-info-type-line-numbers=true`
to restore those locations.

For example, adding a comment above an unchanged async function shifts its line numbers. Ohm keeps
those source locations separate from the layout of the function's saved state, so the line shift
alone need not invalidate compiler work that depends only on that layout.
For `.await`, moving the start of a generated temporary need not invalidate a check if the awaited
expression, suspension point and saved state stay the same.

In a uv benchmark with full debug information, development commands that exercised Python
version files took a total of 140.81 seconds before this change and 123.25 seconds after it. A
separate benchmark of uv's PyPI JSON parsing was essentially unchanged.

See:

- [Rust #719](https://github.com/astral-experiments/ohm-rust/pull/719)
- [Rust #840](https://github.com/astral-experiments/ohm-rust/pull/840)

### 22. Reduce repeated compiler work

**Status:** New optimization.

Ohm also removes smaller sources of repeated work inside the compiler. It reuses incremental query
results, avoids walking the same type constraints twice, and skips unnecessary work when generating
code for development builds. For example, it can omit cleanup paths that have become empty and avoid
constructing intermediate lists while checking type constraints. Other changes avoid repeated
lookups, reuse LLVM target machines, and reduce the size of compiler data structures.

When laying out async state, Ohm skips redundant work when tracking which values are live at the
same time. This backports a change from
[rust-lang/rust #163126](https://github.com/rust-lang/rust/pull/163126). On Unix, Ohm also reduces
peak memory use by keeping a read-only mapping of an incremental query cache while rewriting it,
instead of copying the retained data into memory.

For example, a generic type `Container<T>` might require `T: Clone`. When checking a use of that
type, the compiler gathers the bounds that apply to it. Ohm gathers those bounds in one walk through
their declarations, avoiding a second walk and temporary lists.

Similarly, when checking an opaque return type such as `impl Iterator`, rustc can reuse its
declared bounds each time it compares two lifetimes. When looking for implementations of a trait,
it skips crates whose metadata lists none for that trait.

Rustc can also reuse a trait lookup after an unrelated implementation changes, including lookups
for primitive types and small tuples. When a node has no attributes, the early lint visitor can keep
using the enclosing lint settings. Rustc also walks the packed dependency indexes from the previous
build without updating a separate count at every edge.

Rustc records tool prefixes when registering lint names, so it can identify a missing tool with one
lookup. When linking a test binary, it can skip decoding a dependency's generic export list if the
crate's metadata shows that the list has no symbols requiring special treatment.
Rustc decodes each source span once when hashing a native metadata location. LLVM can batch
updates to a register's live range when it contains many disjoint intervals.

Every generated Rust test imports the `test` crate. Once rustc has resolved that name, it can
reuse the result for the remaining tests in the same compilation.

Compiler workers allocate caches for trait bounds and function signatures on first use. A query
can also reuse the buffer that an earlier query used to record its dependencies. Keeping those
buffers available saves allocations but can increase memory use.
Rustc appends procedural macro tokens in batches, reserving space once per batch.

Rustc can lower eligible large literal tables as a single checked constant, and LLVM can share
repeated function bodies or lower suitable string comparisons to a table lookup. With
`CARGO_UNSTABLE_OHM_FOCUSED_TESTS=true`, an exact test filter can produce a runner for the selected
test. This setting is opt-in.

For some literal arrays with at least 128 rows, check metadata stores the evaluated value and
type in place of the initializer code. Rustc can also reuse a compact table of string tuples
across checks. Clippy and rustfmt preserve the original source for these tables.

In an experiment, the simpler checks of type constraints reduced the time to check Ruff's
`ty_python_semantic` crate by about 4%. In a separate experiment, the changes to code generation in
development builds reduced `uv-resolver` compilation time by about 8–9%.

In another experiment, the lookup and data-structure changes, together with Cargo's filesystem
caches, reduced total rebuild time across 13 uv development commits from 478.19 to 446.97 seconds,
or 6.5%. Focused Ruff measurements of the query-cache change saved about 36 MiB during a check and
114 MiB during a build, with no consistent wall-time improvement.

See:

- [Rust #716](https://github.com/astral-experiments/ohm-rust/pull/716)
- [Rust #748](https://github.com/astral-experiments/ohm-rust/pull/748)
- [Rust #729](https://github.com/astral-experiments/ohm-rust/pull/729)
- [Rust #833](https://github.com/astral-experiments/ohm-rust/pull/833)
- [Rust #736](https://github.com/astral-experiments/ohm-rust/pull/736)
- [Rust #750](https://github.com/astral-experiments/ohm-rust/pull/750)
- [Rust #741](https://github.com/astral-experiments/ohm-rust/pull/741)
- [Rust #745](https://github.com/astral-experiments/ohm-rust/pull/745)
- [Rust #768](https://github.com/astral-experiments/ohm-rust/pull/768)
- [Rust #749](https://github.com/astral-experiments/ohm-rust/pull/749)
- [Rust #735](https://github.com/astral-experiments/ohm-rust/pull/735)
- [Rust #758](https://github.com/astral-experiments/ohm-rust/pull/758)
- [Rust #805](https://github.com/astral-experiments/ohm-rust/pull/805)
- [Rust #730](https://github.com/astral-experiments/ohm-rust/pull/730)
- [LLVM #89](https://github.com/astral-experiments/ohm-llvm/pull/89)
- [LLVM #91](https://github.com/astral-experiments/ohm-llvm/pull/91)
- [Rust #838](https://github.com/astral-experiments/ohm-rust/pull/838)
- [LLVM #102](https://github.com/astral-experiments/ohm-llvm/pull/102)
- [Rust #849](https://github.com/astral-experiments/ohm-rust/pull/849)
- [Rust #852](https://github.com/astral-experiments/ohm-rust/pull/852)
- [Rust #853](https://github.com/astral-experiments/ohm-rust/pull/853)
- [Clippy #147](https://github.com/astral-experiments/ohm-rust-clippy/pull/147)
- [rustfmt #141](https://github.com/astral-experiments/ohm-rustfmt/pull/141)

### 23. Reduce allocator page-clearing work

**Status:** Default allocator setting on Linux.

Ohm disables transparent huge pages in rustc's mimalloc allocator by default. A Ruff edited-check
profile found that clearing huge pages accounted for roughly 40% of sampled CPU time. Disabling them
reduced the median check from 10.78 to 8.60 seconds across four trials. The `MIMALLOC_ALLOW_THP`
environment override remains available. See [Rust #726](https://github.com/astral-experiments/ohm-rust/pull/726).

### 24. Avoid generating async bodies for metadata

**Status:** New optimization.

During `cargo check`, the compiler needs to know how an async function's state is laid out in
memory. Ohm can compute that layout without also constructing the code that resumes or drops the
future. The compiler generates those bodies later if it needs them for a build. This reduces work
during checks and leaves less metadata for dependent crates to read.

For example, consider a function that waits before printing a message:

```rust
async fn print_when_ready(message: String, ready: impl std::future::Future<Output = ()>) {
    ready.await;
    println!("{message}");
}
```

If the wait pauses execution, the future must keep `message` until it can print it. During a check,
Ohm determines how to store that state. It defers constructing the code that resumes the function or
drops its saved values until a build needs it.

In an experiment on `codex-core`, the metadata shrank from 23.43 to 11.34 MB and average
compilation time fell from 29.05 to 28.70 seconds.

See:

- [Rust #719](https://github.com/astral-experiments/ohm-rust/pull/719)

### 25. Reuse compiler work generated by derive macros

**Status:** New optimization.

Ohm can reuse type and borrow checking for methods generated by a derive when the derive moves but
its inputs remain unchanged. It identifies the derive relative to a nearby source-written definition
in the same file. Moving or deleting that anchor can still invalidate the work.

For example, adding a line above `#[derive(serde::Serialize)]` shifts the derive's source location.
The macro still runs and can observe the new location, but Ohm can reuse checks of its unchanged
generated methods. By default, Ohm does not cache native derive or attribute macro expansions.
Cargo's trust settings for sharing compiled macros across worktrees control a separate cache.

Set `RUSTC_OHM_PURE_MACROS` to a comma-separated list such as `ruff_macros::ViolationMetadata` to
reuse eligible expansions of those named macros. The list is empty by default and trusts every
source and version with those names. Untracked inputs, dynamic libraries, or side effects can make
this opt-in silently reuse stale results.

With Ohm defaults enabled, `CARGO_UNSTABLE_OHM_OPTIMIZE_MACRO_DEPS=true` builds eligible registry
dependencies at optimization level 1 for host macros. A workspace macro must declare the matching
dependency with its `proc-macro` feature active. Profile overrides take precedence. The setting is
off by default, adds first-build work, and can store an extra copy of a dependency.

See:

- [Rust #766](https://github.com/astral-experiments/ohm-rust/pull/766)
- [Rust #827](https://github.com/astral-experiments/ohm-rust/pull/827)
- [Cargo #813](https://github.com/astral-experiments/ohm-cargo/pull/813)

## Clippy

### 26. Reuse Clippy results for unchanged modules

**Status:** New optimization.

Ohm uses the compiler's incremental query system to cache the results of selected Clippy lint
passes. After an edit, it can reuse results from unchanged modules instead of running those passes
again. If Ohm cannot safely track all the inputs to a lint pass, that pass still scans the whole
crate. Automatic fixes and JSON diagnostics use the whole-crate traversal to preserve
suggestion order. Cached documentation lints track included Markdown and macro source text.
Maintaining the cache can add overhead on small crates.

For example, suppose you edit a private helper in `parser.rs`. If the edit leaves `network.rs` and
the inputs to its cached lint passes unchanged, Ohm can replay that module's warnings while checking
the code affected by your edit.

See:

- [Clippy #135](https://github.com/astral-experiments/ohm-rust-clippy/pull/135)

Ohm also skips expensive lint analysis when it can establish that no warning can result. For
example, the change in [Clippy #136](https://github.com/astral-experiments/ohm-rust-clippy/pull/136) skips the
analysis for unnecessary clones in functions with no relevant calls.

See:

- [Clippy #136](https://github.com/astral-experiments/ohm-rust-clippy/pull/136)

### 27. Preserve dependency reuse during Clippy

**Status:** New optimization.

Clippy runs workspace crates through its compiler wrapper, while ordinary dependencies still use
rustc. Ohm lets dependencies reuse compatible check and build results while running Clippy on the
workspace crates. It also caches compiler capability checks when switching between rustc and Clippy.
Cargo retains a verified resolution for each wrapper and avoids repeatedly hashing an unchanged
Clippy driver. Clippy tracks private definitions and re-exports used by configured lints.
Cargo tracks which `clippy.toml` applies, even when no file exists yet. Clippy tracks regular
argument files like `@lint.flags` and handles help and version requests only before `--`.
It ignores those flags in option values and places compiler flags before `--`. Clippy preserves
empty arguments and literal separators, reports invalid UTF-8 and reads streamed arguments
once when selecting a sysroot or verifying fixes.

For example, after checking a workspace, running Clippy can reuse unchanged registry dependencies
instead of checking them again. Workspace crates still run through Clippy, including after an edit
that introduces a lint.

See:

- [Cargo #754](https://github.com/astral-experiments/ohm-cargo/pull/754)
- [Cargo #791](https://github.com/astral-experiments/ohm-cargo/pull/791)
- [Cargo #814](https://github.com/astral-experiments/ohm-cargo/pull/814)
- [Clippy #138](https://github.com/astral-experiments/ohm-rust-clippy/pull/138)
- [Cargo #828](https://github.com/astral-experiments/ohm-cargo/pull/828)
- [Clippy #139](https://github.com/astral-experiments/ohm-rust-clippy/pull/139)
- [Clippy #140](https://github.com/astral-experiments/ohm-rust-clippy/pull/140)
- [Clippy #141](https://github.com/astral-experiments/ohm-rust-clippy/pull/141)
- [Clippy #142](https://github.com/astral-experiments/ohm-rust-clippy/pull/142)
- [Clippy #143](https://github.com/astral-experiments/ohm-rust-clippy/pull/143)
- [Clippy #144](https://github.com/astral-experiments/ohm-rust-clippy/pull/144)
- [Clippy #145](https://github.com/astral-experiments/ohm-rust-clippy/pull/145)
- [Clippy #146](https://github.com/astral-experiments/ohm-rust-clippy/pull/146)

## Documentation tests

### 28. Cache inline doctests

**Status:** New optimization, enabled by default for eligible documentation tests.

For host tests of libraries using the Rust 2024 edition, Ohm can cache supported inline examples
and their compiled object files. It still runs every selected example and repeats the final link to
pick up changes to native archives. An edit to an example or its included Markdown invalidates the
cache.

Cargo's default `audited` macro trust policy reruns rustdoc when an example can use an unaudited
procedural macro. Set `CARGO_UNSTABLE_OHM_PROC_MACRO_TRUST=all` only when you trust the macros
and helpers to track every input. Otherwise, an untracked change can leave a stale result. This
opt-in permits eligible workspace macros, but workspace build scripts and locally patched helpers
still require rustdoc. `-Zohm-proc-macro-trust=audited` restores the default for one command.

Libraries with `compile_fail` examples, custom rustdoc flags, unsupported test arguments, custom
rustdoc, or a target runner use ordinary rustdoc. Pass `-Zohm-cached-doctests=no` to run eligible
examples through rustdoc as well.

In the Ruff benchmark with macro trust set to `all`, the median warm `cargo test --doc` took
17.980 seconds with stock Rust and 1.982 seconds with Ohm.

See:

- [Cargo #784](https://github.com/astral-experiments/ohm-cargo/pull/784)
- [Ohm #254](https://github.com/astral-experiments/ohm/pull/254)
