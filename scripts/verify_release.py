"""Offline consistency checks, not proof of bootability or origin."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ZIP = 'socrates-hyperos3-5.15.194-droidspaces.zip'
INVENTORY = 'evidence/vendor-module-versions.json'
PIN = 'c506108823b14810c81b35f9b1141fc4e5f509f0ee656ab86acfc9190ed8eec4'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(block)
    return h.hexdigest()


def sha(path):
    with path.open('rb') as f:
        return digest(f)


def load(path):
    return json.loads(path.read_text())


def baseline():
    require(sha(ROOT / INVENTORY) == PIN, 'vendor inventory differs from reviewed baseline')
    lock = load(ROOT / 'config/sources.lock.json')
    device = load(ROOT / 'evidence/device-summary.json')
    require(lock['device'] == device['device'] == 'socrates', 'device mismatch')
    require(lock['kernel']['release'] == device['kernel_release'], 'device release mismatch')
    return lock


def check_abi(report):
    require(report['modules'] == 404, 'expected 404 modules')
    require(type(report['matched_symbols']) is int and report['matched_symbols'] >= 3063,
            'symbol coverage below Run 3')
    for key in ('crc_mismatches', 'unclassified_missing_imports'):
        require(report[key] == [], key)


def verify(folder, archive=None, legacy=False):
    lock = baseline()
    info = load(folder / 'build.json')
    release = lock['kernel']['release']
    require(info['kernel_release'] == release, 'kernel release mismatch')
    require((folder / 'utsrelease.h').read_text().strip() == f'#define UTS_RELEASE "{release}"', 'UTS_RELEASE')
    require(info['sources'] == lock and info['device'] == lock['device'] and info['rom'] == lock['rom'], 'source lock mismatch')
    check_abi(load(folder / 'abi-report.json'))
    files = ['config/device-baseline.config', 'config/droidspaces.config', 'dist/Image']
    files += [str(p.relative_to(ROOT)) for p in (ROOT / 'patches').glob('*.patch')]
    if legacy:
        require(info['ci_run_id'] == '41277137434', 'legacy mode only for Run 3')
        require(sha(folder / 'Image') == 'b58f7c59e1da6144b19f75dce03654a27e3a2067ef35cde32f1e83bccc2f40e4', 'Run 3 Image')
    else:
        files += [INVENTORY, 'dist/abi-report.json', 'dist/Module.symvers', 'dist/kernel.config', 'config/anykernel.sh']
    for name in files:
        p = folder / Path(name).name if name.startswith('dist/') else ROOT / name
        require(info['hashes'][name] == sha(p), f'hash mismatch: {name}')
    config = (folder / 'kernel.config').read_text().splitlines()
    for key in ('CFS_BANDWIDTH', 'CGROUP_PIDS'):
        require(f'# CONFIG_{key} is not set' in config and
                not any(x.startswith(f'CONFIG_{key}=') for x in config), 'stable profile: ' + key)
    if archive is None:
        return
    sums = [f'{sha(p)}  {p.name}' for p in (folder / 'Image', archive / ZIP)]
    require((archive / 'SHA256SUMS').read_text().splitlines() == sums, 'SHA256SUMS')
    if legacy:
        require(sha(archive / ZIP) == '66a36ad7144f1f4dd347acf183b829e5f323682c39a4eb084fe0002715db7b43', 'Run 3 ZIP')
    with zipfile.ZipFile(archive / ZIP) as z:
        require(len(set(z.namelist())) == len(z.namelist()), 'duplicate ZIP entries')
        for name, path in [('Image', folder / 'Image'), ('anykernel.sh', ROOT / 'config/anykernel.sh'), ('build.json', folder / 'build.json')]:
            with z.open(name) as f:
                require(digest(f) == sha(path), 'ZIP mismatch: ' + name)
        require(z.testzip() is None, 'ZIP CRC error')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?', default=ROOT / 'dist')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--baseline', action='store_true')
    mode.add_argument('--before-package', action='store_true')
    mode.add_argument('--legacy-run3', action='store_true')
    mode.add_argument('--archive', type=Path)
    args = parser.parse_args()
    try:
        if args.baseline:
            baseline()
        else:
            verify(args.folder, None if args.before_package else args.archive or args.folder, args.legacy_run3)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.exit(1, f'BLOCK: {exc}\n')
    print('OK: ' + ('baseline' if args.baseline else str(args.folder)))
