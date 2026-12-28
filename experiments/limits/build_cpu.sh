#!/usr/bin/env bash
# Isolated experimental tree only. No AK3 packaging, no changes to the stable gate.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
export ARCH=arm64 LLVM=1 LLVM_IAS=1
export PATH="$root/toolchain/clang-r563880c/bin:$PATH"
export CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_COMPAT=arm-linux-gnueabi-
export KBUILD_BUILD_USER=socrates KBUILD_BUILD_HOST=github-actions KBUILD_BUILD_VERSION=1
export LOCALVERSION=-android13-8 BUILD_NUMBER=15212794
[[ ! -e out && ! -e dist/Image && -x toolchain/clang-r563880c/bin/clang ]]
clang --version | grep -F 'clang version 21.0.0'
python3 scripts/verify_release.py --baseline
patchfile=experiments/limits/cpu-sidecar.patch
(cd kernel && patch --batch --fuzz=0 -p1 < "$root/$patchfile")
cp "$patchfile" dist/
mkdir out
cp config/device-baseline.config out/.config
while IFS= read -r item || [[ -n $item ]]; do
  [[ $item =~ ^CONFIG_([A-Z0-9_]+)=([yn])$ ]] || continue
  name=${BASH_REMATCH[1]}; val=${BASH_REMATCH[2]}
  op=-d; if [[ $val == y ]]; then op=-e; fi
  kernel/scripts/config --file out/.config "$op" "$name"
done < config/droidspaces.config
kernel/scripts/config --file out/.config -e CFS_BANDWIDTH -d CGROUP_PIDS
kmake() { make -C kernel O="$root/out" -j"${JOBS:-$(nproc)}" "$@"; }
kmake olddefconfig
cp out/.config dist/kernel.config
kernel/scripts/diffconfig config/device-baseline.config out/.config >dist/config.diff
python3 - <<'PY'
from pathlib import Path
import re
cfg = set(Path('out/.config').read_text().splitlines())
need = {line for line in Path('config/droidspaces.config').read_text().splitlines() if re.fullmatch('CONFIG_[A-Z0-9_]+=[yn]', line)}
need.update('CONFIG_'+n+'=y' for n in 'CFS_BANDWIDTH FAIR_GROUP_SCHED LTO_CLANG_FULL CFI_CLANG MODVERSIONS DEBUG_INFO_BTF DEBUG_INFO_BTF_MODULES KASAN_HW_TAGS SHADOW_CALL_STACK MODULE_SIG_PROTECT MODULE_SIG'.split())
need.add('CONFIG_CGROUP_PIDS=n')
missing = [i for i in need if (i if i.endswith('=y') else '# '+i[:-2]+' is not set') not in cfg]
if missing: raise SystemExit('Config mismatch: '+str(missing))
PY
kmake Image modules 2>&1 | tee dist/build.log
cmp out/.config dist/kernel.config
cp out/Module.symvers out/include/generated/utsrelease.h dist/
python3 - <<'PY'
import json,pathlib
release = json.load(open('config/sources.lock.json'))['kernel']['release']
if pathlib.Path('dist/utsrelease.h').read_text().strip() != f'#define UTS_RELEASE "{release}"':
    raise SystemExit('UTS_RELEASE mismatch')
PY
python3 scripts/check_module_abi.py dist/Module.symvers evidence/vendor-module-versions.json --report dist/abi-report.json
python3 - <<'PY'
from scripts.verify_release import check_abi, load, ROOT
check_abi(load(ROOT / 'dist/abi-report.json'))
PY
cp out/arch/arm64/boot/Image dist/Image
(cd dist && sha256sum Image Module.symvers kernel.config utsrelease.h compiler.txt sources.lock.json cpu-sidecar.patch source.patch abi-report.json > SHA256SUMS)
