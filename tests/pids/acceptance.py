#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run on a disposable TEST VM/device with an empty delegated cgroup.
No mounts or root hierarchy writes. Worker binaries must be trusted/local.
Tests never create more than two manager children and two held tasks.
"""
import argparse
import errno
import os
import pathlib
import secrets
import select
import subprocess
import time
import sys

def write(group, name, value):
    (group/name).write_text(str(value), encoding="ascii")

def read(group, name):
    return (group/name).read_text(encoding="ascii").strip()

def current(group):
    return int(read(group, "pids.current"))

def assert_eq(got, want, label):
    if got != want:
        raise AssertionError(f"{label}: got {got!r}, expected {want!r}")

def count(group, want, label):
    # Exiting tasks can briefly lag waitpid/pthread_join.
    end = time.monotonic() + 3
    while time.monotonic() < end:
        got = current(group)
        if got == want:
            return
        time.sleep(0.02)
    assert_eq(current(group), want, label)

def event(group):
    try:
        return int(dict(line.split() for line in read(group, "pids.events").splitlines())["max"])
    except FileNotFoundError:
        raise AssertionError("pids.events absent; incomplete controller")

class Worker:
    def __init__(self, binary):
        self.proc = subprocess.Popen([str(binary)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True,
                                     bufsize=1)
        try:
            assert_eq(self.receive(), "ready", "worker ready")
        except Exception:
            self.close()
            raise

    def send(self, cmd):
        self.proc.stdin.write(cmd+"\n")
        self.proc.stdin.flush()

    def receive(self):
        if not select.select([self.proc.stdout], [], [], 8)[0]:
            raise TimeoutError("worker response")
        value = self.proc.stdout.readline().strip()
        if not value:
            raise RuntimeError("worker terminated")
        return value

    def request(self, cmd, rc=0):
        self.send(cmd)
        assert_eq(int(self.receive()), rc, cmd)

    def move(self, group):
        write(group, "cgroup.procs", self.proc.pid)
        members = read(group, "cgroup.procs").split()
        if str(self.proc.pid) not in members:
            raise AssertionError(f"worker {self.proc.pid} not in {group}")

    def close(self):
        # EOF releases held child/thread. If worker is hung, terminate ONLY
        # that worker; its fork child closes inherited writer and sees EOF.
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=8)
        if self.proc.stdout:
            self.proc.stdout.close()

def verify_cgroup(parent):
    fstype = subprocess.check_output(["stat", "-f", "-c", "%t", str(parent)], text=True).strip()
    if fstype not in {"27e0eb", "63677270"}:
        raise RuntimeError("not cgroupfs/cgroup2fs")
    if read(parent, "cgroup.procs"):
        raise RuntimeError("delegated parent not empty")
    if not (parent/"pids.current").is_file():
        raise RuntimeError("pids controller missing")
    assert_eq(current(parent), 0, "disposable parent must have no tasks")
    if fstype == "63677270":
        if "pids" not in read(parent, "cgroup.subtree_control").split():
            raise RuntimeError("pids not pre-enabled in delegated parent's subtree_control")
    return fstype == "63677270"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delegated_parent", type=pathlib.Path)
    parser.add_argument("worker_binary", type=pathlib.Path)
    parser.add_argument("--disposable", action="store_true",
                        help="confirm expressly delegated, empty test hierarchy")
    args = parser.parse_args()
    if not args.disposable:
        parser.error("--disposable is required")
    parent = args.delegated_parent.resolve(strict=True)
    binary = args.worker_binary.resolve(strict=True)
    v2 = verify_cgroup(parent)
    if parent == pathlib.Path("/sys/fs/cgroup"):
        raise RuntimeError("do not use a hierarchy root")
    top = parent/("pids-accept-"+secrets.token_hex(5))
    a, b = top/"a", top/"b"
    made, workers = [], []
    try:
        top.mkdir()
        made.append(top)
        if v2:
            write(top, "cgroup.subtree_control", "+pids")
        for g in (a,b):
            g.mkdir()
            made.append(g)
        # Fresh cgroups start unlimited and uncharged.
        for g in (top,a,b):
            assert_eq(read(g, "pids.max"), "max", "fresh default cap")
            count(g, 0, "fresh default count")
        for invalid in ("-1", "not-number"):
            try:
                write(a, "pids.max", invalid)
            except OSError as exc:
                assert_eq(exc.errno, errno.EINVAL, "invalid pids.max")
            else:
                raise AssertionError(f"accepted invalid pids.max {invalid!r}")
            assert_eq(read(a, "pids.max"), "max", "invalid write preserved cap")
        # Empty parent; no host/root tasks are ever moved.
        write(top, "pids.max", 4)
        write(a, "pids.max", 2)
        write(b, "pids.max", 2)
        assert_eq(read(a, "pids.max"), "2", "limit readback")
        write(b, "pids.max", "max")
        assert_eq(read(b, "pids.max"), "max", "unlimited readback")
        w1, w2 = Worker(binary), None
        workers.append(w1)
        # Kernel permits a cap of zero; organization still allows moving
        # the existing worker there, but all new task creation must fail.
        write(a, "pids.max", 0)
        w1.move(a)
        count(a, 1, "authorized move to cap zero")
        w1.request("F", errno.EAGAIN)
        w1.request("T", errno.EAGAIN)
        count(a, 1, "zero-limit rollback")
        write(a, "pids.max", 2)
        count(a, 1, "fork base")
        count(top, 1, "hierarchical base")
        w1.request("f")
        count(a, 2, "fork charged")
        count(top, 2, "fork ancestor charged")
        w1.request("r")
        count(a, 1, "fork released")
        count(top, 1, "fork ancestor released")
        w1.request("t")
        count(a, 2, "thread charged")
        count(top, 2, "thread ancestor charged")
        w1.request("r")
        count(a, 1, "thread released")

        # Failed fork + pthread creation at a leaf limit, no leaked charge.
        write(a, "pids.max", 1)
        before = event(a)
        w1.request("F", errno.EAGAIN)
        w1.request("T", errno.EAGAIN)
        count(a, 1, "leaf rejection rollback")
        count(top, 1, "ancestor unaffected")
        if event(a) <= before:
            raise AssertionError("failed forks did not increment max event")
        print("PASS leaf fork/thread limits and uncharge")

        w2 = Worker(binary)
        workers.append(w2)
        w2.move(b)
        write(a, "pids.max", "max")
        write(top, "pids.max", 2)
        e0 = event(top) + event(a) + event(b)
        w1.request("F", errno.EAGAIN)
        w2.request("T", errno.EAGAIN)
        count(top, 2, "ancestor rollback")
        count(a, 1, "ancestor rejection rollback a")
        count(b, 1, "ancestor rejection rollback b")
        if event(top)+event(a)+event(b) <= e0:
            raise AssertionError("ancestor failed forks did not increment max event")
        print("PASS ancestor rejection and charge rollback")

        # Finite two-worker contention for one hierarchical slot.
        write(top, "pids.max", 3)
        for _ in range(12):
            for w in workers:
                w.send("f")
            rc = [int(w.receive()) for w in workers]
            assert_eq(sorted(rc), [0,errno.EAGAIN], "bounded sibling contention")
            count(top, 3, "single shared remaining slot")
            for w in workers:
                w.request("r")
            count(top, 2, "post-contest uncharge")
        print("PASS 12 bounded concurrent contests")

        # Organizational operations are deliberately not denied by the limit:
        # pids allows lowering below usage and authorized process migration.
        write(a, "pids.max", 1)
        w2.move(a)
        count(a, 2, "authorized over-limit migration")
        w1.request("F", errno.EAGAIN)
        count(a, 2, "over-limit fork rollback")
        w2.move(b)
        count(a, 1, "move out")
        w1.request("F", errno.EAGAIN)
        write(a, "pids.max", 3)
        w1.request("f")
        count(a, 2, "new child")
        write(a, "pids.max", 1)
        count(a, 2, "lower cap below current")
        w1.request("r")
        count(a, 1, "reap after cap lowered")
        w1.request("F", errno.EAGAIN)
        write(a, "pids.max", "max")
        w1.request("F")
        count(top, 2, "cap lifted")
        print("PASS migration/lowering/unlimited semantics")

        # EOF-driven worker teardown releases its held child and own charge
        # without explicitly migrating or releasing first.
        w2.request("f")
        count(top, 3, "held child before teardown")
        w2.close()
        workers.remove(w2)
        count(b, 0, "after worker EOF teardown")
        count(top, 1, "ancestor after child and worker exit")
        print("PASS teardown/uncharge on worker termination")
    finally:
        for w in reversed(workers):
            w.close()
        # Do not invoke cgroup.kill or remove other cgroups. Only our empty
        # explicitly-created directories. Report a cleanup failure.
        for g in reversed(made):
            count(g, 0, "cleanup empty")
            g.rmdir()
    print(f"PASS native bounded pids acceptance ({'v2' if v2 else 'v1'})")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
