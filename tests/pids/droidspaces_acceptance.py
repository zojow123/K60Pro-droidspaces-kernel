#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only preflight plus bounded subprocess probe on a disposable test container.
Never starts/stops containers, edits settings, mounts filesystems, or changes limits.
"""
import argparse
import errno
import json
import pathlib
import re
import subprocess
import sys
import time

def run(*argv):
    return subprocess.check_output(argv, text=True, timeout=45).strip()

def unescape_mount(s):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), s)

def find_pids_cgroup(pid, name, mountinfo, cgroup):
    # Controller membership, not a guessed root. Android may have either
    # legacy pids hierarchy (including combined controllers) or unified v2.
    v1 = []
    v2 = []
    for line in cgroup.splitlines():
        ident, ctrls, rel = line.split(":", 2)
        if "pids" in ctrls.split(","):
            v1.append(rel)
        elif ident == "0" and not ctrls:
            v2.append(rel)
    membership = v1 or v2
    version = 1 if v1 else 2
    if len(membership) != 1:
        raise RuntimeError(f"missing/ambiguous pids membership for init {pid}")
    path = pathlib.PurePosixPath(membership[0])
    if not path.is_absolute() or ".." in path.parts:
        raise RuntimeError("unexpected cgroup membership")
    # Allow init in a descendant, e.g. /init.scope. Include exactly the
    # container root that carries the limit, never a host parent's cap.
    parts = path.parts
    matching = [i for i in range(len(parts)-1)
                if parts[i:i+2] == ("droidspaces",name)]
    if len(matching) != 1:
        raise RuntimeError(f"PID {pid} is not in expected named container subtree")
    target = pathlib.PurePosixPath(*parts[:matching[0]+2])
    candidates = set()
    for line in mountinfo.splitlines():
        first, sep, rest = line.partition(" - ")
        if not sep:
            continue
        f, r = first.split(), rest.split()
        if len(f) < 5 or len(r) < 3:
            continue
        if version == 1 and (r[0] != "cgroup" or "pids" not in r[2].split(",")):
            continue
        if version == 2 and r[0] != "cgroup2":
            continue
        root = pathlib.PurePosixPath(unescape_mount(f[3]))
        try:
            relative = target.relative_to(root)
        except ValueError:
            continue
        candidate = pathlib.Path(unescape_mount(f[4]))/relative
        if (candidate/"pids.max").is_file() and (candidate/"pids.current").is_file():
            candidates.add(candidate.resolve())
    if len(candidates) != 1:
        raise RuntimeError(f"missing/ambiguous pids.max on mapped container root: {candidates}")
    return version, candidates.pop()

def read_int(path):
    return int(path.read_text(encoding="ascii").strip())

def event(group):
    return int(dict(line.split() for line in (group/"pids.events").read_text(
        encoding="ascii").splitlines())["max"])

def aggregate_events(group):
    # This may be a v1 hierarchy or native v2 implementation with local
    # events. Include descendants (bounded count, no writes).
    groups = [group]
    for p in group.rglob("pids.events"):
        if p.parent != group:
            groups.append(p.parent)
        if len(groups) > 64:
            raise RuntimeError("test container has too many nested cgroups")
    return sum(event(g) for g in groups)

def preflight(check, info, expected):
    if check.get("version") != "7.1.0":
        raise RuntimeError("expected pinned Droidspaces v7.1.0")
    if check.get("pids_limit") != 1:
        raise RuntimeError("Droidspaces check lacks pids support; do NOT run workload")
    if type(info.get("pids_limit")) is not int or info["pids_limit"] != expected:
        raise RuntimeError("Droidspaces skipped/changed PIDs limit; stop test container")
    return True

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ds", required=True, type=pathlib.Path)
    p.add_argument("--name", required=True)
    p.add_argument("--limit", required=True, type=int, choices=range(16,25))
    p.add_argument("--guest-worker", required=True,
                   help="absolute in-container path of locally compiled trusted pids-worker")
    p.add_argument("--disposable", action="store_true")
    args = p.parse_args()
    if not args.disposable or not re.fullmatch(r"pids-test-[A-Za-z0-9_-]+",args.name):
        p.error("require explicitly disposable container named pids-test-...")
    if not re.fullmatch(r"/[-A-Za-z0-9_/.]+",args.guest_worker) or ".." in pathlib.PurePosixPath(args.guest_worker).parts:
        p.error("guest worker needs trusted absolute path without spaces")
    ds = str(args.ds.resolve(strict=True))
    name = args.name
    check = json.loads(run(ds, "--json", "check"))
    info = json.loads(run(ds, "--name", name, "--json", "info"))
    preflight(check, info, args.limit)
    pid = int(run(ds, "--name",name,"pid"))
    if pid <= 1:
        raise RuntimeError("invalid container init PID")
    proc = pathlib.Path("/proc")/str(pid)
    member_path = proc/"cgroup"
    membership = member_path.read_text()
    version, group = find_pids_cgroup(pid, name,
        pathlib.Path("/proc/self/mountinfo").read_text(), membership)
    if read_int(group/"pids.max") != args.limit:
        raise RuntimeError("kernel readback differs; do NOT run workload")
    base = read_int(group/"pids.current")
    if not 1 <= base <= args.limit-6:
        raise RuntimeError(f"test container has unsuitable baseline usage {base}")
    before = aggregate_events(group)
    print(f"Preflight PASS version={version} limit={args.limit} current={base}",flush=True)
    # Absolute command and no shell. The guest creates at most 32 children,
    # with a fixed alarm and automatic release of held children on exit.
    workload = subprocess.Popen([ds,"--name",name,"run","--",args.guest_worker,"g"],
                                stdout=subprocess.PIPE,text=True)
    peak = base
    equal_streak = over_streak = 0
    plateau = False
    event_peak = before
    deadline = time.monotonic() + 45
    try:
        while workload.poll() is None:
            observed = read_int(group/"pids.current")
            peak = max(peak, observed)
            equal_streak = equal_streak + 1 if observed == args.limit else 0
            over_streak = over_streak + 1 if observed > args.limit else 0
            # Native pids charging can briefly increment before a failed fork
            # rolls back. Require a stable plateau and reject a sustained
            # over-limit count, not a transient accounting observation.
            if equal_streak >= 5:
                plateau = True
                event_peak = max(event_peak, aggregate_events(group))
            if over_streak >= 5:
                raise RuntimeError("sustained pids.current above cap during bounded probe")
            if time.monotonic() >= deadline:
                raise TimeoutError("Droidspaces probe timed out")
            time.sleep(.02)
        out, _ = workload.communicate(timeout=3)
        if workload.returncode:
            raise RuntimeError(f"Droidspaces probe failed: {workload.returncode}")
    finally:
        if workload.poll() is None:
            workload.kill()
            workload.communicate(timeout=3)
    if not plateau:
        raise RuntimeError(f"probe never observed a stable plateau at configured cap {args.limit}, sampled peak={peak}")
    probe = json.loads(out)
    if not (type(probe.get("spawned")) is int and 1 <= probe["spawned"] <= args.limit-base
            and probe.get("errno") == errno.EAGAIN):
        raise RuntimeError(f"unexpected finite fork result: {probe}")
    # Linux 5.15 pids events may be local to the cgroup where fork fails;
    # do not require modern hierarchical event behavior.
    if max(event_peak, aggregate_events(group)) <= before:
        raise RuntimeError("no increase in pids.events max in container subtree")
    if membership != member_path.read_text() or int(run(ds,"--name",name,"pid")) != pid:
        raise RuntimeError("container membership/identity changed")
    if read_int(group/"pids.max") != args.limit:
        raise RuntimeError("kernel readback changed after workload")
    end = time.monotonic()+8
    while read_int(group/"pids.current") != base and time.monotonic() < end:
        time.sleep(.05)
    if read_int(group/"pids.current") != base:
        raise RuntimeError("task count failed to return to baseline")
    print(f"PASS Droidspaces --pids-limit v{version}; bounded forks={probe['spawned']}, EAGAIN, event and count match, sampled peak={peak}")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
