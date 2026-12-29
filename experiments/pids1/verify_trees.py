#!/usr/bin/env python3
"""Verify a pinned Git tree without cloning history or trusting filenames/version strings."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ACK = '31181efd61d6fdb9875093eb33bc299c4a3618b3'  # git tree at bce84c40a40be5a627fa563399c00689829c705a
SCHED = 'include/linux/sched.h'


def digest(kind, size):
    h = hashlib.sha1()  # Git object ID for compatibility with the upstream project
    h.update(f'{kind} {size}\0'.encode('ascii'))
    return h


def blob(path, size=None):
    if size is None:
        data = os.fsencode(os.readlink(path))
        h = digest('blob', len(data)); h.update(data)
    else:
        h = digest('blob', size)
        with path.open('rb') as stream:
            for part in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(part)
    return h.digest()


def tree(root, *, replace=None, ignore=frozenset(), relative=''):
    replace = {} if replace is None else replace
    entries = []
    for path in root.iterdir():
        name = os.fsencode(path.name)
        rel = relative + '/' + path.name if relative else path.name
        if rel in ignore:
            continue
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            mode, sort = b'40000', name + b'/'
            obj = tree(path, replace=replace, ignore=ignore, relative=rel)
            if obj is None:  # Git does not track empty directories
                continue
        elif stat.S_ISLNK(info.st_mode):
            mode, sort, obj = b'120000', name, blob(path)
        elif stat.S_ISREG(info.st_mode):
            mode, sort = (b'100755' if info.st_mode & stat.S_IXUSR else b'100644'), name
            other = replace.get(rel, path)
            obj = blob(other, other.stat().st_size)
        else:
            raise ValueError(f'unexpected non-file {rel}')
        entries.append((sort, mode + b' ' + name + b'\0' + obj))
    if not entries:
        return None
    data = b''.join(item for _, item in sorted(entries)); h = digest('tree', len(data)); h.update(data)
    return h.digest()


def checked(path, expected, **kw):
    result = tree(path, **kw)
    actual = result.hex() if result else '(empty)'
    if actual != expected:
        raise ValueError(f'{path.name} tree {actual} != pinned {expected}')
    return actual


def verify_ack(path, prepared=False):
    overrides = {}; ignore = {'.git'}
    if prepared:
        cache = ROOT / '.cache/sched.h.original'
        if not cache.is_file():
            raise ValueError('missing scripts/prepare.sh cached preimage')
        # Recompute the one allowed source modification, and verify the precise release suffix.
        patch = ROOT / 'patches/0001-sysvipc-kabi-padding-6-7-8.patch'
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / SCHED
            candidate.parent.mkdir(parents=True)
            candidate.write_bytes(cache.read_bytes())
            with patch.open('rb') as fd:
                subprocess.run(['git', 'apply', '--whitespace=nowarn', '-'], cwd=directory, stdin=fd, check=True)
            if candidate.read_bytes() != (path / SCHED).read_bytes():
                raise ValueError('prepared SYSVIPC source differs from pinned patch')
        release = json.loads((ROOT / 'config/sources.lock.json').read_text())['kernel']['scmversion']
        if (path / '.scmversion').read_bytes() != (release + '\n').encode():
            raise ValueError('wrong .scmversion')
        overrides[SCHED] = cache; ignore.add('.scmversion')
    return checked(path, ACK, replace=overrides, ignore=ignore)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ack', type=Path)
    parser.add_argument('--prepared', action='store_true', help='allow only the verified prepare.sh SYSVIPC patch and release marker')
    parser.add_argument('--toolchain', type=Path)
    args = parser.parse_args()
    if not (args.ack or args.toolchain) or args.prepared and not args.ack:
        parser.error('specify --ack [--prepared] and/or --toolchain')
    try:
        if args.ack:
            print('ACK source tree OK:', verify_ack(args.ack, args.prepared))
        if args.toolchain:
            lock = json.loads((ROOT / 'config/sources.lock.json').read_text())['toolchain']
            print('Android compiler tree OK:', checked(args.toolchain, lock['tree'], ignore={'.git'}))
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        parser.exit(1, f'BLOCK: {e}\n')


if __name__ == '__main__':
    main()
