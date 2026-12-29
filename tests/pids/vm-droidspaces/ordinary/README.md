# Optional end-to-end ordinary Linux CLI boot test (separate VM)

Requires the patched ACK source and the previously proven synthetic guest
config, not the production K60 configuration. Build a NEW generic
ARM64 guest with `build-guest.sh`; keep the pinned compiler and
dependencies on PATH. It enables ordinary namespaces, SYSVIPC, AF_UNIX,
INET, NET_NS, EPOLL/SIGNALFD, FILE_LOCKING and SECCOMP_FILTER. It also enables Android's
existing KABI reserve padding, because the base SYSVIPC patch uses
reserved task_struct slots; with padding disabled that base patch
rightly fails its size/alignment assertion. No assertion or source is
changed. The official ordinary runtime takes a mandatory flock() container lock.
Without FILE_LOCKING the initial trial correctly fails with ENOSYS; enable
the normal kernel option rather than removing the lock. Android binder
and vendor hooks are disabled; the guest has no
Android userspace markers, and the actual runtime reports Linux.

Prepare a new guest-only initramfs with verified static ARM64 Debian
BusyBox, locally built pids-worker and immutable official 7.1.0 release
package (hashes checked as in ../README.md).

```sh
bash build-guest.sh /path/to/patched-ack /tmp/ordinary-test-out /path/to/previous-test-only.config
bash make-rootfs.sh /tmp/ordinary-guest-root /tmp/ordinary-root.cpio.gz \
  /path/to/busybox.arm64 /path/to/pids-worker.arm64 /path/to/droidspaces-arm64.deb
timeout --signal=TERM --kill-after=3 180 qemu-system-aarch64 \
  -machine virt,accel=tcg -cpu cortex-a57 -m 384M -smp 2 \
  -nographic -nodefaults -serial stdio -monitor none -nic none -no-reboot \
  -kernel /tmp/ordinary-test-out/arch/arm64/boot/Image \
  -initrd /tmp/ordinary-root.cpio.gz \
  -append 'console=ttyAMA0 panic=1 pids_ordinary_vm'
```

No physical device, network adapter, persistent disk, sharing, host
filesystem mount or external service is involved. During guest init
only, switch to a fresh isolated tmpfs as Linux root. The unmodified
runtime detects this RAM-backed root and automatically uses its own
MS_MOVE+chroot fallback instead of pivot_root (confirmed in both logs);
the observer independently checks PID/net namespaces and active seccomp.
No runtime security-relaxation flags are used. The expendable fixture
consists of verified BusyBox, a
one-process idle init and the bounded locally built worker. Original
Droidspaces is run explicitly with ordinary protection enabled
(`--net=none` and no privileged/permissive/hardware/sandboxing options).

The test requires official CLI requirements_met=1 and pids_limit=1,
then executes real CLI start with --pids-limit=16. The independent guest
PID1 observer verifies effective info readback, actual membership of the
container's init in the correct hierarchy, separate PID and net
namespaces, active seccomp filter, real pids.max=16, stable observed cap,
bounded successful child count followed by EAGAIN, pids.events increment,
restored baseline after workload, and disappearance of both fixture
init and cgroup after actual CLI stop.

No pass is inferred from a running container alone. To repeat in an independent v1 boot, supply `entry-v1.sh` as the optional
sixth argument to make-rootfs.sh, with fresh root/archive paths; it mounts
actual v1 pids and requests the standard `--force-cgroupv1` flag. Use the
same QEMU command but the v1 initramfs. Require
`DS_ORDINARY_VM_PASS v2 (actual ordinary CLI start/run/stop)` or its v1
variant, success
exit and no kernel warning in the complete guest serial log. Stop a
failed fixture and power down the VM; do not relax security to make
a test pass. This is still not Android hardware, stock production ABI
or K60 flashing evidence.

Both actual CLI end-to-end tests passed; see [RUN-RESULT.md](RUN-RESULT.md).
