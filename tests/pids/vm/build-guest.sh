#!/bin/bash
# Isolated synthetic QEMU guest ONLY, not production config.
set -euo pipefail
SRC=${1:?path to patched source}
OUT=${2:?output directory}
JOBS=${JOBS:-3}
export ARCH=arm64 LLVM=1 LLVM_IAS=1
mkdir -p "$OUT"
make -C "$SRC" O="$OUT" tinyconfig
"$SRC/scripts/config" --file "$OUT/.config" \
 -e CGROUPS -e CGROUP_PIDS -e CGROUP_PIDS_K60_KABI \
 -e CGROUP_CPUACCT -e CGROUP_FREEZER -e CGROUP_SCHED -e FAIR_GROUP_SCHED -e CFS_BANDWIDTH \
 -e CPUSETS -e SYSFS -e PROC_FS -e TMPFS -e SHMEM \
 -e BLK_DEV_INITRD -e RD_GZIP -e BINFMT_ELF -e BINFMT_SCRIPT \
 -e DEVTMPFS -e DEVTMPFS_MOUNT -e TTY -e SERIAL_AMBA_PL011 -e SERIAL_AMBA_PL011_CONSOLE \
 -e ARM_AMBA -e UNIX98_PTYS -e PRINTK -e EARLY_PRINTK -e FUTEX \
 -e MULTIUSER -e POSIX_TIMERS -e EXPERT -e CGROUP_DEBUG -e IKCONFIG -e IKCONFIG_PROC \
 -e SMP -e OF -e ARM_GIC -e ARM_GIC_V3
make -C "$SRC" O="$OUT" olddefconfig
for opt in CGROUPS CGROUP_PIDS CGROUP_PIDS_K60_KABI SYSFS PROC_FS BLK_DEV_INITRD BINFMT_ELF SERIAL_AMBA_PL011_CONSOLE; do
    grep -qx "CONFIG_$opt=y" "$OUT/.config" || { echo "missing guest option $opt"; exit 1; }
done
make -C "$SRC" O="$OUT" -j"$JOBS" Image
