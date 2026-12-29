#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
root=${1:?new output root directory}; archive=${2:?new output initramfs}
busybox=${3:?verified static ARM64 BusyBox}; worker=${4:?trusted static ARM64 worker}
deb=${5:?immutable official ARM64 Droidspaces package}
here=$(dirname "$(realpath "$0")")
test ! -e "$root"; test ! -e "$archive"
printf '%s  %s\n' b66015834db21a48589f795a58850a7f2351ce58908184c3607fc38728f7b822 "$deb" | sha256sum -c -
mkdir -p "$root"/{bin,proc,sys,dev,fixture/{bin,sbin,etc,proc,sys,dev,run,tmp,root,var,usr/bin}}
cp "$busybox" "$root/bin/busybox"
cp "$busybox" "$root/fixture/bin/busybox"
for x in sh grep zcat mount umount mkdir rmdir sleep sync poweroff cp cat tail readlink seq; do ln -s busybox "$root/bin/$x"; done
for x in sh sleep true false id cat env ls readlink; do ln -s busybox "$root/fixture/bin/$x"; done
ln -s /bin/env "$root/fixture/usr/bin/env"
printf 'NAME="BusyBox test fixture"\nID=busybox\nVERSION_ID="1"\n' > "$root/fixture/etc/os-release"
printf 'root:x:0:0:root:/root:/bin/sh\n' > "$root/fixture/etc/passwd"
printf 'root:x:0:\ntty:x:5:\n' > "$root/fixture/etc/group"
cp "$here/boot-init.sh" "$root/init"
cp "${6:-$here/entry.sh}" "$root/entry"
cp "$here/container-init.sh" "$root/fixture/sbin/init"
cp "$worker" "$root/fixture/pids-worker"
dpkg-deb --fsys-tarfile "$deb" | tar -xOf - ./usr/bin/droidspaces > "$root/droidspaces"
printf '%s  %s\n' 9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df "$root/droidspaces" | sha256sum -c -
chmod 755 "$root/bin/busybox" "$root/fixture/bin/busybox" "$root/fixture/sbin/init" "$root/fixture/pids-worker" "$root/init" "$root/entry" "$root/droidspaces"
touch "$root/pids-ordinary-vm-only"
archive=$(realpath -m "$archive")
(cd "$root"; find . -print0 | cpio --null -o -H newc | gzip -n > "$archive")
