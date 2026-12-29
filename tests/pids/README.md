# PIDs-1: acceptance tests (experimental; not a flash approval)

## Pinned Droidspaces runtime

Upstream [Droidspaces-OSS v7.1.0](https://github.com/ravindu644/Droidspaces-OSS/tree/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85)
resolves to commit `4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85`.

Source verification at that commit:

* [CLI parser](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/main.c#L866-L880)
  accepts `--pids-limit=N` for 16..4194304 and sets `cfg->pids_limit`.
* [Kernel probe](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/check.c#L459-L462)
  checks the running kernel's pids controller rather than trusting a config file.
* [Controller setup](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/cgroup.c#L478-L514)
  uses the controller-owning hierarchy; if available on v2 the runtime
  enables the controller on the parent and creates a dedicated container cgroup.
* [Controller selection and write](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/cgroup.c#L736-L800)
  finds v2 or the actual v1 mount. Both use the normal kernel
  `pids.max` interface.
* [Application of PIDs cap](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/cgroup.c#L855-L870)
  warns and clears the requested runtime cap on application failure.
  A container successfully booting is **not** proof the cap works.
* [Actual cap readback](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/cgroup.c#L911-L924)
  reads kernel files, and
  [`info --json`](https://github.com/ravindu644/Droidspaces-OSS/blob/4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85/src/container.c#L1867-L1872)
  reports the effective value as `pids_limit`.

This is source inspection, **not** an executed Droidspaces start or a device
test. No upstream Droidspaces modification is required for a genuine standard
kernel pids controller; the checks below fail closed if runtime support is
unavailable or skipped. They do not change the upstream runtime's fallback
policy.

## Offline host preparation

Build your own executable from the provided C source on each appropriate
architecture and libc. For Linux:

```sh
cc -std=c11 -O2 -Wall -Wextra -Werror -pthread pids-worker.c -o pids-worker
python3 -B test_acceptance.py -v
printf 'f\nr\nt\nr\nF\nT\nq\n' | ./pids-worker
```

Expected worker output: `ready`, then six zero return codes.
This tests the worker protocol, **not limit enforcement**. Never substitute
an unbounded process-creation loop. On Android use a locally built ARM64
worker compatible with the selected rootfs/host (Android NDK/Bionic for
Android host; native container libc or static Linux aarch64 for the rootfs).
The Python driver needs Python 3.8+ on the host (outside the target cgroup)
with permission to access its files. The native test also requires a
`stat` implementation supporting `-f -c %t`.

## Native v1 and v2 tests

Only run after the experimental kernel is separately built, validated,
and the device/VM owner approves testing. Use a disposable test VM or
device and an explicitly delegated, empty, non-root parent cgroup with
pids available. For v2, the delegated parent's administrator must
already have enabled `pids` in its subtree_control. Use a separate
disposable VM/boot configuration for v1 and v2; the same controller
cannot belong to both simultaneously.

The test never mounts cgroup filesystems, never changes the delegated
parent's limit/subtree_control, and never moves or signals existing
processes. It creates a fresh unique subgroup with two leaves, moves
only its own worker processes, and removes only the fresh empty groups.
Run the worker controller outside the delegated tree.

```sh
python3 -B acceptance.py --disposable /path/to/empty/delegated/pids-cgroup ./pids-worker
```

Checks:

* Fresh unlimited/default zero count, invalid-value rejection without changing cap,
  actual integer cap and `max` readback. Zero cap rejection (kernel interface,
  not Droidspaces CLI minimum).
* Successful fork and pthread (one held task each), `pids.current`
  counts both and charges the parent; release restores counts.
* Leaf rejection of fork and pthread (`EAGAIN`) and no leaked charge;
  max event counter increments.
* Hierarchical ancestor rejection of fork and thread, rollback down to
  both leaves, event counter increments.
* Twelve bounded contests where two sibling workers contend for the
  same single remaining parent slot. Exactly one wins, counts return
  to baseline after release.
* Authorized migration into a group over cap is allowed by standard
  cgroup semantics; subsequent fork is rejected. Moving out, lowering
  max below usage, releasing a child and lifting the cap follow native
  semantics.
* Worker EOF teardown releases its held child and worker charges.
* Cleanup of only our owned empty test subgroups. A failure is a failure,
  not a skipped/pass result.

These tests cover visible rejection/rollback and concurrency; they cannot
prove every kernel failure path, e.g. a later unrelated fork initialization
failure triggering the controller's `cancel_fork` callback. Kernel code
inspection, upstream implementation reuse and separate VM instrumentation
are needed for those paths.

## Droidspaces integration gate

Use an explicitly new one-time container named `pids-test-...`, an
isolated expendable rootfs prepared by the operator and no production
container. The operator may start it with the native CLI and a 16..24
cap on the approved test device/VM; do not modify an existing container.
Build and put the trusted worker in that test rootfs, then run the test
driver on the Android/Linux host (not inside the container), for example:

```sh
python3 -B droidspaces_acceptance.py --disposable \
  --ds /absolute/path/to/droidspaces \
  --name pids-test-gate --limit 24 \
  --guest-worker /usr/local/bin/pids-worker
```

This does not start/stop/modify the container. It first requires
`check --json` version=7.1.0 and pids_limit=1, then
`info --json` pids_limit=24 (or requested cap). It resolves
container init's real /proc/PID/cgroup against host mountinfo and reads
the corresponding container-root pids.max/current/events. Misapplied
cap, missing controller/mount, or unsuitable baseline usage means no
workload is attempted. For a suitable idle test container, a single
guest helper creates at most 32 short-lived held child processes; it
must receive EAGAIN and the driver must independently observe actual
container task count forming a stable plateau at the cap without a sustained
above-cap count (a transient charge may precede rollback),
events increasing somewhere in the container subtree (handles 5.15
local events), and counts returning to baseline. A fixed worker alarm,
pipe closure and finite parent timeout bound the probe. Stop and remove
the disposable fixture per operator policy afterwards.

This gate checks the controller actually owning pids even when
Droidspaces is using `--force-cgroupv1`; guest view alone does not prove
host controller placement. Run in both configurations if supported.
A PASS in one hierarchy does not imply the other hierarchy passed.

## Current verification status

| Test | Result |
|---|---|
| Strict C11 x86_64 host compile | PASS |
| Worker command protocol (fork, pthread, release) | PASS |
| Offline evidence parser: missing/skipped caps, v1/v2 membership, regular-fs rejection | PASS (4 tests) |
| Native cgroup v1/v2 | Host Python acceptance not run on the host. Independent bounded ARM64 QEMU guest boots passed both hierarchies, including migration, eight bounded two-sibling races per boot, thread/fork failure and cleanup; see [VM replay](vm/README.md). |
| Droidspaces v7.1.0 | In two separate ARM64 Linux VM boots, the immutable official CLI passed ordinary start → info → run → stop on v1 and v2; actual init membership, seccomp, cap=16, EAGAIN (11), max event 0→1, restored baseline and full cleanup were independently verified. [Replay and captured evidence](vm-droidspaces/ordinary/README.md). Separate minimal guests also passed the CLI controller probe and original upstream-source apply/readback. |
| K60 Pro stock ABI, boot, vendor modules, stress/long-run | Outside these tests; require separate build/hardware evidence |

No K60 Pro connection, runtime package installation, kernel flash,
cgroup mount, or system cgroup modification was performed.

### Explicit destination (Linux v2)

`clone_into.c` tests `clone3(CLONE_INTO_CGROUP)` from a caller outside the destination; this exercises the explicit target `css_set`, a different branch from ordinary `fork()`/`pthread_create()`. Build with recent Linux headers. Only on a disposable test guest with an empty delegated parent and PIDs already enabled for its children, run `clone-into --disposable /path/to/empty/delegated/parent`. It creates one temporary subgroup, confirms target cap=0 rejects, cap=1 charges it and its ancestor, the second creation is refused, then releases/reaps and reuses capacity. An unsupported clone3 or wrong hierarchy is a failure, never a pass.
