#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# This runs as PID 1 only inside the memory-only test guest.
PATH=/bin
export PATH
set -eu
die() { echo "PIDS_VM_FAIL: $*"; exit 1; }
stop() { x=$?; trap - EXIT; [ "$x" -eq 0 ] || echo "PIDS_VM_FAIL: exit=$x"; sync; poweroff -f; while :; do sleep 5; done; }
[ "$$" -eq 1 ] || die "guest PID1 only"
trap stop EXIT
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
read -r cmdline </proc/cmdline
case " $cmdline " in
  *" test_pids_v1 "*) mode=v1 ;;
  *" test_pids_v2 "*) mode=v2 ;;
  *) die "missing mode" ;;
esac
echo "PIDS_VM_START $mode $(uname -r)"
zcat /proc/config.gz | grep -qx CONFIG_CGROUP_PIDS_K60_KABI=y || die "sidecar config not enabled"
R=/cg
mkdir "$R"
if [ "$mode" = v1 ]; then
    mount -t cgroup -o pids pids "$R"
else
    mount -t cgroup2 none "$R"
    grep -w pids "$R/cgroup.controllers" || die "pids not registered"
    echo +pids >"$R/cgroup.subtree_control"
fi
P=$R/p
A=$P/a
B=$P/b
mkdir "$P"
if [ "$mode" = v2 ]; then echo +pids >"$P/cgroup.subtree_control"; fi
mkdir "$A" "$B"
echo 3 >"$P/pids.max"
echo 2 >"$A/pids.max"
echo 2 >"$B/pids.max"
expect_count() {
    read -r actual <"$1/pids.current"
    [ "$actual" -eq "$2" ] || die "count $1 expected=$2 actual=$actual"
}
await_count() {
    for i in 1 2 3 4 5 6 7 8 9 10; do
        read -r actual <"$1/pids.current"
        [ "$actual" -eq "$2" ] && return
        sleep .1
    done
    die "count $1 expected=$2 actual=$actual"
}
expect() { [ "$1" = "$2" ] || die "expected $2 got $1: $3"; }

mkfifo /cmd1 /resp1 /cmd2 /resp2
exec 3<>/cmd1 4<>/resp1 5<>/cmd2 6<>/resp2
sh -c 'echo "$$" >"$1/cgroup.procs"; exec /pids-worker' -- "$A" <&3 >&4 &
a=$!
sh -c 'echo "$$" >"$1/cgroup.procs"; exec /pids-worker' -- "$B" <&5 >&6 &
b=$!
read -r -t 8 ra <&4; expect "$ra" ready A
read -r -t 8 rb <&6; expect "$rb" ready B
expect_count "$A" 1; expect_count "$B" 1; expect_count "$P" 2
cmdA() { printf '%s\n' "$1" >&3; read -r -t 8 rc <&4; expect "$rc" "$2" "A $1"; }
cmdB() { printf '%s\n' "$1" >&5; read -r -t 8 rc <&6; expect "$rc" "$2" "B $1"; }

cmdA f 0
expect_count "$A" 2; expect_count "$P" 3
cmdB F 11
expect_count "$B" 1; expect_count "$P" 3
read -r key events <"$B/pids.events"
expect "$key" max B-events-key
[ "$events" -gt 0 ] || die "parent reject not counted at B"
cmdA r 0
await_count "$A" 1; await_count "$P" 2
cmdA t 0
expect_count "$A" 2; expect_count "$P" 3
cmdB T 11
expect_count "$B" 1
cmdA r 0
await_count "$P" 2
echo "PIDS_VM_CASE $mode fork-thread-parent-events PASS"

echo 1 >"$A/pids.max"
for modecmd in F T F T; do cmdA "$modecmd" 11; expect_count "$A" 1; expect_count "$P" 2; done
echo "$b" >"$A/cgroup.procs"
expect_count "$A" 2; expect_count "$B" 0; expect_count "$P" 2
cmdA F 11
echo "$b" >"$B/cgroup.procs"
expect_count "$A" 1; expect_count "$B" 1; expect_count "$P" 2
echo 2 >"$A/pids.max"
echo "PIDS_VM_CASE $mode leaf-migration PASS"

for run in 1 2 3 4 5 6 7 8; do
    printf 'f\n' >&3
    printf 'f\n' >&5
    read -r -t 8 ra <&4
    read -r -t 8 rb <&6
    case "$ra:$rb" in
        0:11) expect_count "$A" 2; expect_count "$B" 1; expect_count "$P" 3; cmdA r 0 ;;
        11:0) expect_count "$A" 1; expect_count "$B" 2; expect_count "$P" 3; cmdB r 0 ;;
        *) die "competition rc A=$ra B=$rb" ;;
    esac
    await_count "$P" 2
done
echo "PIDS_VM_CASE $mode bounded-siblings-8 PASS"
printf 'q\n' >&3; wait "$a"
printf 'q\n' >&5; wait "$b"
await_count "$A" 0; await_count "$B" 0; await_count "$P" 0
rmdir "$A" "$B" "$P"
if [ "$mode" = v2 ] && [ -x /clone-into ]; then
    mkdir "$R/emptyparent"
    echo +pids >"$R/emptyparent/cgroup.subtree_control"
    expect_count "$R/emptyparent" 0
    /clone-into --disposable "$R/emptyparent" || die "clone3 destination probe"
    expect_count "$R/emptyparent" 0
    rmdir "$R/emptyparent"
fi
umount "$R"
echo "PIDS_VM_PASS $mode"
