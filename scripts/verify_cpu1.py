"""Check the CPU-1 Image-only profile offline. Never flash or sign anything."""
import argparse
import gzip
import subprocess
import sys
import tempfile
from pathlib import Path
from verify_release import ROOT, INVENTORY, baseline, check_abi, load, require, sha

LIMITS = ROOT / 'experiments/limits'


def check_config(config):
    lines = set(config.splitlines())
    for key in ('CFS_BANDWIDTH', 'FAIR_GROUP_SCHED', 'MODVERSIONS', 'DEBUG_INFO_BTF',
                'DEBUG_INFO_BTF_MODULES', 'LTO_CLANG_FULL', 'CFI_CLANG', 'MODULE_SIG_PROTECT'):
        require('CONFIG_' + key + '=y' in lines, key)
    require('# CONFIG_CGROUP_PIDS is not set' in lines and
            not any(line.startswith('CONFIG_CGROUP_PIDS=') for line in lines), 'CGROUP_PIDS')


def embedded(image):
    start = image.index(b'IKCFG_ST') + 8
    return gzip.decompress(image[start:image.index(b'IKCFG_ED', start)])


def verify(d, pinned=False):
    lock = baseline()
    require(not any(p.suffix.lower() == '.zip' for p in d.iterdir()), 'CPU-1 must be Image only')
    names = ('Image', 'Module.symvers', 'kernel.config', 'utsrelease.h', 'compiler.txt',
             'sources.lock.json', 'cpu-sidecar.patch', 'source.patch', 'abi-report.json')
    sums = [f'{sha(d / name)}  {name}' for name in names]
    require(sums == (d / 'SHA256SUMS').read_text().splitlines(), 'checksum list')
    if pinned:
        require(sums == (LIMITS / 'run4.sha256').read_text().splitlines(), 'not the tested Run 4')
    require(sha(d / 'cpu-sidecar.patch') == sha(LIMITS / 'cpu-sidecar.patch'), 'sidecar patch')
    require(load(d / 'sources.lock.json') == lock, 'sources')
    release = lock['kernel']['release']
    require((d / 'utsrelease.h').read_text().strip() == f'#define UTS_RELEASE "{release}"', 'release')
    config = (d / 'kernel.config').read_bytes()
    check_config(config.decode())
    require(embedded((d / 'Image').read_bytes()) == config, 'embedded config')
    report = load(d / 'abi-report.json')
    check_abi(report)
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / 'report.json'
        subprocess.run([sys.executable, str(ROOT / 'scripts/check_module_abi.py'),
                        str(d / 'Module.symvers'), str(ROOT / INVENTORY), '--report', str(fresh)], check=True)
        require(load(fresh) == report, 'ABI report differs from recomputation')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('directory', type=Path)
    ap.add_argument('--run4', action='store_true', help='also pin all nine files to the tested artifact')
    args = ap.parse_args()
    try:
        verify(args.directory, args.run4)
    except (OSError, EOFError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as exc:
        ap.exit(1, f'BLOCK: {exc}\n')
    print('OK: CPU-1' + (' Run 4' if args.run4 else ' profile'))
