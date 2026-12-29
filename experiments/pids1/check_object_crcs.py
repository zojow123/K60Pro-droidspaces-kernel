#!/usr/bin/env python3
"""Verify actual Full-LTO per-object CRC evidence against pinned CPU-1 Run 4.

This is a *target object* gate, not a full Module.symvers/BTF or flash gate.
Only local compiled objects are read; no device, remote CI, or signing actions.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from verify_pids1_abi import parse_config, config_delta, parse_symvers
from verify_release import sha, require, baseline

OBJECTS = (
    'kernel/cgroup/cgroup.o', 'kernel/cgroup/cgroup-v1.o',
    'kernel/cgroup/pids.o', 'kernel/fork.o', 'kernel/sched/core.o',
    'kernel/sched/fair.o', 'kernel/module.o', 'kernel/bpf/cgroup.o',
    'kernel/cgroup/rstat.o', 'mm/memcontrol.o',
)
RUN4_SYMVERS = 'c1593e7286d92740836fee78214cd96760038f48bcd62f503e46618585ae8e4a'
RUN4_CONFIG = '158fdd89135b97d602ec7b7d51529a262cd33b9ff2697bd16a86f756bd454f31'
CLANG_WRAPPER_BLOB = '71b5060640e83419a90c6e6f8f520988b84ed8ab'
CLANG21_BLOB = 'e75bab5e4336b5f6bf824351f3449831b24d21bc'
NM_BLOB = 'cec706880063405a227a66ccd424f9dd44079303'


def git_blob(path):
    """Gitiles content identifier (file blob, rather than transport hash)."""
    h = hashlib.sha1()
    h.update(f'blob {path.stat().st_size}\0'.encode())
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def tool_identity(clang, nm):
    clang21 = clang.parent/'clang-21'
    require(git_blob(clang) == CLANG_WRAPPER_BLOB, 'clang wrapper Gitiles blob mismatch')
    require(git_blob(clang21) == CLANG21_BLOB, 'clang-21 Gitiles blob mismatch')
    require(git_blob(nm) == NM_BLOB, 'llvm-nm Gitiles blob mismatch')
    lines = subprocess.check_output([str(clang), '--version'], text=True).splitlines()
    require(len(lines) >= 1 and 'based on r563880c' in lines[0] and 'clang version 21.0.0' in lines[0], 'wrong compiler identity')
    return {'compiler': [line for line in lines if not line.startswith('InstalledDir:')],
            'clang21_sha256': sha(clang21),
            'clang21_git_blob': CLANG21_BLOB,
            'clang_wrapper_git_blob': CLANG_WRAPPER_BLOB,
            'llvm_nm_sha256': sha(nm),
            'llvm_nm_git_blob': NM_BLOB}


def check_object(out, name, nm, reference, vendor):
    path = out/name
    require(path.is_file() and path.stat().st_size > 4, f'missing target: {name}')
    with path.open('rb') as f:
        require(f.read(4) == b'BC\xc0\xde', f'not LLVM IR bitcode: {name}')
    command_file = path.with_name('.' + path.name + '.cmd')
    lines = command_file.read_text().splitlines()
    line = next((x for x in lines if x.startswith('cmd_' +name+' :=')), '')
    flags = {flag: flag in line.split() for flag in (
        '--target=aarch64-linux-gnu', '-flto', '-fsanitize=cfi')}
    require(all(flags.values()), f'wrong architecture/LTO/CFI command: {name}')
    symbols = subprocess.check_output([str(nm), str(path)], text=True)
    exports = set(re.findall(r'\b__ksymtab_([A-Za-z0-9_]+)$', symbols, re.M))
    crc_file = path.with_name(path.name+'.symversions')
    crcs = {}
    if crc_file.exists():
        for row in crc_file.read_text().splitlines():
            match = re.fullmatch(r'__crc_([A-Za-z0-9_]+) = (0x[0-9a-fA-F]{8});', row)
            require(match, f'malformed CRC line in {name}')
            symbol, crc = match.groups()
            require(symbol not in crcs, f'duplicate CRC: {name} {symbol}')
            crcs[symbol] = crc.lower()
    require(exports == set(crcs), f'export/CRC set mismatch: {name}')
    mismatch = {}
    for symbol, crc in crcs.items():
        old = reference.get(symbol)
        if old is None or old[0] != crc:
            mismatch[symbol] = {'expected': old[0] if old else None, 'actual': crc}
    return {'object': name, 'sha256': sha(path), 'bytes': path.stat().st_size,
            'llvm_ir_bitcode': True, 'compile_flags': flags,
            'symversions_sha256': sha(crc_file) if crc_file.exists() else None,
            'export_count': len(exports),
            'matching': len(exports)-len(mismatch),
            'vendor_imported': sorted(set(crcs)&vendor), 'mismatches': mismatch,
            'crc_values': crcs}


def run(out, run4, clang, nm, result):
    lock = baseline()
    require(sha(run4/'Module.symvers') == RUN4_SYMVERS, 'not pinned Run 4 Module.symvers')
    require(sha(run4/'kernel.config') == RUN4_CONFIG, 'not pinned Run 4 config')
    result['reference_symvers_sha256'] = RUN4_SYMVERS
    result['reference_config_sha256'] = RUN4_CONFIG
    result['candidate_config_sha256'] = sha(out/'.config')
    result['config_delta'] = config_delta(parse_config((run4/'kernel.config').read_text()),
                                           parse_config((out/'.config').read_text()))
    result['compiler_identity'] = tool_identity(clang, nm)
    release = lock['kernel']['release']
    require((out/'include/generated/utsrelease.h').read_text().strip()
            == f'#define UTS_RELEASE "{release}"', 'release mismatch')
    result['uts_release'] = release
    reference = parse_symvers((run4/'Module.symvers').read_text())
    inventory = json.loads((ROOT/'evidence/vendor-module-versions.json').read_text())
    vendor = set().union(*(set(entry) for entry in inventory['modules'].values()))
    result['objects'] = []
    combined = {}
    for name in OBJECTS:
        detail = check_object(out, name, nm, reference, vendor)
        result['objects'].append(detail)
        require(not (set(combined) & set(detail['crc_values'])), 'duplicate symbol in target objects')
        combined.update(detail['crc_values'])
    result['object_count'] = len(result['objects'])
    result['export_count'] = len(combined)
    result['matching'] = sum(o['matching'] for o in result['objects'])
    result['vendor_imported_count'] = len(set(combined) & vendor)
    result['module_layout_crc'] = {
        'candidate': combined.get('module_layout'),
        'reference': reference['module_layout'][0]}
    require(combined.get('module_layout') == reference['module_layout'][0], 'missing/wrong module_layout')
    require(not any(o['mismatches'] for o in result['objects']), 'one or more target CRC mismatches')
    require(result['object_count'] == len(OBJECTS) and result['export_count'] > 0,
            'incomplete target evidence')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for option in ('out', 'run4', 'clang', 'llvm-nm', 'report'):
        ap.add_argument('--'+option, type=Path, required=True)
    args = ap.parse_args()
    result = {'status': 'BLOCK', 'scope': 'Target object LLVM IR compilation and generated genksyms CRCs only; no complete Image, module linker, BTF/KMI, boot, or device validation.'}
    try:
        run(args.out, args.run4, args.clang, args.llvm_nm, result)
        result['status'] = 'PASS_TARGET_OBJECTS_ONLY'
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        # Do not expose command-line paths in deliverables.
        result['reason'] = type(exc).__name__ if isinstance(exc, (OSError, subprocess.CalledProcessError)) else str(exc)
    args.report.write_text(json.dumps(result,indent=2)+'\n')
    print(result['status'])
    return 0 if result['status'].startswith('PASS_') else 1


if __name__ == '__main__':
    raise SystemExit(main())
