# K60 Pro Droidspaces PIDs runtime — published results

This branch (`experiment/pids-runtime`) collects the Droidspaces user-space work built on the PIDs-1 kernel branch. It is NOT merged into main and does not change the kernel source tree.

## What is included

- `patches/nested-pids-3e.patch` — complete Droidspaces v7.1.0 user-space patch (opt-in nested PIDs, config conflict guard, stop-timing fix).
- `patches/systemd-stop.patch` — standalone stop timing fix for stock Droidspaces.
- `patches/android-safe.patch` — test-only guarded Android profile (`-DDS_ANDROID_SAFE`) for isolated tests.
- `patches/hybrid-cpu-prototype.patch` — research prototype for Docker CPU in hybrid cgroup layout; NOT production-ready.
- `tools/runtime_tx.py` and `tools/pids_config_tx.py` — pinned-hash, metadata-preserving binary/config transaction and rollback helpers.
- `docs/` — verification, production switch, config rollout, maintenance runbook and CPU-hybrid research.
- `evidence/` — selected sanitized logs from K90 QEMU, K60 guarded tests and production maintenance.

## Verified production state (2026-12-29)

Kernel: PIDs-1 Run 6 on K60 Pro (socrates); Droidspaces binary replaced atomically from stock SHA256 `9ac190cd...` to candidate `35a50cfb5fbc36382e1faf86b77d78ecc1b497107bac7abd0d1571b77ff4903e` (ARM64 static ELF). SELinux label `u:object_r:droidspacesd_exec:s0` preserved. Existing `server` and `gpu` configurations then enabled:

- `server`: `nested_pids=1`, `pids_limit=4096`; config SHA256 `dd4d23749430907f6fbe2f1b8364f33e090a3fac4cac421adff724d424b9b43c`.
- `gpu`: `nested_pids=1`, `pids_limit=1024`; config SHA256 `0461f5a8a8072e376432853f24fda5e95875b7b5ae6d87fbdc2b05b97b9b0e4f`.

Production checks: Docker healthy, 8790 health, relay HTTP 200, nested pids delegation visible in systemd/Docker scope. Real Docker probe with `--pids-limit=8` produced scope `pids.max=8` and actual fork refusal. Backups retained on the device under `/data/local/Droidspaces-backups/20261229-1923` and `/data/local/Droidspaces-backups/config-20261229-1933-{server,gpu}` (not uploaded).

## CPU research outcome (not deployed)

The host exposes CPU on cgroup v1 and PIDs on cgroup v2. A hybrid layout in QEMU made Docker `--cpus=0.5` enforce CPU (inner scope quota 50000/100000, nr_throttled increased) but Docker then uses cgroup v1 and discards native `--pids-limit`. Therefore hybrid was not deployed to production; see `docs/CPU-HYBRID-RESEARCH.md`.

A follow-up QEMU prototype with a full-v1 layout (CPU + PIDs on cgroup v1) made Docker report `cgroup=1 pids=true cfs=true`, accepted both `--pids-limit=8 --cpus=0.5`, enforced PIDs (`workers=7 errno=11`, `pids.max=8`, `events=max 1`) and CPU throttling (`nr_throttled 36 -> 76`). This is only an offline feasibility result for Option C; it requires a boot-time controller allocation change and reboot on K60, so production remains v2 PIDs. See `docs/OPTION-C-PLAN.md` and `evidence/option-c-full-v1.log`.

## Scope/notes

- No credentials, raw device partitions, production rootfs archives or CAS diagnostics are included.
- Production backups are local to the device and should not be uploaded.
- The Android-safe profile is test-only and must not be installed as a production runtime.
- Branch is based on the existing `experiment/pids-1-local` kernel documentation/branch. No PR is opened by this publication.

## v7.6.0 upgrade (2026-12-29, stage 1 deployed)

Following an offline evaluation of upstream Droidspaces v7.6.0 (`863eed3c`, 2026-12-16), K60 production was upgraded from the v7.1.0-based fork to v7.6.0 plus two small patches:

- `patches/v760-android-safe.patch` — compile-time `DS_ANDROID_SAFE` guard that skips the Android global side effects (`device_config max_phantom_processes` / `set_sync_disabled_for_tests`, `dumpsys deviceidle`, `/data remount suid`).
- `patches/v760-systemd-stop.patch` — port of the PIDs-3c stop-signal gate to `src/container/stop.c` (pidfd pin + wait for `SigBlk`, up to half the poll budget). Upstream v7.6.0 still reproduced the 15 s timeout/SIGKILL race: 8/8 immediate stops timed out before the fix, 10/10 stopped gracefully after it.
- `patches/v760-makefile-android-safe.patch` — adds `ANDROID_SAFE=1` to the build.

Upstream v7.6.0 natively provides what `nested_pids` and the hybrid CPU prototype were for: cgroup2 controller delegation (incl. `pids`), monitor cgroup separation and `--force-cgroupv1`. In QEMU (v2 host) Docker `--pids-limit=8` was enforced by delegation alone, and full-v1 (`--force-cgroupv1` with pids free at boot) enforced both Docker PIDs and CPU quota; when pids is already bound to cgroup2 (K60 boot state), `--force-cgroupv1` loses Docker PIDs, so Option C still needs a boot-time pids-to-v1 hook. Stage 2 (CPU limits) was NOT deployed.

Deployed binary SHA256 `b95330f6d6ffb223b470df6290c7b1ab31df1f659cc7dd6ffbbe182c8b737ddd` (543232 bytes, static ARM64, SELinux `u:object_r:droidspacesd_exec:s0` preserved). `nested_pids` was removed from both configs; `pids_limit=4096` (server, SHA256 `c822215944dfd3770bcccadc4a8113cd6b7b1b6e71b3147652c431cc517302a4`) and `pids_limit=1024` (gpu, SHA256 `dbeea579fde102bb384ace9b7dd60b3c489410204dd024aa7be067288a163718`) were kept. After a full device reboot (new boot id `10f8b0a4-3376-4e4c-add7-2352d657deab`) daemon/guard and both containers auto-started, cgroup limits `pids.max=4096/1024` were applied, Docker reported `cgroup=2 pids=true`, uptime-kuma stayed healthy with scope `pids.max=614`, a temporary `--pids-limit=8` probe was refused at fork and removed, 8790 health and relay returned OK. Backups (old binary `35a50cfb…`, old configs with `nested_pids`, manifests) are kept only on-device under `/data/local/Droidspaces-backups/upg6-20261229-1250-{bin,cfg-server,cfg-gpu}`.

See `docs/V760-OFFLINE-EVAL.md`, `docs/V760-UPGRADE-PLAN.md`, `docs/V760-UPGRADE-RESULTS.md`, `tools/config_tx_760.py` and `evidence/v760-*.log`. The earlier v7.1.0-based records above are kept for history.
