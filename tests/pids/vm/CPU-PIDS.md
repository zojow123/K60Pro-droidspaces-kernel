# CPU-1 + PIDs combined regression (generic ARM64 guest)

This is an additional test of the same completed generic ARM64 QEMU kernel from README.md. It boots two independent memory-only guests. It uses **no physical device, guest network, guest disks or shared folders**, and does not replace the product kernel ABI gate.

Build the one-task worker using an authenticated Linux AArch64 static toolchain:

```sh
aarch64-linux-gnu-gcc -O2 -std=c11 -Wall -Wextra -Werror -static \
    cpu-pids-worker.c -o /absolute/path/cpu-pids-worker.arm64
bash make-guest-root.sh /absolute/path/new-combined-rootfs /absolute/path/static-arm64-busybox \
    /absolute/path/cpu-pids-worker.arm64 guest-init-cpu-pids.sh /absolute/path/combined.cpio.gz
bash run-guest.sh qemu-system-aarch64 /absolute/path/new-guest-output/arch/arm64/boot/Image \
    /absolute/path/combined.cpio.gz /absolute/path/new-combined-logs
```

Each run sets and verifies parent/leaf PIDs cap=1 and CPU period=100000 µs; parent quota=50000 µs and leaf quota=25000 µs. v1 mounts cpu,pids jointly; v2 enables +cpu +pids. The leaf contains exactly one finite worker. It attempts one additional fork, requiring EAGAIN, and executes an ordinary bounded 1.2-second monotonic-clock workload (4-second alarm as a second bound) under the quotas. The parent requires increasing `cpu.stat nr_throttled` and `pids.events max`, waits for both current counts to recover to zero, then removes/unmounts the groups and powers off. A 120-second QEMU timeout bounds the whole test. If the cap is ineffective, the one unexpected child exits, is reaped, and the test fails.

Observed on QEMU 10.0.13 TCG with two simulated CPUs, using the exact PIDs sidecar patch `cf7e19fc8637298454c39bd96da1d9b906945f75be063bc17e8128a0702b7292`:

| Mode | Quota parent / leaf | PIDs parent / leaf | Leaf nr_throttled | Leaf pids.events max | Result |
|---|---:|---:|---:|---:|---|
| v1 | 50000 / 25000 | 1 / 1 | 0 → 15 | 0 → 1 | PASS |
| v2 | 50000 / 25000 | 1 / 1 | 0 → 14 | 0 → 1 | PASS |

Both QEMU boots exited normally with no warning/BUG/panic markers. This demonstrates CPU bandwidth throttling and PIDs rejection in the same group, not a precision measurement of physical CPU performance, device KMI, or a claim that Droidspaces full start was tested.
