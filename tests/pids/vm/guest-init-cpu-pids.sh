#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# This runs only in the independent, memory-only ARM64 guest.
set -eu
PATH=/bin
export PATH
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
echo "PIDS_VM_START $mode CPU-PIDs"
zcat /proc/config.gz | grep -qx CONFIG_CGROUP_PIDS_K60_KABI=y || die "not sidecar config"
zcat /proc/config.gz | grep -qx CONFIG_CFS_BANDWIDTH=y || die "CFS bandwidth missing"
R=/cg
P=$R/p
L=$P/leaf
mkdir "$R"
if [ "$mode" = v1 ]; then
    mount -t cgroup -o cpu,pids cpu,pids "$R"
else
    mount -t cgroup2 none "$R"
    grep -w cpu "$R/cgroup.controllers" || die "cpu not registered"
    grep -w pids "$R/cgroup.controllers" || die "pids not registered"
    echo '+cpu +pids' >"$R/cgroup.subtree_control"
fi
mkdir "$P"
if [ "$mode" = v2 ]; then echo '+cpu +pids' >"$P/cgroup.subtree_control"; fi
mkdir "$L"
echo 1 >"$P/pids.max"
echo 1 >"$L/pids.max"
quota_set() {
    group=$1
    quota=$2
    if [ "$mode" = v1 ]; then
        echo 100000 >"$group/cpu.cfs_period_us"
        echo "$quota" >"$group/cpu.cfs_quota_us"
        read -r period <"$group/cpu.cfs_period_us"
        read -r readq <"$group/cpu.cfs_quota_us"
    else
        echo "$quota 100000" >"$group/cpu.max"
        read -r readq period <"$group/cpu.max"
    fi
    read -r pids <"$group/pids.max"
    [ "$readq" = "$quota" ] && [ "$period" = 100000 ] && [ "$pids" = 1 ] || die "quota/pids readback $group"
    echo "PIDS_VM_CPU_READBACK $mode group=$group quota=$readq period=$period pids=$pids"
}
throttled() {
    while read -r stat_name stat_value; do
        if [ "$stat_name" = nr_throttled ]; then
            printf '%s\n' "$stat_value"
            return 0
        fi
    done <"$1/cpu.stat"
    return 1
}
count0() {
    for attempt in 1 2 3 4 5 6 7 8 9 10; do
        read -r count <"$1/pids.current"
        [ "$count" = 0 ] && return 0
        sleep .1
    done
    die "pids count did not return to zero: $1"
}
quota_set "$P" 50000
quota_set "$L" 25000
before=$(throttled "$L") || die "no nr_throttled"
read -r key eventsbefore <"$L/pids.events"
[ "$key" = max ] || die "pids.events key"
sh -c 'echo "$$" >"$1/cgroup.procs"; exec /pids-worker' -- "$L" || die "bounded worker failed"
after=$(throttled "$L") || die "no nr_throttled"
read -r key eventsafter <"$L/pids.events"
[ "$after" -gt "$before" ] || die "CPU quota not throttled"
[ "$eventsafter" -gt "$eventsbefore" ] || die "pids.events did not rise"
echo "PIDS_VM_CPU_DELTA $mode nr_throttled=$before->$after pids.events=$eventsbefore->$eventsafter"
count0 "$L"
count0 "$P"
rmdir "$L" "$P"
umount "$R"
echo "PIDS_VM_PASS $mode"
