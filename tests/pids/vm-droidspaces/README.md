# Optional Droidspaces source + CLI checks in an isolated ARM64 VM

This suite does NOT boot an Android device or a Droidspaces container. It
is a separately built, RAM-only initramfs for an ARM64 QEMU virtual machine
using the experimental ACK PIDS-1 kernel. No network device, persistent
disk, shared host filesystems, device access or Android masquerading.
The minimal kernel intentionally lacks namespaces, network, epoll,
signalfd and other required features, so an actual container start would
be invalid. The CLI probe explicitly requires `requirements_met=0`
and separately `pids_limit=1`.

## Immutable upstream artifact

Official [release v7.1.0](https://github.com/ravindu644/Droidspaces-OSS/releases/tag/v7.1.0),
GitHub REST [release metadata](https://api.github.com/repos/ravindu644/Droidspaces-OSS/releases/tags/v7.1.0)
verified immutable=true, release id 425440252, target commit
`4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85`.
The ARM64 .deb digest from the published GitHub asset metadata:

```
https://github.com/ravindu644/Droidspaces-OSS/releases/download/v7.1.0/droidspaces_7.1.0-1_arm64.deb
b66015834db21a48589f795a58850a7f2351ce58908184c3607fc38728f7b822
```

The release package was downloaded and its digest independently matched.
Its extracted `./usr/bin/droidspaces` is 478376 bytes, static AArch64
ELF, digest
`9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df`.
The build script verifies both digests and extracts only the executable
using dpkg-deb and tar, no installation or maintainer hooks. It is
never executed on the host.

## Source harness

`harness.c` links unmodified upstream
`src/cgroup.c`, `src/utils.c`, `src/pid.c`, `src/android/android.c`,
with the original headers at the exact release commit. No cgroup I/O,
controller-selection, runtime configuration or readback functions are
stubbed. Only the three logging globals normally defined by main.c and
the harness main entry point are supplied locally. Its repeated calls
to actual `ds_cgroup_apply_limits`, `ds_cgroup_ctrl_dir`,
`ds_cgroup_has_controller`, and `ds_cgroup_get_limits` check:

1. expected native v1 or v2 hierarchy and controller availability;
2. 24 and 16 task caps are written and read back by the actual upstream
   function implementation;
3. the C worker is joined to ONLY the test fixture; 15 new bounded child
   tasks fit beneath the cap of 16, then EAGAIN, pids.events rises and
   pids.current returns to zero;
4. unmount the VM-only hierarchy, then verify unavailable cap is cleared
   to zero by the actual upstream fallback implementation, not treated as
   an applied limit.

This is a real source-function and official-binary kernel probe, not an
end-to-end Droidspaces `start --pids-limit=...` test, an Android runtime
test or a vendor ABI test.

## Reproduction

Clone the exact upstream source tag separately using authorized read-only
Git access, obtain and verify the above package, and supply a verified
static ARM64 BusyBox, locally cross-built pids-worker from the parent
directory and verified AArch64 libc/toolchain. Scripts do not download
toolchains or software themselves.

```sh
bash build-harness.sh /path/to/pinned-droidspaces /path/to/clang \
  /path/to/aarch64-linux-gnu/sysroot /path/to/gcc-cross/aarch64-linux-gnu/lib \
  /tmp/ds-source-harness.arm64
bash make-rootfs.sh /tmp/new-ds-guest-root /tmp/ds-guest-root.cpio.gz \
  /path/to/busybox.arm64 /path/to/pids-worker.arm64 \
  /tmp/ds-source-harness.arm64 /path/to/droidspaces-arm64.deb
```

Only run on a memory-only virtual machine with a synthetic test kernel
built from the patched ACK source. These commands must NOT be run
against a physical device. Separate guest boots prevent moving a
controller between hierarchies on a live host. Repeat for
`test_pids_v1` and `test_pids_v2`:

```sh
timeout --signal=TERM --kill-after=3 120 qemu-system-aarch64 \
  -machine virt,accel=tcg -cpu cortex-a57 -m 256M -smp 2 \
  -nographic -nodefaults -serial stdio -monitor none -nic none -no-reboot \
  -kernel /path/to/test-only-Image -initrd /tmp/ds-guest-root.cpio.gz \
  -append 'console=ttyAMA0 panic=1 pids_ds_probe test_pids_v1'
```

Require a genuine `DS_PIDS_VM_PASS v1` or `v2` line and inspect the
serial log. Missing marker, timeout, failure, crash or kernel warning
must not be reported as a passing integration result.

Observed VM results: see [RUN-RESULT.md](RUN-RESULT.md).
