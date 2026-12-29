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
