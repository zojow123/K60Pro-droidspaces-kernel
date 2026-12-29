#!/bin/bash
# Never point this at a physical device; QEMU TCG, no guest network/disks/shared folders.
set -euo pipefail
qemu=${1:?qemu-system-aarch64}
image=${2:?generic guest Image}
ramfs=${3:?initramfs}
logs=${4:?log directory}
mkdir -p "$logs"
for mode in v1 v2; do
    set +e
    timeout --signal=TERM --kill-after=3 120 "$qemu" \
       -machine virt,accel=tcg -cpu cortex-a57 -m 256M -smp 2 \
       -nographic -nodefaults -serial stdio -monitor none -nic none \
       -no-reboot -kernel "$image" -initrd "$ramfs" \
       -append "console=ttyAMA0 panic=1 test_pids_$mode" \
       > "$logs/$mode.log" 2>&1
    rc=$?
    set -e
    if [ "$rc" -ne 0 ] || ! tr -d '\r' < "$logs/$mode.log" | grep -x "PIDS_VM_PASS $mode" >/dev/null || grep -Eq 'PIDS_VM_FAIL|Kernel panic|BUG:|WARNING:|Unable to handle kernel' "$logs/$mode.log"; then
        echo "guest $mode FAILED rc=$rc; inspect $logs/$mode.log" >&2
        exit 1
    fi
    if [ "$mode" = v2 ] && [ "${REQUIRE_CLONE3:-0}" = 1 ] &&
       ! grep -q '^PIDS_VM_CLONE_INTO_PASS:' "$logs/$mode.log"; then
        echo 'clone3 required, but no success marker' >&2
        exit 1
    fi
    grep -E 'PIDS_VM_' "$logs/$mode.log"
done
