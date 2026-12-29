#!/usr/bin/env bash
# Compile and verify a PIDs *candidate*. This script neither packages nor flashes images.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
action=${1:---full}
[[ $# -le 1 && ( $action == --full || $action == --objects ) ]] || { echo 'usage: build.sh [--full|--objects]' >&2; exit 2; }
compiler="$root/toolchain/clang-r563880c"; src="$root/kernel"; out="$root/out-pids1"; dist="$root/dist-pids1"
[[ ! -e $out && ! -e $dist ]] || { echo 'Use a fresh prepared worktree; never reuse stable/CPU/PIDs outputs.' >&2; exit 1; }
[[ -x $compiler/bin/clang && -s dist/source.patch && -s dist/compiler.txt ]] || { echo 'Prepare a clean worktree with scripts/prepare.sh first.' >&2; exit 1; }
if [[ $action == --full && -z ${PIDS1_RUN4:-} ]]; then
  echo 'Set PIDS1_RUN4 to an extracted, original CPU-1 Run 4 dist (nine pinned files) for the required ABI gate.' >&2; exit 1
fi
if [[ $action == --full ]]; then
  python3 -B scripts/verify_cpu1.py "$PIDS1_RUN4" --run4
fi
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
mkdir "$out" "$dist"
cp config/device-baseline.config "$out/.config"
while IFS= read -r line || [[ -n $line ]]; do
  [[ $line =~ ^CONFIG_([A-Z0-9_]+)=([yn])$ ]] || continue
  k=${BASH_REMATCH[1]}; v=${BASH_REMATCH[2]}; op=-d; [[ $v != y ]] || op=-e
  "$src/scripts/config" --file "$out/.config" "$op" "$k"
done < config/droidspaces.config
"$src/scripts/config" --file "$out/.config" -e CFS_BANDWIDTH -e CGROUP_PIDS -e CGROUP_PIDS_K60_KABI
kmake() { make -C "$src" O="$out" -j"${JOBS:-4}" "$@"; }
kmake olddefconfig
ref_args=()
if [[ -n ${PIDS1_RUN4:-} ]]; then ref_args=(--reference "$PIDS1_RUN4/kernel.config"); fi
python3 -B experiments/pids1/check_config.py "$out/.config" "${ref_args[@]}"
cp "$out/.config" "$dist/kernel.config"; "$src/scripts/diffconfig" config/device-baseline.config "$out/.config" > "$dist/config.diff"
cp dist/{compiler.txt,source.patch,sources.lock.json} "$cpu_patch" "$pids_patch" "$dist/"
if [[ $action == --objects ]]; then
  kmake kernel/cgroup/cgroup.o kernel/cgroup/cgroup-v1.o kernel/cgroup/pids.o kernel/fork.o kernel/sched/core.o kernel/sched/fair.o kernel/module.o kernel/bpf/cgroup.o kernel/cgroup/rstat.o mm/memcontrol.o 2>&1 | tee "$dist/objects.log"
  if [[ -n ${PIDS1_RUN4:-} ]]; then
    probe="$root/.cache/pids1-layout-probe"
    python3 -B experiments/pids1/emit_layout_assertions.py --run4 "$PIDS1_RUN4" --out "$probe"
    kmake M="$probe" pids1_layout_probe.o
    python3 -B experiments/pids1/check_object_crcs.py --out "$out" --run4 "$PIDS1_RUN4" \
      --clang "$compiler/bin/clang" --llvm-nm "$compiler/bin/llvm-nm" --report "$dist/target-object-crcs.json"
  fi
  echo 'ARM64 translation units compiled only; no linked stock kernel or whole-image ABI/device acceptance.'; exit 0
fi
kmake Image modules 2>&1 | tee "$dist/build.log"
cmp "$out/.config" "$dist/kernel.config"
cp "$out/Module.symvers" "$out/include/generated/utsrelease.h" "$out/arch/arm64/boot/Image" "$dist/"
python3 -B scripts/check_module_abi.py "$dist/Module.symvers" evidence/vendor-module-versions.json --report "$dist/abi-report.json"
(cd "$dist" && sha256sum Image Module.symvers kernel.config utsrelease.h compiler.txt sources.lock.json cpu-sidecar.patch pids-sidecar.patch source.patch abi-report.json > SHA256SUMS)
python3 -B scripts/verify_pids1_abi.py --candidate "$dist" --run4 "$PIDS1_RUN4" --report "$dist/pids1-abi-gate.json"
echo 'Image-only candidate passed offline ABI gate. No device test or flash authorization implied.'
