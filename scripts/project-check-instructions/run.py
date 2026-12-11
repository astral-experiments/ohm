"""Count rustc user instructions after pinned first-parent edits."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PROJECTS = json.loads((HERE / "projects.json").read_text())
CHECK = ["check", "--locked", "--offline"]
BUILD = ["build", "--locked", "--offline"]


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def command(argv, cwd, env, log):
    with log.open("w") as f:
        p = subprocess.run(argv, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)
    if p.returncode:
        print(log.read_text()[-4000:], flush=True)
        raise RuntimeError(f"{argv} failed ({p.returncode})")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def read_counts(output):
    units = []
    for line in output.read_text().splitlines():
        pid, name, kind, n, enabled, running = line.split("\t")
        assert int(n) > 0 and 0 < int(enabled) * .995 <= int(running) <= int(enabled)
        units.append(dict(pid=int(pid), name=name, kind=kind, instructions=int(n),
                          enabled=int(enabled), running=int(running)))
    return sorted(units, key=lambda v: (v["name"], v["kind"]))


def calibrate(tmp, out):
    for name in ("meter", "exercise"):
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-pthread", HERE / f"{name}.c", "-o", tmp / name], check=True)
    worker = tmp / "exercise"
    other = tmp / "excluded"
    shutil.copy2(worker, other)
    observations = []
    for rounds in (1, 10_000_001):
        receipt = out / f"calibration-{rounds}.tsv"
        subprocess.run([tmp / "meter", worker, receipt, worker, str(rounds), other], check=True)
        counts = sorted(u["instructions"] for u in read_counts(receipt))
        assert len(counts) == 2, counts
        observations.append(counts)
    # The child runs one two-instruction loop. The parent runs two across
    # its main and worker threads. A third image runs a loop and is excluded.
    for short, long, expected in zip(*observations, [20_000_000, 40_000_000], strict=True):
        assert abs(long - short - expected) <= expected * .005, observations


def link_or_copy(src, dest):
    try:
        os.link(src, dest)
    except OSError:
        shutil.copy2(src, dest)


def messages(cargo, src, env, log):
    with log.open("w") as err:
        text = subprocess.check_output([cargo, *CHECK, "--message-format=json"],
                                       cwd=src, env=env, stderr=err, text=True)
    rows = []
    for line in text.splitlines():
        event = json.loads(line)
        if event["reason"] == "compiler-message":
            rows.append(json.dumps(event, sort_keys=True))
    return sorted(rows)


def local_outputs(target, local):
    records = {}
    for pkgdir in (target / "debug/build").iterdir():
        if pkgdir.name not in local:
            continue
        for pattern in ("*/out/*.rmeta", "*/fingerprint/*.public-api-hash"):
            for path in pkgdir.glob(pattern):
                with path.open("rb") as f:
                    header = f.read(56)
                public = header[40:56].hex() if header.startswith(b"rust") else None
                records[path.relative_to(target).as_posix()] = dict(public=public, sha=sha(path))
    return records


def compare_fresh(cargo, src, env, out):
    target = Path(env["CARGO_TARGET_DIR"])
    saved = target.with_name("preserved-target")
    metadata = subprocess.check_output([cargo, "metadata", "--format-version=1", "--no-deps",
                                         "--locked", "--offline"], cwd=src, env=env)
    local = {p["name"] for p in json.loads(metadata)["packages"]}
    warm = local_outputs(target, local)
    warm_diagnostics = messages(cargo, src, env, out / "warm-diagnostics.log")
    target.rename(saved)
    try:
        # Registry artifacts carry no workspace state. Use the same paths
        # for both checks so file hashes include identical source locations.
        build = target / "debug/build"
        build.mkdir(parents=True)
        for package in (saved / "debug/build").iterdir():
            if package.name not in local and package.is_dir():
                shutil.copytree(package, build / package.name, symlinks=True)
        command([cargo, *CHECK], src, env, out / "fresh.log")
        fresh = local_outputs(target, local)
        diagnostics = messages(cargo, src, env, out / "fresh-diagnostics.log")
        assert sum(x["public"] is not None for x in fresh.values()) > 0
        assert fresh.keys() <= warm.keys(), fresh.keys() - warm.keys()
        # Look up the active units using the fresh output paths. The history
        # retains other files from builds using earlier dependency versions.
        records = {p: dict(warm=warm[p], fresh=v) for p, v in fresh.items()}
        save(out / "audit.json", dict(outputs=records, warm_diagnostics=warm_diagnostics,
                                      fresh_diagnostics=diagnostics))
    finally:
        shutil.rmtree(target)
        saved.rename(target)


def run(args, commits, role):
    fixed = args.scratch / "trial"
    fixed.mkdir()
    kit = fixed / "sdk"
    shutil.copytree(getattr(args, role), kit, symlinks=True, copy_function=link_or_copy)
    cargo = kit / "bin/cargo"
    cargo.unlink(missing_ok=True)
    cargo_src = getattr(args, role+"_cargo", None) or args.cargo
    shutil.copy2(cargo_src, cargo)
    rustc = kit / "bin/rustc"
    tool = fixed / "rustup/toolchains/ohm"
    tool.parent.mkdir(parents=True)
    tool.symlink_to(kit)
    env = dict(HOME=os.environ["HOME"], LANG="C.UTF-8",
               PATH=str(kit / "bin") + ":" + os.environ["PATH"],
               CARGO_HOME=os.getenv("CARGO_HOME", str(Path.home() / ".cargo")),
               CARGO_BUILD_JOBS=str(args.jobs), CARGO_TARGET_DIR=str(fixed / "target"),
               RUSTUP_HOME=str(fixed / "rustup"), RUSTUP_TOOLCHAIN="ohm")
    src = fixed / args.project
    subprocess.run(["git", "clone", "--quiet", "--no-checkout", args.source, src], check=True)
    out = args.output / role
    out.mkdir()
    driver, = (kit / "lib").glob("librustc_driver-*.so")
    used = dict(rustc=sha(rustc), driver=sha(driver), cargo=sha(cargo))
    if os.environ.get("RELEASE_LLVM") == "true":
        llvm, = (kit / "lib").glob("libLLVM.so.*")
        used["llvm"] = sha(llvm)
        assert used["llvm"] == (args.output / "release-llvm.sha256").read_text().split()[0]
    save(out / "sdk.json", used)
    if args.window in ("from-tip", "preceding-tip"):
        # Check the tip, then go back 20 commits and replay the same history.
        # Leave all artifacts in this checkout as Cargo wrote them.
        git(src, "checkout", "--quiet", "--detach", commits[-1])
        if not args.offline:
            command([cargo, "fetch", "--locked", "--target", "x86_64-unknown-linux-gnu"],
                    src, env, out / "tip-fetch.log")
        command([args.scratch / "meter", rustc, out / "tip.tsv", cargo, *CHECK],
                src, env, out / "tip.log")
        assert read_counts(out / "tip.tsv")
        save(out / "tip.json", {"commit": commits[-1], "lock": sha(src / "Cargo.lock")})
    if args.window == "shared":
        # A second checkout has already built the registry dependencies.
        # Give the measured checkout a fresh private target and keep both
        # dependency trust opt-ins off. Neither checkout edits the workload.
        env["CARGO_BUILD_BUILD_DIR"] = str(fixed / "build")
        other = fixed / "other"
        subprocess.run(["git", "clone", "--quiet", "--no-checkout", args.source, other], check=True)
        git(other, "checkout", "--quiet", "--detach", commits[4])
        other_env = dict(env, CARGO_TARGET_DIR=str(fixed / "other-target"))
        if not args.offline:
            command([cargo, "fetch", "--locked", "--target", "x86_64-unknown-linux-gnu"],
                    other, other_env, out / "other-fetch.log")
        command([cargo, *CHECK], other, other_env, out / "other.log")
        assert not Path(env["CARGO_TARGET_DIR"]).exists()
        save(out / "other.json", {"commit": commits[4], "lock": sha(other / "Cargo.lock")})
    rows = []
    previous_lock = None
    for i, commit in enumerate(commits):
        folder = out / str(i)
        folder.mkdir()
        git(src, "checkout", "--quiet", "--detach", commit)
        tree = git(src, "rev-parse", "HEAD^{tree}").decode().strip()
        data = tree.encode() if i == 0 else git(src, "diff", "--no-renames", "--binary", commits[i-1], commit)
        lock = sha(src / "Cargo.lock")
        if lock != previous_lock and not args.offline:
            command([cargo, "fetch", "--locked", "--target", "x86_64-unknown-linux-gnu"],
                    src, env, folder / "fetch.log")
        previous_lock = lock
        receipt = folder / ("units.tsv" if i else "prime.tsv")
        log = folder / ("check.log" if i else "prime.log")
        build = (not i and args.window in ("post-build", "to-check")) or (
            i == 1 and args.window == "to-build"
        )
        invocation = BUILD if build else CHECK
        command([args.scratch / "meter", rustc, receipt, cargo, *invocation], src, env, log)
        units = read_counts(receipt)
        if i == 0:
            assert units
            units = []
        noop = folder / "noop.tsv"
        command([args.scratch / "meter", rustc, noop, cargo, *invocation],
                src, env, folder / "noop.log")
        assert not read_counts(noop), (i, "unexpected recompilation")
        if args.audit and not build:
            compare_fresh(cargo, src, env, folder)
        total = sum(x["instructions"] for x in units)
        title = git(src, "log", "-1", "--format=%s", commit).decode().strip()
        rows.append(dict(commit=commit, tree=tree, lock=lock, title=title, diff=hashlib.sha256(data).hexdigest(),
                         total=total, units=units))
        print(role, i, commit[:8], len(units), total, flush=True)
        save(out / "results.json", rows)
    shutil.rmtree(fixed)
    return dict(total=sum(row["total"] for row in rows),
                invocations=sum(len(row["units"]) for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", choices=["recent", "edit", "preceding", "shared", "revisit",
                                            "from-tip", "moves", "preceding-tip", "detour", "next",
                                            "post-build", "to-build", "to-check"],
                        default="recent")
    parser.add_argument("--project", choices=PROJECTS.keys(), required=True)
    for arg in ("source", "control", "candidate", "cargo", "candidate-cargo", "current-cargo", "intermediate-cargo", "second-cargo", "scratch", "output"):
        parser.add_argument("--" + arg, type=lambda p: Path(p).resolve(), required=not arg.endswith("-cargo"))
    parser.add_argument("--first", choices=["control", "candidate"], required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--release", type=Path)
    parser.add_argument("--current", type=Path)
    parser.add_argument("--intermediate", type=Path)
    parser.add_argument("--second", type=Path)
    parser.add_argument("--pair", type=int)
    parser.add_argument("--audit-role", choices=["control", "candidate"], default="candidate")
    args = parser.parse_args()
    if args.project == "uv" and args.window not in ("edit", "recent"):
        # Match the public mixed-stage release check at this revision.
        args.jobs = 8
        CHECK[1:1] = BUILD[1:1] = ["-p", "uv", "--lib"]
    args.output.mkdir(exist_ok=True, parents=True)
    args.scratch.mkdir(exist_ok=True, parents=True)
    assert not any(args.scratch.iterdir()), "expected an empty scratch directory"
    calibrate(args.scratch, args.output)
    spec = PROJECTS[args.project]
    seed, tip = spec["seed"], spec["tip"]
    if args.window in ("preceding", "preceding-tip"):
        seed, tip = spec["earlier_seed"], seed
    if args.window == "moves":
        assert args.project == "serc"
        seed, tip = spec["moves_seed"], spec["moves_tip"]
    if args.window == "next":
        assert args.project == "ripgrep"
        seed, tip = spec["next_seed"], spec["next_tip"]
    if args.window == "edit":
        commits = [spec["edit_seed"], spec["edit_tip"]]
        assert git(args.source, "rev-parse", commits[1] + "^1").decode().strip() == commits[0]
    elif args.window in ("to-build", "to-check"):
        assert not args.audit
        commits = [tip, tip]
    else:
        if args.project == "uv":
            assert args.window == "recent"
            seed, tip = spec["recent_seed"], spec["recent_tip"]
        commits = git(args.source, "rev-list", "--first-parent", "--max-count=21", tip).decode().splitlines()[::-1]
        assert len(commits) == 21 and commits[0] == seed and commits[-1] == tip
    if args.window == "detour":
        # Visit a distant revision, then resume editing the original branch.
        # At the second check the older canonical session is likely closer.
        commits = [seed, tip, *commits[1:-1]]
    if args.window == "revisit":
        # Start with the same seed and three real edits. Return twice across
        # the dependency and source change with the whole target dir intact.
        assert args.project == "serc" and commits[3] == "62aa5649bb530ae479c3c3c6e82a8c943247ecd0"
        commits = commits[:4] + commits[2:4] * 2
    cpu = re.search(r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.M)[1]
    summary = dict(project=args.project, window=args.window, repo=spec["repo"], cpu=cpu, kernel=platform.release(), jobs=args.jobs, commits=commits,
                   command=["cargo", *(BUILD if args.window == "to-build" else CHECK)], first=args.first,
                   boot=sha(Path("/proc/sys/kernel/random/boot_id")))
    roles = [args.first, "candidate" if args.first == "control" else "control"]
    if args.pair is not None:
        # Rotating the initial positions and reversing each adjacent pair
        # means each two-way comparison runs each arm first three times.
        roles = [r for r in ("release","control","current","intermediate","second","candidate")
                 if getattr(args,r)]
        offset = (args.pair-1)//2
        roles = roles[offset:] + roles[:offset]
        if args.pair % 2 == 0:
            roles.reverse()
        summary["first"] = next(r for r in roles if r in ("control","candidate"))
        summary["order"] = roles
    if args.audit:
        roles = [args.audit_role]
    if args.probe:
        roles = ["candidate"]
    summary["order"] = roles
    for role in roles:
        summary[role] = run(args, commits, role)
        # A completed native build can satisfy an unedited check in full.
        assert summary[role]["total"] > 0 or args.window == "to-check"
    if args.audit:
        save(args.output / "audit-summary.json", summary)
        return
    if args.probe:
        save(args.output / "probe-summary.json", summary)
        return
    summary["reduction_pct"] = (
        100 * (1 - summary["candidate"]["total"] / summary["control"]["total"])
        if summary["control"]["total"] else None
    )
    print(summary["reduction_pct"], flush=True)
    save(args.output / "summary.json", summary)


if __name__ == "__main__":
    main()
