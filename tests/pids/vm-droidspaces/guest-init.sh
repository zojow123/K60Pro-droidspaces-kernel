#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# MEMORY-ONLY QEMU virtual machine; never run on host or physical device.
PATH=/bin
export PATH
export DS_NO_PROXY=1
set -eu
die() { echo "DS_PIDS_VM_FAIL: $*"; exit 1; }
stop() {
    rc=$?
    trap - EXIT
    [ "$rc" -eq 0 ] || echo "DS_PIDS_VM_FAIL: exit=$rc"
    sync; poweroff -f
    while :; do sleep 5; done
}
[ "$$" = 1 ] || die "PID 1 guest only"
[ -f /pids-ds-vm-only ] || die "missing VM marker"
trap stop EXIT
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
read -r cmdline </proc/cmdline
case " $cmdline " in *" pids_ds_probe "*) ;; *) die "missing VM kernel command line marker";; esac
case " $cmdline " in
  *" test_pids_v1 "*) mode=v1;;
  *" test_pids_v2 "*) mode=v2;;
  *) die "missing mode";;
esac
echo "DS_PIDS_VM_START $mode"
zcat /proc/config.gz | grep -qx CONFIG_CGROUP_PIDS_K60_KABI=y || die "wrong experimental guest"
# No host mounts; all filesystem paths below belong solely to this VM.
if [ "$mode" = v2 ]; then
    mount -t cgroup2 none /sys/fs/cgroup
    root=/sys/fs/cgroup
    echo +pids >"$root/cgroup.subtree_control"
    mkdir "$root/droidspaces"
    echo +pids >"$root/droidspaces/cgroup.subtree_control"
    mkdir "$root/droidspaces/pids-test-harness"
else
    mkdir /cg
    mount -t cgroup -o pids pids /cg
    root=/cg
fi
# Actual immutable upstream binary. Kernel is deliberately too small to
# boot a container. Verify only actual CLI controller probe and explicit
# negative general-requirements result.
result=$(/droidspaces --json check)
echo "DS_CLI_CHECK $result"
echo "$result" | grep -Eq '"version"[[:space:]]*:[[:space:]]*"7\.1\.0"' || die "version"
echo "$result" | grep -Eq '"pids_limit"[[:space:]]*:[[:space:]]*1([,}])' || die "CLI did not detect pids"
echo "$result" | grep -Eq '"requirements_met"[[:space:]]*:[[:space:]]*0([,}])' || die "unexpected fixture requirements"
echo "DS_PIDS_CLI_PROBE_PASS $mode (NOT container start)"
/ds-pids-harness "$mode"
group=$root/droidspaces/pids-test-harness
read -r value <"$group/pids.max"
[ "$value" = 16 ] || die "source harness did not set real cap"
# Exactly one task moved: our bounded worker. No other fixture/host processes.
result=$(sh -c 'echo "$$" >"$1/cgroup.procs"; exec /pids-worker g' -- "$group")
echo "$result"
echo "$result" | grep -qx '{"spawned":15,"errno":11}' || die "bounded fork cap failed"
read -r key events <"$group/pids.events"
[ "$key" = max ] && [ "$events" -gt 0 ] || die "missing failure event"
read -r count <"$group/pids.current"
[ "$count" = 0 ] || die "charge leak"
rmdir "$group" "$root/droidspaces"
umount "$root"
# Source function must clear unavailable cap instead of reporting success.
/ds-pids-harness missing
echo "DS_PIDS_VM_PASS $mode"
