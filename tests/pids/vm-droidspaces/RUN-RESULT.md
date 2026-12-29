# Observed virtual-machine results

Both separately booted RAM-only ARM64 QEMU TCG guests completed with
QEMU exit status **0**, positive PASS markers, and guest power-down.
The same experimental test-only Image was used, compiled from patched
ACK source with the PIDS sidecar and CPU-1 enabled. This kernel deliberately
uses a minimal test config instead of the device's production GKI config.

| Probe | v1 | v2 |
|---|---:|---:|
| Official immutable Droidspaces v7.1.0 check: pids_limit | 1 | 1 |
| Official check: requirements_met | 0 | 0 |
| Actual unmodified upstream source apply/readback: pids limit 24 | 24 | 24 |
| Actual unmodified upstream source apply/readback: change to 16 | 16 | 16 |
| Finite worker successful children (plus worker itself = 16) | 15 | 15 |
| Next fork errno | 11 (EAGAIN) | 11 (EAGAIN) |
| pids.events max increment / post-reap pids.current = 0 | PASS | PASS |
| Unmounted guest-only hierarchy: actual runtime config/readback cleared | 0 | 0 |
| QEMU exit code | 0 | 0 |

No lines matching WARN, BUG, Oops, panic or Call trace were present in
either captured serial log. The warning on intentionally missing pids
hierarchy is expected userspace Droidspaces behavior.

## Relevant observed log excerpts

```text
DS_PIDS_VM_START v1
DS_PIDS_CLI_PROBE_PASS v1 (NOT container start)
DS_PIDS_SOURCE_PASS v1 requested=24 actual=24 path=/cg/droidspaces/pids-test-harness
DS_PIDS_SOURCE_PASS v1 requested=16 actual=16
{"spawned":15,"errno":11}
DS_PIDS_SOURCE_PASS missing unavailable cap cleared to 0
DS_PIDS_VM_PASS v1
reboot: Power down

DS_PIDS_VM_START v2
DS_PIDS_CLI_PROBE_PASS v2 (NOT container start)
DS_PIDS_SOURCE_PASS v2 requested=24 actual=24 path=/sys/fs/cgroup/droidspaces/pids-test-harness
DS_PIDS_SOURCE_PASS v2 requested=16 actual=16
{"spawned":15,"errno":11}
DS_PIDS_SOURCE_PASS missing unavailable cap cleared to 0
DS_PIDS_VM_PASS v2
reboot: Power down
```

Official JSON probe, v1:
```json
{"root":1,"kernel_version":1,"pid_ns":0,"mnt_ns":1,"uts_ns":0,"ipc_ns":0,"pivot_root":1,"procfs":1,"sysfs":1,"seccomp":1,"epoll":0,"signalfd":0,"pty":1,"devpts":0,"loop":0,"ext4":0,"cgroup2":1,"cgroup_ns":1,"devtmpfs":1,"fuse":0,"tun":0,"overlayfs":0,"net_ns":0,"bridge":0,"veth":0,"macvlan":0,"ipv6_nat":0,"memory_limit":0,"swap_limit":0,"cpu_limit":1,"cpu_accounting":1,"pids_limit":1,"user_ns":0,"version":"7.1.0","requirements_met":0}
```

For v2 the same JSON values were emitted except swap_limit=1.
The incomplete requirements are known properties of this intentionally
minimal fixture. The verified CLI probe confirms detection of the pids
controller only, not container-level boot support.

## SHA-256 evidence

```
5e46655eafb24cc902f25c359e608ed17751eaeb25fa37ee0f058670d875ef53  test-only-Image
d199b327bac37065f2738271f27b76ecaa26aacc7013a13c5f0196dbc20068cf  test-only-.config
23cd73e6f77321f93590a999cfe87d64dd144c385603c4838ecb75e0a96a53a9  ds-guest-root.cpio.gz
e04215300f99db7b82328ba7663c973b2b4130073f6ff5c95c977e5096525b8c  ds-pids-harness.arm64
b66015834db21a48589f795a58850a7f2351ce58908184c3607fc38728f7b822  verified-Droidspaces-arm64.deb
9ac190cd99cf0546f7026d385b845bdea05a0b52d5e1aca6cff21b0036ff52df  Droidspaces-arm64-extracted-ELF
82a5b1a6f1470282a5bb0753b58a601786e11e8ee9572b61aa6b3b702697ec14  ds-vm-v1.log
a92ddbf64abe69b2749ff3d35c4aa5152b393ad50b7a9403e92c6d5bac25b405  ds-vm-v2.log
```

The output provides hardware-independent evidence of native pids
enforcement and actual upstream runtime controller selection,
application, readback and fallback. It does not establish a real
Droidspaces container launch, a K60 Pro boot, Android-compatible KMI/CRC,
vendor-module loading, CFI correctness on production config, or
long-duration stability.
