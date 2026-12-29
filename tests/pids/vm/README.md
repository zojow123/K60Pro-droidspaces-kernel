# Optional ARM64 TCG guest regression test (NOT a phone kernel)

This separately builds a generic, minimal ARM64 kernel from the exact already-patched ACK source. `CONFIG_CGROUP_PIDS_K60_KABI=y`, `CONFIG_CGROUP_PIDS=y`, `CONFIG_CGROUP_DEBUG=y` and CPU-1's CFS bandwidth are enabled. It is deliberately not the Xiaomi device configuration, not a KMI/CFI/LTO/ABI certificate, and never produces a boot partition image. No host cgroups need to be mounted or altered. Only the in-memory guest has cgroup writes and temporary worker processes. No guest disks, network, or shared directories are configured.

## Build and run on suitable Linux computer

Install an ARM64-capable C compiler/assembler/linker, LLVM kernel tools supported by the pinned ACK, bison/flex/m4/bc, GNU cpio and gzip, QEMU system ARM64 (TCG), a static ARM64 busybox, and a cross C-library and runtime for linking a static pthread binary. Prefer the repository's verified pinned Android clang r563880c; ordinary distro packages should come from authenticated package indexes. Supply the exact patched source directory after SYSVIPC, CPU-1 and PIDs sidecar have been applied with zero fuzz.

From this directory, with LLVM tools on PATH:

```sh
JOBS=3 bash build-guest.sh /absolute/path/patched-ack /absolute/path/new-guest-output
# Cross compile tests/pids/pids-worker.c for Linux AArch64 (see sysroot docs).
# Example for a Debian GCC cross-toolchain:
aarch64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -std=c11 -static -pthread \
  /absolute/path/tests/pids/pids-worker.c -o /absolute/path/pids-worker.arm64
bash make-guest-root.sh /absolute/path/new-rootfs /absolute/path/static-arm64-busybox \
  /absolute/path/pids-worker.arm64 guest-init.sh /absolute/path/rootfs.cpio.gz
bash run-guest.sh qemu-system-aarch64 /absolute/path/new-guest-output/arch/arm64/boot/Image \
  /absolute/path/rootfs.cpio.gz /absolute/path/new-logs
```

For additional coverage of the v2 explicit destination cset path, compile the optional `tests/pids/clone_into.c` with the same static ARM64 toolchain. Pass its ARM64 binary as the sixth argument to `make-guest-root.sh` and a new rootfs/initramfs directory; the v2 guest automatically creates an empty disposable parent and runs the probe. Run with `REQUIRE_CLONE3=1 bash run-guest.sh ...` to require the additional `PIDS_VM_CLONE_INTO_PASS` marker (cap=0 denies, cap=1 charges target and ancestor, second clone denied, count release/reuse). The v1 guest ignores the probe.

Expected output for each separate boot: exactly `PIDS_VM_PASS v1` and `PIDS_VM_PASS v2`. Neither may be inferred merely from QEMU exit status. Logs retain all boot diagnostics; runtime assertions cover v1 and v2 controller registration, parent and leaf limits, fork and pthread counting, EAGAIN/event reporting, count recovery, migration above limit, 8 bounded sibling competitions, and group cleanup. Maximum live test tasks in the subtree is 3 (two supervisors plus one held worker; a failed limit may transiently allow two held workers before the test exits). Each QEMU invocation is bounded by a 120-second timeout; helper commands read with 8-second limits. Boot log warnings/errors cause failure. No Docker or Droidspaces binary is exercised by this test.

Do not flash or boot this kernel on any physical device. Test specifically complements, and does not replace, the real stock-config ABI gate and the device acceptance procedure.
