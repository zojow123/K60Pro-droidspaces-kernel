#!/usr/bin/env bash
# DEVICE-1 offline only. Full ABI gate MUST be run against original Run 4 locally.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
[[ ${GITHUB_REF:-} == refs/heads/experiment/device-1 && ${GITHUB_EVENT_NAME:-} == workflow_dispatch ]]
compiler="$root/toolchain/clang-r563880c"; src="$root/kernel"; out="$root/out-device1"; dist="$root/dist"
[[ ! -e $out && -s dist/source.patch && -s dist/compiler.txt ]]
printf '%s\n' 'EXPERIMENTAL DEVICE-1: QUARANTINE. Offline ABI/BTF verification still required. No boot image or flash authorization.' > dist/NOT_VERIFIED.txt
test "$(pahole --version)" = v1.25
python3 -B scripts/verify_release.py --baseline
python3 -B experiments/pids1/verify_trees.py --ack "$src" --prepared --toolchain "$compiler"
export ARCH=arm64 LLVM=1 LLVM_IAS=1 PATH="$compiler/bin:$PATH"
export CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_COMPAT=arm-linux-gnueabi-
export KBUILD_BUILD_USER=socrates KBUILD_BUILD_HOST=github-actions KBUILD_BUILD_VERSION=1
export LOCALVERSION=-android13-8 BUILD_NUMBER=15212794
compiler_version=$(clang --version); [[ $compiler_version == *'clang version 21.0.0'* ]]
[[ ${JOBS:-4} =~ ^[1-9][0-9]*$ ]] || { echo 'JOBS must be a positive integer' >&2; exit 2; }
cpu_patch="$root/experiments/limits/cpu-sidecar.patch"; pids_patch="$root/experiments/limits/pids-sidecar.patch"
for p in "$cpu_patch" "$pids_patch"; do patch --directory="$src" --strip=1 --batch --fuzz=0 --forward --dry-run < "$p"; done
# Only now modify the scratch source checkout. Both preimages have been verified.
for p in "$cpu_patch" "$pids_patch"; do patch --directory="$src" --strip=1 --batch --fuzz=0 --forward < "$p"; done
dev_patch="$root/experiments/limits/device1.patch"
patch --directory="$src" -p1 --batch --fuzz=0 --forward < "$dev_patch"
mkdir "$out"
cp config/device-baseline.config "$out/.config"
while IFS= read -r line || [[ -n $line ]]; do
  [[ $line =~ ^CONFIG_([A-Z0-9_]+)=([yn])$ ]] || continue
  k=${BASH_REMATCH[1]}; v=${BASH_REMATCH[2]}; op=-d; [[ $v != y ]] || op=-e
  "$src/scripts/config" --file "$out/.config" "$op" "$k"
done < config/droidspaces.config
"$src/scripts/config" --file "$out/.config" -e CFS_BANDWIDTH -e CGROUP_PIDS -e CGROUP_PIDS_K60_KABI -e CGROUP_DEVICE
kmake() { make -C "$src" O="$out" -j"${JOBS:-4}" "$@"; }
kmake olddefconfig
echo "bd283adf316bd62eb97860bc3edc54e148266ef87cf7ebd2cfaa4c646fb2411b  $out/.config" | sha256sum -c -
cp "$out/.config" "$dist/kernel.config"
"$src/scripts/diffconfig" config/device-baseline.config "$out/.config" > "$dist/config.diff"
cp "$cpu_patch" "$pids_patch" "$dev_patch" "$dist/"
kmake Image modules 2>&1 | tee "$dist/build.log"
cmp "$out/.config" "$dist/kernel.config"
cp "$out/Module.symvers" "$out/include/generated/utsrelease.h" "$out/arch/arm64/boot/Image" "$dist/"
python3 -B scripts/check_module_abi.py "$dist/Module.symvers" evidence/vendor-module-versions.json --report "$dist/abi-report.json"
(cd "$dist" && sha256sum Image Module.symvers kernel.config utsrelease.h compiler.txt sources.lock.json cpu-sidecar.patch pids-sidecar.patch device1.patch source.patch abi-report.json > SHA256SUMS)
