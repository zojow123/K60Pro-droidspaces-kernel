#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build an isolated generic guest, never a production/device image.
# Caller supplies trusted patched ACK source, pinned toolchain on PATH,
# and the previous synthetic VM config (NOT device configuration).
set -euo pipefail
S=$(realpath "${1:?patched ACK source directory}")
O=${2:?new separate output directory}
base=${3:?synthetic tiny guest .config}
test ! -e "$O"
mkdir -p "$O"
O=$(realpath "$O")
cp "$base" "$O/.config"
export ARCH=arm64 LLVM=1 LLVM_IAS=1
"$S/scripts/config" --file "$O/.config" \
 -e NAMESPACES -e PID_NS -e UTS_NS -e IPC_NS -e SYSVIPC -e USER_NS \
 -e NET -e NET_NS -e UNIX -e INET -e PACKET \
 -e SECCOMP -e SECCOMP_FILTER -e EPOLL -e SIGNALFD -e FILE_LOCKING \
 -e TMPFS -e TMPFS_POSIX_ACL -e FS_POSIX_ACL -e DEVTMPFS \
 -e PROC_FS -e SYSFS -e CGROUPS -e CGROUP_PIDS -e CGROUP_PIDS_K60_KABI \
 -d IPV6 -d NETFILTER -d BRIDGE -d VETH \
 -e ANDROID -e ANDROID_KABI_RESERVE -d ANDROID_BINDER_IPC \
 -d ANDROID_VENDOR_HOOKS -d ANDROID_VENDOR_OEM_DATA
# The existing SYSVIPC patch consumes Android's reserved task_struct slots.
# Enable reserve padding rather than changing the patch/assertions.
make -C "$S" O="$O" olddefconfig
for opt in ANDROID_KABI_RESERVE CGROUPS CGROUP_PIDS CGROUP_PIDS_K60_KABI NAMESPACES PID_NS UTS_NS IPC_NS SYSVIPC NET NET_NS UNIX INET SECCOMP SECCOMP_FILTER EPOLL SIGNALFD FILE_LOCKING; do
    grep -qx "CONFIG_$opt=y" "$O/.config" || { echo "missing $opt" >&2; exit 1; }
done
make -C "$S" O="$O" -j"${JOBS:-3}" Image
