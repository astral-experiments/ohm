# Optimizations

Ohm 1.100.0-15 builds on Rust 1.100.0 and LLVM 23.1.5. Its development optimizations are enabled by
default unless a section says otherwise. Use `cargo +ohm -Zohm-defaults=no` to disable Ohm's
experimental defaults. See the [benchmarks](../BENCHMARKS.md) for measurements against stock Rust.

## Cargo and builds

### 1. Avoid rebuilding dependents after private changes

Cargo normally recompiles a crate when a dependency changes. Ohm hashes the public interface of
eligible libraries and reuses dependent crates when that interface is unchanged. For example,
editing a private helper in `parser` can rebuild `parser` while leaving `linter`, which depends on
it, fresh. A linked executable must still incorporate the new parser code.

The hash covers information downstream code can observe, including reachable types and traits,
re-exports, macros, and source locations. Changes to these inputs invalidate dependent work. If the
interface changes, Cargo can start compiling dependents as soon as fresh metadata is available.
[Public interface hashing](https://github.com/astral-experiments/ohm-rust/pull/708) ·
[Cargo reuse](https://github.com/astral-experiments/ohm-cargo/pull/717)

### 2. Relink executables without recompiling them

Ohm implements the [Relink, don't rebuild](https://github.com/rust-lang/compiler-team/issues/790)
proposal for eligible executables and tests. After a dependency changes, Cargo can reuse the
executable's compiled objects and relink them with the updated dependency. It verifies saved objects
and link inputs first, recompiling or relinking when it cannot prove they are still valid. Changes
to native libraries, build scripts, or procedural macros can require additional work. Use
`-Zrelink-only=no` to disable this optimization.
[Relinking](https://github.com/astral-experiments/ohm-cargo/pull/718)

On x86-64 GNU/Linux, `-Zohm-split-limited-debuginfo` can reduce repeated link work in eligible
development builds with limited debug information. It is off by default. Debuggers need the matching
`.dwo` files at their original paths, and cleaning or rebuilding can remove them.
[Separate debug files](https://github.com/astral-experiments/ohm-cargo/pull/816)

### 3. Reuse builds during checks

After `cargo +ohm build`, a compatible `cargo +ohm check` or Clippy run can reuse metadata and
compiler work from that build. Cargo validates compiler settings, dependency identities, inputs, and
cached diagnostics. It falls back to a check when outputs are missing, diagnostics cannot be
replayed correctly, or mixing checked and compiled libraries would introduce incompatible copies.
After `cargo clean -p`, surviving dependencies can remain reusable.
[Build-to-check reuse](https://github.com/astral-experiments/ohm-cargo/pull/735) ·
[Graph repair](https://github.com/astral-experiments/ohm-cargo/pull/760)

For standalone checks, opt into `-Zohm-terminal-checks` to avoid writing library metadata when no
consumer needs it. A later check of a dependent may need to compile that library again. JSON clients
that consume only diagnostics can use `-Zohm-terminal-checks=diagnostics`, which may report an empty
`filenames` array. Leave this off if another tool reads the metadata file.
[Standalone checks](https://github.com/astral-experiments/ohm-cargo/pull/817)

### 4. Reuse checks during builds

For eligible debug library builds, Ohm saves type-checking and borrow-checking results from
`cargo check` and reuses them during a compatible native build. It also retains generated objects
for future builds. Shared checkpoints use extra disk space. Release builds, test targets, procedural
macros, build scripts, and unsupported compiler configurations use ordinary behavior. Pass
`-Zohm-shared-stages=no` to both commands to opt out.
[Shared stages](https://github.com/astral-experiments/ohm-cargo/pull/751) ·
[Compiler checkpoints](https://github.com/astral-experiments/ohm-rust/pull/740)

### 5. Share compiled dependencies across worktrees

Set `CARGO_BUILD_BUILD_DIR` to the same directory across trusted projects or worktrees. Ohm can then
share eligible compiled registry dependencies after validating the compiler, package, configuration,
and build inputs. Locks coordinate concurrent readers and writers. Keep a distinct target directory
for each worktree so its workspace outputs, incremental state, and scratch files remain private. Set
`CARGO_UNSTABLE_OHM_PROC_MACRO_TRUST=all` or `CARGO_UNSTABLE_OHM_NATIVE_TOOL_TRUST=all` to permit
more reuse of authenticated registry macros or native build tools. These opt-ins can be unsound if
those tools use untracked inputs.
[Shared build directory](https://github.com/astral-experiments/ohm-cargo/pull/736) ·
[Concurrent builds](https://github.com/astral-experiments/ohm-cargo/pull/801)

### 6. Seed new worktrees from an existing build

`cargo +ohm worktree add` prepares a Git worktree with compatible workspace artifacts and
incremental state from an existing build. Where supported, it uses copy-on-write to share storage
until either copy changes. The new checkout retains its own target directory and resolves manifests
and source paths for that checkout. Cargo rejects overlapping target directories.
[Worktree creation](https://github.com/astral-experiments/ohm-cargo/pull/745)

### 7. Start checking dependent crates earlier

Ohm uses the idea behind [Headstart](https://github.com/PowderworksCode/headstart). Rustc publishes
a library's interface metadata while it is still checking function bodies, allowing Cargo to begin
checking dependents in parallel. Both crates are fully checked. If the upstream library fails after
publishing provisional metadata, Cargo invalidates dependent work before the next attempt.
[Compiler metadata](https://github.com/astral-experiments/ohm-rust/pull/733) ·
[Cargo scheduling](https://github.com/astral-experiments/ohm-cargo/pull/749)

### 8. Reuse integration tests that do not use a changed library

An integration test may launch the package’s executable without linking its library. After a library
edit, Ohm rebuilds the executable and reuses the test binary when rustc’s record from a successful
build confirms that neither the test nor its dependencies link the changed library. The test runs
again against the updated executable. Missing records, changed test inputs, native link inputs, or a
used dependency prevent reuse. If an early compilation read a build artifact through
`include_bytes!` or another tracked input, Cargo retries after the dependency builds. Undeclared
build-script inputs retain Cargo’s usual tracking limits.

The test harness also avoids allocating test descriptions for an unfiltered listing and handles
common commands that select one test directly.
[Integration tests](https://github.com/astral-experiments/ohm-cargo/pull/724) ·
[tracked inputs](https://github.com/astral-experiments/ohm-cargo/pull/799) ·
[libtest](https://github.com/astral-experiments/ohm-rust/pull/831)

### 9. Start compiling integration tests earlier

With Headstart and at least two build jobs, Ohm can compile an eligible native integration test
while the package library is still compiling, even on the first build. Cargo accepts the result only
if rustc confirms that the test does not use the library and the library completes successfully.
Otherwise, Cargo retries after the library finishes. Tests wait for all requested libraries and
executables before running. Disable this default with `-Zohm-early-tests=no`.
[Implementation](https://github.com/astral-experiments/ohm-cargo/pull/752)

### 10. Skip unused dev-dependency rebuilds in targeted tests

For an eligible native library-test rebuild, Ohm can omit a workspace dev dependency recorded as
unused by the previous successful test build. If rustc cannot confirm that the dependency remains
unused, Cargo retries with the full graph. Cargo accounts for tracked files, hard links, embedded
environment paths, extra outputs and compiler-wrapper depfiles. Dependencies needed elsewhere or by
build scripts still build normally.

Errors and warnings from an omitted dependency do not appear because Cargo never compiles it. Use
`-Zohm-defer-dev-deps=no` to build every declared dev dependency.
[Implementation](https://github.com/astral-experiments/ohm-cargo/pull/759) ·
[input checks](https://github.com/astral-experiments/ohm-cargo/pull/799) ·
[wrappers](https://github.com/astral-experiments/ohm-cargo/pull/804)

### 11. Run ready test binaries while compilation continues

Opt in with `cargo +ohm -Zohm-ready-tests test` or `CARGO_UNSTABLE_OHM_READY_TESTS=true`. Cargo runs
completed test binaries one at a time while other targets compile, after build scripts, application
executables and native dynamic or static libraries have finished. Unsupported platforms, runners and
terminal configurations use ordinary execution. On Linux and macOS, Cargo notices when a background
test stops after reading the terminal, so the shell can resume it with `fg` even if a signal was
missed.

Tests may compete with compilation for resources, run in a different order, or make changes before a
later compilation error. Use `-Zohm-ready-tests=no` to disable the experiment.
[Implementation](https://github.com/astral-experiments/ohm-cargo/pull/755)

### 12. Reduce build artifact disk usage

Ohm discards superseded incremental snapshots and keeps debug object filenames stable so rebuilds
replace old files. It stores metadata more compactly and avoids duplicating it in eligible registry
and Git libraries. Shared dependencies are keyed by build inputs and locked, while each worktree
keeps private mutable incremental state.

On Linux and macOS, `cargo +ohm gc` reclaims idle target outputs, unused shared dependencies,
compiler caches and ThinLTO objects. By default it waits an hour after a target’s last use, skips
locked active builds, and stops at Linux mount boundaries. Run
`cargo +ohm gc --max-age 2d --dry-run` to inspect eligible files before removing them. `cargo clean`
removes the project’s private state, and externally configured target directories can survive
worktree removal. [Garbage collection](https://github.com/astral-experiments/ohm-cargo/pull/757) ·
[Idle targets](https://github.com/astral-experiments/ohm-cargo/pull/764) ·
[Compact libraries](https://github.com/astral-experiments/ohm-cargo/pull/731)

### 13. Use line tables by default

Development and test profiles default to line-table debug information, which preserves source
locations in backtraces but omits the variable and type information an interactive debugger needs.
Set `debug = true` in `[profile.dev]` for full debug information. Explicit profile, configuration
and environment settings take precedence.

For full debug information, Cargo retains the original compilation directory and skips automatic
worktree seeding so a debugger finds the right checkout. `-Zohm-worktree-seeds=yes` explicitly
overrides that safeguard. On supported x86-64 Linux builds, LLVM can also reuse eligible machine
objects when edits move source lines, after validating the optimized IR, debug records and target
policy. [Default](https://github.com/astral-experiments/ohm-cargo/pull/747) ·
[debug paths](https://github.com/astral-experiments/ohm-cargo/pull/807) ·
[LLVM reuse](https://github.com/astral-experiments/ohm-llvm/pull/80)

### 14. Use Wild for Linux linking

Ohm bundles Wild and selects it by default for native x86-64 GNU/Linux builds unless you configure
another linker. Wild reads archive members in parallel and uses up to 32 threads. It performs a
complete link each time, but Ohm can provide previously compiled object files after a dependency
edit. [Default linker](https://github.com/astral-experiments/ohm-cargo/pull/746)

### 15. Avoid repeated Cargo preparation work

Ohm caches workspace dependency resolution and validated package and feature selections. It checks
manifests, lockfiles, configuration, toolchains, requested roots, inherited versions and local
patches before reuse, and falls back to ordinary resolution when an input or authenticated record
changes. Keeping the last two resolutions also helps when switching branches. A source-only edit can
reuse the graph, while adding a dependency forces resolution again.

Cargo caches parsed registry manifests, shares inherited workspace declarations, and avoids
repeatedly decoding lockfiles, hashing graph keys, formatting package IDs and parsing unchanged
diagnostics. It checks complete keys and source contents before accepting cached data. On Unix,
Cargo can hash at least 128 uncached source checksums in parallel using up to four available build
jobs. A complete locked Git checkout can be used without initializing a network transport, and an
incomplete checkout follows the usual repair path.
[Resolution](https://github.com/astral-experiments/ohm-cargo/pull/786) ·
[manifests](https://github.com/astral-experiments/ohm-cargo/pull/787) ·
[graph](https://github.com/astral-experiments/ohm-cargo/pull/820)

### 16. Cache unchanged ThinLTO objects

For eligible non-incremental native Linux builds, Ohm caches the finished object for a ThinLTO unit.
The cache key includes the compiler, target, options, bitcode and cross-unit optimization inputs, so
reuse preserves the selected optimization settings. Compatible builds share objects through the
shared build directory and `cargo +ohm gc` removes unused entries. Objects without verified
provenance remain private.

Unsupported configurations, instrumentation, wrappers, cache misses and failures use ordinary
compilation. Disable the default with `-Zohm-thinlto-cache=no`, or disable all Ohm defaults with
`-Zohm-defaults=no`. [Cargo](https://github.com/astral-experiments/ohm-cargo/pull/750) ·
[rustc](https://github.com/astral-experiments/ohm-rust/pull/734)

## rustfmt

### 17. Format only what changed

Ohm’s `cargo fmt` caches successful formatting results for workspace packages. It skips packages
whose sources, formatter and configuration still match. After an edit, it can check or format just
the affected module or target when it can verify the module graph. Otherwise, it formats the whole
crate. Set `OHM_INCREMENTAL_FMT=0` to disable the cache.

The cache checks the files rustfmt actually read, including configuration and formatter runtime
libraries. Source replacement, concurrent edits, shared files across editions or incomplete
traversal cause verification or a full pass. Explicit file arguments, verbose output and requests to
list changed files run rustfmt normally. Replacing a formatter with the same size and modification
time invalidates the result. Ohm writes snapshots through an exclusive temporary file and rejects
unsafe snapshot or lock files. A filesystem that preserves every recorded file attribute can still
hide an in-place edit.
[Cache and file identity](https://github.com/astral-experiments/ohm-rustfmt/pull/133) ·
[Traversal](https://github.com/astral-experiments/ohm-rustfmt/pull/134)

In an earlier Codex benchmark, a warm formatting check took 0.31 seconds with Ohm versus 11.91
seconds with stock Rust. After an edit, it took 0.50 versus 12.44 seconds. The first Ruff formatting
run took 8.94 versus 7.46 seconds, so filling the cache can cost time.

## Rust compiler

Ohm builds rustc on the development channel to enable experimental compiler options. It retains
stable Rust’s type checking defaults, including the stable borrow checker for function bodies.
[Compiler defaults](https://github.com/astral-experiments/ohm-rust/pull/771)

### 18. Run the compiler frontend in parallel

Cargo enables Rust’s experimental parallel frontend with up to eight threads. The frontend can parse
and analyze independent parts of a crate even when Cargo has no other crates ready. For incremental
debug checks on x86-64 Linux, Cargo uses one thread for small workspace crates identified from a
previous successful check. Explicit compiler flags take precedence. More threads can increase memory
use. Direct `rustc` invocations do not enable this default, and `-Zohm-defaults=no` disables Ohm’s
Cargo defaults. [Frontend threads](https://github.com/astral-experiments/ohm-cargo/pull/742) ·
[Small crates](https://github.com/astral-experiments/ohm-cargo/pull/771)

### 19. Compile codegen units in batches

Ohm sends later codegen units to LLVM in batches of up to two. This allows more compilation to
overlap while bounding the intermediate code waiting for LLVM. In an earlier development-commit
replay, batching improved ty by 7.6% and ripgrep by 2.0%, but slowed uv by 0.9%. CPU use rose for
all three, and ty’s peak memory rose 6.2%.
[Codegen batches](https://github.com/astral-experiments/ohm-rust/pull/742)

### 20. Reuse compiler work across incremental builds

Ohm keeps codegen units and generic instantiations in stable groups across edits. It tracks which
crates provide each generic instantiation and which functions refer to it, so a changed caller need
not invalidate unrelated units. At optimization level 1, incremental builds can use up to 512 units
and split large units into smaller stable groups. Splitting can increase object storage, cold-build
time and test runtime. Use `-Zohm-cgu-split-limit` to change the limit or
`-Zohm-split-large-cgus=no` to disable splitting. Retaining the query results that choose these
groups also uses disk space. Set `OHM_RETAIN_MONO_QUERY_VALUES=0` to disable retention.
[Partitioning](https://github.com/astral-experiments/ohm-rust/pull/775) ·
[Large units](https://github.com/astral-experiments/ohm-rust/pull/791)

When a dependency feature or package version changes Cargo’s metadata identifier, rustc can find a
completed compatible check for the same package and source path, validate the options, and recheck
each saved query’s dependencies. Queries that use the version or crate identity still depend on
their current values. Rustc can also refresh dependency hashes in otherwise unchanged library
metadata after validating the item data. Failed validation causes normal recomputation.
[Compatible checks](https://github.com/astral-experiments/ohm-rust/pull/781) ·
[Library metadata](https://github.com/astral-experiments/ohm-rust/pull/819)

Ohm tracks type and borrow checking more precisely. A field lookup depends on the selected field, a
method lookup on the selected item, and a trait lookup on the crates that can supply relevant
implementations. Adding an unrelated field, method or impl can therefore leave callers reusable.
Semantic predicates are tracked separately from source locations, which rustc consults when it needs
to report a diagnostic. Stable identities for imports, impls, signature lifetimes and generated
definitions further reduce invalidation after nearby edits.
[Fields](https://github.com/astral-experiments/ohm-rust/pull/801) ·
[Method and trait lookup](https://github.com/astral-experiments/ohm-rust/pull/800) ·
[Trait selection](https://github.com/astral-experiments/ohm-rust/pull/768)

For unchanged module files, rustc can restore parsed syntax after checking the contents, edition and
parsing context. It adjusts locations and attribute IDs, then expands macros and resolves names in
the current crate. Files that produced diagnostics or exceed the snapshot limit are reparsed.
Eligible large functions also keep separate lint, privacy and stability checks, at the cost of
additional dependency nodes.
[Parsed modules](https://github.com/astral-experiments/ohm-rust/pull/803) ·
[Function checks](https://github.com/astral-experiments/ohm-rust/pull/823)

For built-in x86-64 and AArch64 GNU Linux targets using LLVM without LTO, Ohm can reuse object code
for units that cannot read external assembly inputs, while recompiling units that can. On x86-64
Linux, LLVM can reuse an incremental native object when it verifies the LLVM input, optimizer state,
emission settings and stored object. For supported source moves, it updates runtime caller locations
and DWARF line records together. Ambiguous mappings, incompatible encodings or changed inputs fall
back to compilation. Some objects can be reused before optimization, while others qualify only
afterward. LLVM can also verify and patch an immediate returned constant in an otherwise unchanged
x86-64 object, or update a supported imported symbol reference. The optimizer may use a stable wider
bound when that preserves the program’s behavior. A failed lookup adds work, and objects that
qualify in only one version can lose a later reuse opportunity. Supported assembly is checked
explicitly. An earlier object can also survive a branch switch, which increases disk usage.
[Object reuse](https://github.com/astral-experiments/ohm-llvm/pull/90) ·
[Constant returns](https://github.com/astral-experiments/ohm-llvm/pull/86) ·
[Locations and verification](https://github.com/astral-experiments/ohm-rust/pull/820) ·
[Line tables](https://github.com/astral-experiments/ohm-llvm/pull/97)

These caches have real costs when empty or after eviction. In the Ohm 1.99.0-33 qualification
against 1.99.0-32, the combined object-cache changes cut instructions for edited Ruff and ty
rebuilds by 39.18% and 45.46%, while initial empty-cache builds used 4.00% and 5.05% more
instructions. The first edits after eviction also regressed by about 9–10%. Those results describe
that qualification SDK and workload, not a general speedup for the current release.
[Qualification](https://github.com/astral-experiments/ohm-rust/pull/407)

Rustc also reuses unchanged encoded metadata, including eligible source-written exported macros.
Generated macros or changed locations require fresh encoding. Pass `-Zohm-metadata-macro-reuse=no`
to disable that macro metadata reuse. If a saved query cache cannot be loaded, rustc discards its
matching dependency graph and recomputes it.

### 21. Reuse async code after it moves

Moving an async function can change debugger locations without changing the layout of its saved
state. Ohm tracks those separately so layout-dependent compiler work can remain reusable. By
default, debug information omits declaration locations for generated coroutine states. Pass
`-Zdebug-info-type-line-numbers=true` to restore them.
[Async locations](https://github.com/astral-experiments/ohm-rust/pull/719)

### 22. Reduce repeated compiler work

Ohm reduces work in compiler queries, metadata, macro expansion and LLVM. It builds dependency
indexes while decoding the graph, copies unchanged encoded query data into the next cache, records
frequently read dependencies without taking the same lock again, and reads generic exports through
compact indexes. It also shares source-line and span lookups, avoids repeated walks of type bounds,
and skips crates that cannot provide a relevant trait implementation. Some caches consume additional
memory or disk space. [Dependency graph](https://github.com/astral-experiments/ohm-rust/pull/798) ·
[Generic exports](https://github.com/astral-experiments/ohm-rust/pull/825) ·
[Macro spans](https://github.com/astral-experiments/ohm-rust/pull/817)

Large literal tables can be parsed and lowered directly into a single constant when their values and
target layout qualify. Rustc still checks the values, retains the ordinary path when an attribute or
macro needs the original tokens, and checks rows individually if representative checking reports an
error. This avoids constructing and borrow-checking thousands of temporary values.
[Literal tables](https://github.com/astral-experiments/ohm-rust/pull/805)

LLVM can share repeated function bodies and turn eligible strings of comparisons into a verified
table lookup at optimization level 1. The latter can increase work for names that previously matched
early. Ohm can merge identical functions before ThinLTO, but skips AMDGPU kernels and Mach-O units
with weak or link-once functions to preserve their linking behavior. Eligible test harnesses use a
smaller LLVM inlining budget unless the crate supplies its own setting.
[Shared functions](https://github.com/astral-experiments/ohm-llvm/pull/89) ·
[String lookup](https://github.com/astral-experiments/ohm-llvm/pull/91) ·
[ThinLTO](https://github.com/astral-experiments/ohm-rust/pull/720)

With `CARGO_UNSTABLE_OHM_FOCUSED_TESTS=true`, an exact `cargo test` filter can produce a runner for
just the selected test while retaining the other tests for dead-code analysis. This remains opt-in.
[Focused tests](https://github.com/astral-experiments/ohm-rust/pull/730)

### 23. Reduce allocator page-clearing work

On Linux, Ohm disables transparent huge pages in rustc’s mimalloc allocator by default. An earlier
Ruff profile found that clearing huge pages accounted for roughly 40% of sampled CPU time. The
`MIMALLOC_ALLOW_THP` environment override remains available.
[Allocator setting](https://github.com/astral-sh/ohm-rust/pull/191)

### 24. Avoid generating async bodies for metadata

During `cargo check`, rustc needs the layout of an async function’s saved state but usually does not
need the code that resumes or drops it. Ohm computes the layout first and generates those bodies
later when a build needs them. An earlier `codex-core` experiment reduced metadata from 23.43 to
11.34 MB, with a much smaller change in compilation time.
[Async metadata](https://github.com/astral-experiments/ohm-rust/pull/719)

### 25. Reuse compiler work generated by derive macros

A derive macro still runs and can observe its current source location. When its inputs and generated
methods remain unchanged, rustc anchors the generated definitions near source-written definitions
and can reuse their type and borrow checks. Moving or deleting the anchor can invalidate reuse. By
default, Ohm does not cache native derive or attribute macro expansions. Cargo’s macro trust policy
controls a separate cache of compiled macros shared across worktrees.
[Expansion anchors](https://github.com/astral-experiments/ohm-rust/pull/766)

For incremental builds at optimization level 1, rustc can group substantial derived methods by
receiver type and share one large derived `Clone` or `PartialEq` method per crate. This limits the
units affected by an edit, at the cost of less inlining across units. On x86-64 Linux, Ohm can also
split large registry helpers used by macros and optimize only units that directly import
`proc_macro`. That speeds later expansions while limiting cold-build work, and preserves overflow
checks and debug assertions.
[Derived methods](https://github.com/astral-experiments/ohm-rust/pull/775) ·
[Host code generation](https://github.com/astral-experiments/ohm-rust/pull/792) ·
[Helper selection](https://github.com/astral-experiments/ohm-cargo/pull/795)

To cache particular derive or attribute macro expansions, list their exported names in
`RUSTC_OHM_PURE_MACROS`, for example `ruff_macros::ViolationMetadata`. The list is empty by default
and applies to every source and version exporting those names. Rustc hashes the macro library and
reruns macros that request source text, track external inputs or expand nested expressions. This
opt-in can silently reuse stale results if a macro reads an untracked input, depends on another
dynamic library or has a side effect.
[Named macro expansions](https://github.com/astral-experiments/ohm-rust/pull/827)

With Ohm defaults enabled, `CARGO_UNSTABLE_OHM_OPTIMIZE_MACRO_DEPS=true` compiles eligible registry
libraries at optimization level 1 for host macros. It is off by default. A workspace macro must
declare the matching dependency with its `proc-macro` feature active, and profile overrides take
precedence. The first build does more work and can retain an extra copy for build scripts or the
application. In a Ohm 1.100.0-11 Ruff replay, the initial check used 9.93% more instructions, while
an edit and reversal together used 3.80% fewer.
[Macro dependencies](https://github.com/astral-experiments/ohm-cargo/pull/696)

## Clippy

### 26. Reuse Clippy results for unchanged modules

Ohm caches selected Clippy lint passes through rustc’s incremental query system. Editing a private
helper in one module can leave another module’s warnings reusable. Lints whose inputs cannot be
tracked still visit the whole crate. Changes to included Markdown and source text used to identify
macro output invalidate affected results.

Clippy keeps its ordinary whole-crate traversal for automatic fixes and JSON diagnostics, where
suggestion order matters. It also preserves grouping in fixes such as rewriting
`Some(a & b).unwrap() == false` to `!(a & b)`.
[Cached passes and fixes](https://github.com/astral-experiments/ohm-rust-clippy/pull/135) ·
[Avoiding unnecessary analysis](https://github.com/astral-experiments/ohm-rust-clippy/pull/136)

An earlier three-edit Ruff experiment reduced average Clippy time from 40.55 to 38.85 seconds. A
direct Clippy-driver benchmark on a small crate increased from 52.99 to 60.92 milliseconds.

### 27. Preserve dependency reuse during Clippy

Clippy compiles workspace packages through its wrapper but uses rustc for ordinary dependencies. Ohm
reuses compatible dependency check and build results when switching between rustc and Clippy, while
still running Clippy on workspace code. It caches compiler capability checks, keeps a verified
resolution for each wrapper and avoids repeated hashing of an unchanged driver executable. Clippy
tracks private metadata and alias definitions used by configured lints, so edits can invalidate
warnings resolved through re-exports. For example, a configured ban on a private type still applies
when the client sees only a public alias.
[Clippy reuse](https://github.com/astral-experiments/ohm-cargo/pull/754) ·
[Driver checks](https://github.com/astral-experiments/ohm-cargo/pull/814) ·
[Private metadata](https://github.com/astral-experiments/ohm-rust-clippy/pull/138)

In an earlier Codex replay, Clippy fell from 124.56 to 56.99 seconds. A separate experiment that
also sped up registry manifest parsing used 65.63% fewer instructions for an alternating uv
check–Clippy cycle and 56.78% fewer for Clippy after a `uvx` edit.
[Measurement](https://github.com/astral-experiments/ohm-cargo/pull/476)

## Documentation tests

### 28. Cache inline doctests

Ohm enables doctest caching by default for eligible host tests of Rust 2024 libraries. It caches
supported inline examples and compiled objects. It still runs each selected test and links again to
pick up native archive changes. Editing an example or included Markdown invalidates the cache.
`compile_fail` examples, custom rustdoc flags, unsupported arguments, custom rustdoc or a target
runner use ordinary rustdoc. Pass `-Zohm-cached-doctests=no` to disable the cache.

Cargo defaults to the `audited` procedural-macro trust policy. If an example can use a macro outside
the trusted registry cache, Cargo reruns rustdoc. `CARGO_UNSTABLE_OHM_PROC_MACRO_TRUST=all` also
permits eligible workspace macros, but use it only when you trust the macros and their helpers to
track every input. An untracked file or environment change can otherwise leave an invalid cached
result. A workspace build script in the macro’s dependency chain, a nonmember path dependency or a
locally patched registry helper still requires rustdoc. Pass `-Zohm-proc-macro-trust=audited` to
restore the default for one command.

Cargo verifies the package path, build-script environment, module lookup, macro resolution and test
selection before reuse. An unsupported input or missing evidence causes a normal rustdoc run.
[Cached doctests](https://github.com/astral-experiments/ohm-cargo/pull/784)

The −15 Ruff benchmark opted into `all`. Warm doctests took 1.90 seconds with Ohm versus 16.31
seconds with stock Rust. Both passed 207 examples and ignored nine.
[Benchmark](https://github.com/astral-experiments/ohm/pull/512)
