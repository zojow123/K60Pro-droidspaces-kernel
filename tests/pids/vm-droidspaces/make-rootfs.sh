#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build a NEW RAM-only VM initramfs; does not mount anything.
set -euo pipefail
root=${1:?new empty output rootfs path}
archive=${2:?new output archive path}
busybox=${3:?verified static ARM64 BusyBox executable}
worker=${4:?locally built static ARM64 pids-worker}
harness=${5:?locally built static ARM64 source harness}
deb=${6:?official pinned Droidspaces arm64 deb}
here=$(dirname "$(realpath "$0")")
test ! -e "$root"; test ! -e "$archive"
printf '%s  %s\n' b66015834db21a48589f795a58850a7f2351ce58908184c3607fc38728f7b822 "$deb" | sha256sum -c -
mkdir -p "$root"/{bin,dev,proc,sys}
cp "$busybox" "$root/bin/busybox"
cp "$worker" "$root/pids-worker"
cp "$harness" "$root/ds-pids-harness"
cp "$here/guest-init.sh" "$root/init"
dpkg-deb --fsys-tarfile "$deb" | tar -xOf - ./usr/bin/droidspaces > "$root/droidspaces"
printf '%s  %s\n' 9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df "$root/droidspaces" | sha256sum -c -
chmod 755 "$root/bin/busybox" "$root/droidspaces" "$root/init" "$root/pids-worker" "$root/ds-pids-harness"
touch "$root/pids-ds-vm-only"
for x in sh grep zcat mount umount mkdir rmdir sleep sync poweroff; do
    ln -s busybox "$root/bin/$x"
done
archive=$(realpath -m "$archive")
(cd "$root"; find . -print0 | cpio --null -o -H newc | gzip -n > "$archive")
