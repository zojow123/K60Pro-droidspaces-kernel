# PIDs-3e guarded side-by-side Android profile (2026-12-29)

Verdict: VM and physical K60 acceptance PASS for the guarded profile only; NOT installed or a drop-in replacement for production server/gpu.

## Guard profile
Binary `out/droidspaces-aarch64` SHA256 590bf5ebcb9344f9176769784fbe92a4010014358af53c027d2eda322784076f. Compiled from fixed PIDs-3c source with -DDS_ANDROID_SAFE. `nested-pids-3e.patch` applies to stock source; `android-safe.patch` applies atop pids3c fix. Both were replayed and compared bytewise to src. Optional `DEPLOYMENT-PLAN.md` records future production policy and rollback procedure; not executed.

Only Android workspace `/data/local/pids3safe` (pre-existing root-owned mode 0700) and names `p3-*` are accepted. Commands limited to start/stop/restart/pid/info/show/run/enter; daemon/proxy, --conf/--reset/--pidfile rootfs-image/force-v1 and multi names refused. Guarded profile allows only net=none, v2 cgroups with pre-delegated pids, pids_limit>=2 and nested_pids required. Refuses selinux-permissive, hw-access, GPU, Android storage, privileged, bind, custom init, memory/cpu/swap, image, volatile and display/audio helpers. No ancestor cgroup writes; only clean/recreate own validated p3 leaf. Android optimizations (phantom/DeviceIdle/sync), /data remount, SELinux writes, shared helper stops, host ip_forward writes are bypassed.

## Offline QEMU evidence (safe.log)
Linux 6.18 ARM64 with Android host marker; real systemd 255 and fixture. Refused invalid command, server-shaped name, --conf, --reset, net=nat, selinux-permissive, rootfs outside workspace, daemon before state. Valid start outer 64/service 8; no global global-call log, no optimization/remount log, ip_forward stayed 0. Real systemd internal reboot rebuilt waiter/init; CLI restart passed. Poisoning canonical selinux_permissive while running refused restart before stop; stop still worked. Poisoned internal reboot aborted cleanup; restoring config allowed recovery. Good hash 590bf...

## K60 physical evidence (device.log)
Temporary root inode 546814, boot e4a33865-15dc-4173-9f44-3230594bd240, SELinux Enforcing. Candidate binary via temporary tar + prefix, root-only dir. Audit and Docker production before/after identical. Physical test stages: refusals; immediate stop after observed waiter with init pid 6463 waiter 6462 normal no SIGKILL; nested start outer192, service8, Docker8; actual Docker pid=127 PidsLimit 8, workers=7 errno=11, scope max8 events max1 outer max0; real systemd internal reboot PIDs waiter/init 7025/7031; CLI restart 7122/7123; poisoned config restart returned 68 without Stopping old init 7123 (kept PID/cgroup/hash), stop after poison OK; restore start 7252/7253 then poison and internal reboot aborted cleanup; recovery 7288/7289 normal stop. `SAFE_DEVICE_PASS`. No global optimization log; ip_forward unchanged. Workspace inode/owner/hash checked then removed; cgroup gone; cleanup-check.log confirms paths absent. service check server/gpu/relay healthy.

## Bugs found during this acceptance and fixed
1. Guard initially demanded cgroup leaf absent at each boot, so monitor internal reboot could not reuse its own group. Fixed: after config/name validation, cleanup only that validated p3-* leaf then create fresh pids limit.
2. CLI restart loads running runtime snapshot by name, masking edited canonical config until after old container stopped. Added canonical disk config check in main preflight, lifecycle-locked restart before stop, and monitor internal reboot precheck. Physical poisoned-config test proves old PID 7123 stayed alive on refused restart.

## Limits
This guard intentionally excludes production networking/GPU/helper features, so K60 server/gpu configs cannot be managed by it. Long-running robustness, actual production install/rollback, CPU/memory limits, and all-feature production policy remain unverified. No GitHub changes and no lasting K60 changes: temporary `/data/local/pids3safe` removed after tests.
