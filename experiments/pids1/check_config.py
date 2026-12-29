#!/usr/bin/env python3
"""Check requested features, guards and, when supplied, exact delta from CPU-1."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
FEATURES = {'CONFIG_CGROUP_PIDS', 'CONFIG_CGROUP_PIDS_K60_KABI'}
GUARDS = {f'CONFIG_{key}' for key in 'CGROUPS FAIR_GROUP_SCHED CFS_BANDWIDTH MODVERSIONS CFI_CLANG LTO_CLANG_FULL DEBUG_INFO_BTF DEBUG_INFO_BTF_MODULES KASAN_HW_TAGS SHADOW_CALL_STACK MODULE_SIG_PROTECT MODULE_SIG'.split()}


def parse(text):
    result = {}
    for line in text.splitlines():
        m = re.fullmatch(r'(CONFIG_\w+)=(.*)', line) or re.fullmatch(r'# (CONFIG_\w+) is not set', line)
        if m:
            key = m[1]
            if key in result:
                raise ValueError(f'duplicate config: {key}')
            result[key] = m[2] if m.lastindex == 2 else 'n'
    return result


def check(candidate, reference=None):
    cfg = parse(candidate)
    required = {**parse((ROOT / 'config/droidspaces.config').read_text()), **dict.fromkeys(FEATURES | GUARDS, 'y')}
    for key, val in required.items():
        if cfg.get(key, 'n') != val:
            raise ValueError(f'{key}: want {val}, got {cfg.get(key)}')
    if reference is not None:
        base = parse(reference)
        delta = {k for k in base.keys() | cfg.keys() if base.get(k, 'n') != cfg.get(k, 'n')}
        if delta != FEATURES or any(base.get(k, 'n') != 'n' for k in FEATURES):
            raise ValueError(f'unexpected config delta vs CPU-1: {sorted(delta)}')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('candidate', type=Path); p.add_argument('--reference', type=Path); a = p.parse_args()
    try:
        check(a.candidate.read_text(), a.reference.read_text() if a.reference else None)
    except (OSError, ValueError) as e:
        p.exit(1, f'BLOCK: {e}\n')
    print('candidate config OK' + ('; exact CPU-1 delta' if a.reference else '; reference not compared'))
