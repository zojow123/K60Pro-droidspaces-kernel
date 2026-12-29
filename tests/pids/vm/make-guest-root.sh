#!/bin/bash
set -euo pipefail
root=${1:?new guest rootfs path}
busybox=${2:?static ARM64 busybox}
worker=${3:?static ARM64 pids-worker}
init=${4:?guest init script}
archive=${5:?destination initramfs}
clone_into=${6:-}
mkdir -p "$root"/{bin,dev,proc,sys}
cp "$busybox" "$root/bin/busybox"
cp "$worker" "$root/pids-worker"
cp "$init" "$root/init"
chmod 755 "$root/bin/busybox" "$root/pids-worker" "$root/init"
if [ -n "$clone_into" ]; then
    cp "$clone_into" "$root/clone-into"
    chmod 755 "$root/clone-into"
fi
for tool in sh mount umount grep zcat uname mkdir mkfifo rmdir sleep sync poweroff; do ln -s busybox "$root/bin/$tool"; done
(cd "$root"; find . -print0 | cpio --null -o -H newc | gzip -n > "$archive")
