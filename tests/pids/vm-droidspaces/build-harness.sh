#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Pure local cross-build; no installation or network. Supply official pinned
# Droidspaces source, LLVM/cross libc from an independently verified toolchain.
set -euo pipefail
src=$(realpath "${1:?pinned Droidspaces source}")
cc=$(realpath "${2:?AArch64-capable clang executable}")
sysroot=$(realpath "${3:?ARM64 glibc sysroot}")
gcc_lib=$(realpath "${4:?ARM64 cross GCC runtime lib directory}")
out=${5:?output binary}
here=$(dirname "$(realpath "$0")")
test "$(git -C "$src" rev-parse HEAD)" = 4344dc5fc4ab981f1cf2df54c93bf32a6ebbdc85
git -C "$src" diff --exit-code HEAD -- src >/dev/null
"$cc" --target=aarch64-linux-gnu --sysroot="$sysroot" \
 -B"$gcc_lib" -B"$sysroot/lib" -L"$gcc_lib" -L"$sysroot/lib" -fuse-ld=lld \
 -static -pthread -ffunction-sections -fdata-sections -Wl,--gc-sections -O2 \
 -I "$src/src/include" "$here/harness.c" "$src/src/cgroup.c" \
 "$src/src/utils.c" "$src/src/pid.c" "$src/src/android/android.c" -o "$out"
