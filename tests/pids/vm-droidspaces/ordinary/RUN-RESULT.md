# Real ordinary Droidspaces CLI container test: PASS (v1 and v2)

A separate synthetic ARM64 Linux 5.15.194 guest kernel with the PIDS-1
sidecar, CPU-1, ordinary namespaces, file-locking and seccomp filter was
fully cross-compiled and linked using the pinned Clang r563880c. Both
independent QEMU 10.0.13 TCG RAM-only boots used the same test-only kernel
and the immutable original Droidspaces 7.1.0 CLI, with no network
adapter, persistent disks or host filesystems.

The actual CLI operations were `start --pids-limit=16 --net=none`,
`info --json`, `pid`, `run -- /pids-worker g`, and `stop` on an
expendable BusyBox rootfs. The v1 run additionally mounted actual v1
pids and used ordinary `--force-cgroupv1`. No privileged, SELinux
permissive, hardware access or allowed-sandboxing flags were used.
Droidspaces itself selected its normal built-in RAM root MS_MOVE+chroot
fallback. We did not change that runtime code or claim pivot_root was
executed. The independent observer confirmed PID and network namespace
isolation and active seccomp filtering for each real container init.

| Verified result | cgroup v1 | cgroup v2 |
|---|---:|---:|
| Official CLI 7.1.0 requirements_met | 1 | 1 |
| Official CLI 7.1.0 pids_limit probe | 1 | 1 |
| Official CLI ordinary container start | PASS | PASS |
| Host platform/arch info | Linux/aarch64 | Linux/aarch64 |
| Actual init PID (guest host PID) | 72 | 70 |
| Actual init controller membership | 1:pids:/droidspaces/pids-test-ordinary | 0::/droidspaces/pids-test-ordinary |
| Independent PID and net namespace checks | PASS | PASS |
| Independent /proc/PID/status Seccomp | 2 | 2 |
| Real pids_limit from info AND kernel pids.max | 16 | 16 |
| Initial pids.current | 2 | 2 |
| Successful held children in actual CLI run | 12 | 12 |
| Next fork errno | 11 (EAGAIN) | 11 (EAGAIN) |
| Independently sampled stable cap plateau | 16 | 16 |
| Independently observed pids.events max | 0 -> 1 | 0 -> 1 |
| pids.current after workload cleanup | 2 | 2 |
| Actual CLI stop; container init and cgroup removed | PASS | PASS |
| QEMU exit status | 0 | 0 |

Neither successful serial log contained lines matching WARN, BUG,
Oops, panic or Call trace. Both ended with the explicit result marker
and guest power-down.

Excerpts from observed logs:

```text
DS_ORDINARY_INIT_PID 72 group=1:pids:/droidspaces/pids-test-ordinary baseline=2 max=16 seccomp=2
cgroup: fork rejected by pids controller in /droidspaces/pids-test-ordinary
{"spawned":12,"errno":11}
DS_ORDINARY_ENFORCEMENT_PASS max=16 baseline=2 events_before=0 events_peak=1
DS_ORDINARY_CLEANUP_PASS
DS_ORDINARY_VM_PASS v1 (actual ordinary CLI start/run/stop)
reboot: Power down

DS_ORDINARY_INIT_PID 70 group=0::/droidspaces/pids-test-ordinary baseline=2 max=16 seccomp=2
cgroup: fork rejected by pids controller in /droidspaces/pids-test-ordinary
{"spawned":12,"errno":11}
DS_ORDINARY_ENFORCEMENT_PASS max=16 baseline=2 events_before=0 events_peak=1
DS_ORDINARY_CLEANUP_PASS
DS_ORDINARY_VM_PASS v2 (actual ordinary CLI start/run/stop)
reboot: Power down
```

Earlier negative tests are retained for distinction:

* Original tiny kernel fixture boot intentionally refused real start because
  CONFIG_SECCOMP_FILTER was absent, then cleanly powered down.
* First ordinary synthetic build with SYSVIPC but without Android KABI
  reserve padding correctly failed existing SYSVIPC size/alignment
  assertions (16-byte sysv_shm versus zero reserved bytes). Enabling
  standard KABI padding resolved this without changing assertions.
* The next fully linked ordinary synthetic kernel had requirements_met=1
  but real start failed acquiring the mandatory flock container lock
  with ENOSYS. Enabling CONFIG_FILE_LOCKING resolved it, without removing
  the lock or softening security.
* Both KABI padding and file-lock support were already enabled in the
  device baseline configuration. These were synthetic fixture setup
  omissions, not production PIDS-1 regressions.

## SHA-256 evidence

```
b212db07fc4cff7394ec34149d3fcebb25498752ec7b1df41e67f5b1a6816852  ordinary-test-only-Image
024e7d4474d93b857dd3f8d6fc5b814f14a22049e43754129851b6fb10919be8  ordinary-test-only-.config
8d26d0e25edbdc4de839decdbd3283145c1de8954bf37d402b3369bddcfcc05f  ordinary-root.cpio.gz (v2)
fa3b9249174b498ab91c00c8a7cf9be8563a816b2e14a8b5e5daeb37cde6fe61  ordinary-root-v1.cpio.gz
f2f3eeaf66855e7520a4c7457ffb4afcda6853b2637838552e90542fd16d7397  ordinary-v2.log
a8cae197629388c858d5380752ca598920a6bb6c2cf2efec6c851296e5a9357a  ordinary-v1.log
69d8d20194c943f2b1d8f5e4e09826162bb1030cc91617c6c900022a32f12b48  ordinary-v2-before-lock.log (negative)
fa45b53b60f041f3ef3d2d5453ed19bb3a1adc98f911426b15cd4fb12d8d8d94  ordinary-fixture-smoke.log (negative)
073adf35c46b34c3229180d9a910a8f7030d468ab0ce83e40baeb5010daa7b2a  ordinary-build.log
8fda56c80d45204fd53173972ed22330692ca0148494b5f97f9c61f7e40353d9  ordinary-first-build.log (negative)
```

This is end-to-end ordinary Linux Droidspaces 7.1.0 operation on a
real executing generic ARM64 kernel containing the PIDS sidecar, for
both native controller hierarchies. It is not a K60 Pro or Android
userspace test, production Android kernel build, full production KMI
comparison, long-duration stability test, or approval to flash.
