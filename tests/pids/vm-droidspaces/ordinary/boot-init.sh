#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Only initial PID 1 in a RAM-only QEMU machine. Switch to a fresh tmpfs so
# the runtime can perform an ordinary pivot_root, not its ramfs fallback.
PATH=/bin
export PATH
set -eu
[ "$$" = 1 ] && [ -f /pids-ordinary-vm-only ] || exit 1
mount -t proc proc /proc
read -r cmdline </proc/cmdline
case " $cmdline " in *" pids_ordinary_vm "*) ;; *) exit 1;; esac
umount /proc
mkdir /newroot
mount -t tmpfs -o mode=0755 tmpfs /newroot
/bin/busybox cp -a /bin /droidspaces /entry /pids-ordinary-vm-only /fixture /newroot/
mkdir /newroot/proc /newroot/sys /newroot/dev /newroot/tmp
exec /bin/busybox switch_root /newroot /entry
