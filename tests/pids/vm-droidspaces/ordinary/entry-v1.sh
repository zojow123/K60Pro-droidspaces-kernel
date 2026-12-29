#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Disposable RAM-only guest, NOT a physical device or host.
PATH=/bin
export PATH DS_NO_PROXY=1
set -eu
name=pids-test-ordinary
cg=/cg/droidspaces/$name
attempted=0
die() { echo "DS_ORDINARY_FAIL: $*"; exit 1; }
cleanup() {
    rc=$?
    trap - EXIT
    if [ "$attempted" = 1 ]; then
        /droidspaces --name="$name" stop || true
    fi
    [ "$rc" -eq 0 ] || echo "DS_ORDINARY_FAIL: exit=$rc"
    sync; poweroff -f
    while :; do sleep 5; done
}
[ "$$" = 1 ] && [ -f /pids-ordinary-vm-only ] || die "guest PID1 only"
trap cleanup EXIT
mount -t proc proc /proc
read -r cmdline </proc/cmdline
case " $cmdline " in *" pids_ordinary_vm "*) ;; *) die "missing VM marker";; esac
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts
mount -t devpts devpts /dev/pts
mkdir /cg
mount -t cgroup -o pids pids /cg
[ ! -e /system/build.prop ] && [ ! -e /system/bin/app_process ] || die "not ordinary Linux"
echo "DS_ORDINARY_VM_START"
zcat /proc/config.gz | grep -qx CONFIG_CGROUP_PIDS_K60_KABI=y || die "not the PIDS sidecar guest"
zcat /proc/config.gz | grep -qx CONFIG_SECCOMP_FILTER=y || die "seccomp filter not built"
result=$(/droidspaces --json check)
echo "DS_ORDINARY_CHECK $result"
echo "$result" | grep -Eq '"version"[[:space:]]*:[[:space:]]*"7\.1\.0"' || die "CLI version"
echo "$result" | grep -Eq '"pids_limit"[[:space:]]*:[[:space:]]*1([,}])' || die "CLI pids probe"
echo "$result" | grep -Eq '"requirements_met"[[:space:]]*:[[:space:]]*1([,}])' || die "ordinary requirements not met"
attempted=1
# Original unmodified official CLI in ordinary configuration, no privilege
# relaxations, passthrough devices, shared host filesystems or network.
if ! /droidspaces --name="$name" --rootfs=/fixture --init=/sbin/init --net=none --force-cgroupv1 --pids-limit=16 start > /start.log 2>&1; then
    cat /start.log
    [ ! -f "/var/lib/Droidspaces/Logs/$name/log" ] || tail -80 "/var/lib/Droidspaces/Logs/$name/log"
    die "ordinary start failed"
fi
cat /start.log
info=$(/droidspaces --name="$name" --json info)
echo "DS_ORDINARY_INFO $info"
echo "$info" | grep -Eq '"pids_limit"[[:space:]]*:[[:space:]]*16([,}])' || die "reported limit not applied"
echo "$info" | grep -Eq '"host_platform"[[:space:]]*:[[:space:]]*"Linux"' || die "not ordinary Linux runtime"
pid=$(/droidspaces --name="$name" pid)
case "$pid" in *[!0-9]*|"") die "invalid PID $pid";; esac
[ "$pid" -gt 1 ] || die "invalid container init PID"
grep -Eq '^[0-9]+:pids:/droidspaces/pids-test-ordinary(/|$)' "/proc/$pid/cgroup" || die "init not in correct cgroup"
[ "$(readlink "/proc/$pid/ns/pid")" != "$(readlink /proc/1/ns/pid)" ] || die "pid namespace not isolated"
[ "$(readlink "/proc/$pid/ns/net")" != "$(readlink /proc/1/ns/net)" ] || die "net namespace not isolated"
grep -Eq '^Seccomp:[[:space:]]*2$' "/proc/$pid/status" || die "default container seccomp not active"
read -r actual <"$cg/pids.max"
[ "$actual" = 16 ] || die "wrong kernel readback $actual"
read -r base <"$cg/pids.current"
[ "$base" -ge 1 ] && [ "$base" -le 10 ] || die "unsuitable baseline $base"
echo "DS_ORDINARY_INIT_PID $pid group=$(grep -E "^[0-9]+:pids:" "/proc/$pid/cgroup") baseline=$base max=$actual seccomp=2"
events() {
    total=0
    for f in "$cg/pids.events" "$cg"/*/pids.events; do
        [ -f "$f" ] || continue
        read -r key n <"$f" || continue
        [ "$key" = max ] && total=$((total+n))
    done
    echo "$total"
}
before=$(events)
event_peak=$before
plateau=0; streak=0; overstreak=0
(
    set +e
    /droidspaces --name="$name" run -- /pids-worker g > /probe.log 2>&1
    echo "$?" >/probe.status
) &
wrapper=$!
for i in $(seq 1 800); do
    read -r cur <"$cg/pids.current" || die "cgroup disappeared"
    if [ "$cur" -eq 16 ]; then
        streak=$((streak+1))
        if [ "$streak" -ge 5 ]; then
            plateau=1
            e=$(events)
            [ "$e" -le "$event_peak" ] || event_peak=$e
        fi
    else
        streak=0
    fi
    if [ "$cur" -gt 16 ]; then
        overstreak=$((overstreak+1))
        [ "$overstreak" -lt 5 ] || die "sustained usage above cap"
    else
        overstreak=0
    fi
    [ ! -f /probe.status ] || break
    sleep .05
done
[ -f /probe.status ] || die "bounded run timeout"
wait "$wrapper"
cat /probe.log
read -r rc </probe.status
[ "$rc" = 0 ] || die "Droidspaces run failed"
grep -Eq '"spawned":([1-9]|1[0-5]),"errno":11' /probe.log || die "missing positive finite fork result"
[ "$plateau" = 1 ] || die "observer did not see sustained cap=16"
after=$(events)
[ "$after" -le "$event_peak" ] || event_peak=$after
[ "$event_peak" -gt "$before" ] || die "missing pids.events increment"
for i in $(seq 1 80); do
    read -r now <"$cg/pids.current"
    [ "$now" -eq "$base" ] && break
    sleep .1
done
[ "$now" -eq "$base" ] || die "task count failed to return to baseline: $now vs $base"
[ "$(/droidspaces --name="$name" pid)" = "$pid" ] || die "init changed"
read -r actual <"$cg/pids.max"
[ "$actual" = 16 ] || die "cap changed"
echo "DS_ORDINARY_ENFORCEMENT_PASS max=16 baseline=$base events_before=$before events_peak=$event_peak"
/droidspaces --name="$name" stop || die "stop failed"
attempted=0
for i in $(seq 1 80); do
    [ ! -e "$cg" ] && [ ! -e "/proc/$pid" ] && break
    sleep .1
done
[ ! -e "$cg" ] && [ ! -e "/proc/$pid" ] || die "fixture cgroup or init not removed"
echo "DS_ORDINARY_CLEANUP_PASS"
echo "DS_ORDINARY_VM_PASS v1 (actual ordinary CLI start/run/stop)"
