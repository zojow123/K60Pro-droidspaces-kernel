#!/usr/bin/env python3
"""Compare BTF struct/union layouts for two kernel BTF blobs or Image files.

This is a bounded diagnostic, not a proof of type equivalence: referred named
struct/union types are compared by name/size only below the root; enums,
bitfields, arrays, function prototypes, alignment and code are not certified.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import struct
from pathlib import Path

MAGIC = b'\x9f\xeb\x01\x00\x18\x00\x00\x00'


class BtfError(ValueError):
    pass


def extract(raw: bytes) -> bytes:
    if len(raw) < 24:
        raise BtfError('file too short')
    pos = raw.find(MAGIC)
    if pos < 0:
        raise BtfError('BTF header magic not found')
    if len(raw) < pos + 24:
        raise BtfError('truncated BTF header')
    hdr_len, type_off, type_len, str_off, str_len = struct.unpack_from('<5I', raw, pos + 4)
    if hdr_len < 24:
        raise BtfError('invalid BTF header offsets')
    end = pos + hdr_len + max(type_off + type_len, str_off + str_len)
    if end > len(raw):
        raise BtfError('truncated BTF payload')
    return raw[pos:end]


def parse(raw: bytes) -> tuple[str, int, dict[tuple[int, str], set[tuple]]]:
    raw = extract(raw)
    hdr_len, type_off, type_len, str_off, str_len = struct.unpack_from('<5I', raw, 4)
    if hdr_len != 24 or type_off + type_len > len(raw) - 24 or str_off + str_len > len(raw) - 24:
        raise BtfError('unsupported BTF header')
    end = 24 + type_off + type_len
    strings = raw[24 + str_off:24 + str_off + str_len]

    def string(offset: int) -> str:
        if not 0 <= offset < len(strings):
            raise BtfError('bad string offset')
        stop = strings.find(b'\0', offset)
        if stop < 0:
            raise BtfError('unterminated string')
        return strings[offset:stop].decode('utf-8', 'strict')

    types = [(0, 'void', 0, False, ())]
    pos = 24 + type_off
    while pos < end:
        if pos + 12 > end:
            raise BtfError('truncated type record')
        name_off, info, size = struct.unpack_from('<III', raw, pos)
        pos += 12
        kind, vlen = (info >> 24) & 31, info & 0xffff
        words = {1: 1, 3: 3, 4: 3 * vlen, 5: 3 * vlen, 6: 2 * vlen, 13: 2 * vlen,
                 14: 1, 15: 3 * vlen, 17: 1, 19: 3 * vlen}.get(kind, 0)
        if kind not in set(range(1, 20)):
            raise BtfError(f'unsupported BTF kind {kind}')
        if pos + words * 4 > end:
            raise BtfError('truncated type payload')
        payload = struct.unpack_from(f'<{words}I', raw, pos)
        pos += words * 4
        types.append((kind, string(name_off), size, bool(info >> 31), payload))
    if pos != end:
        raise BtfError('type table size mismatch')

    def signature(type_id: int, seen: tuple[int, ...] = ()) -> tuple:
        if not 0 <= type_id < len(types):
            raise BtfError('bad type id')
        kind, name, size, flag, fields = types[type_id]
        if type_id in seen:
            return ('recursive', name)
        child = lambda ref: signature(ref, seen + (type_id,))
        if kind in (4, 5):
            if name and seen:
                return (kind, name, size)
            members = tuple((string(fields[j]), fields[j + 2] & 0xffffff if flag else fields[j + 2],
                             fields[j + 2] >> 24 if flag else 0, child(fields[j + 1]))
                            for j in range(0, len(fields), 3))
            return (kind, name, size, members)
        if kind == 3:
            return (3, child(fields[0]), fields[2])
        if kind == 2:
            return (2,)
        if kind in (8, 9, 10, 11, 18):
            return (kind, name, child(size))
        return (kind, name, size if kind in (1, 6, 16, 19) else None)

    layouts: dict[tuple[int, str], set[tuple]] = collections.defaultdict(set)
    for index, (kind, name, *_rest) in enumerate(types):
        if kind in (4, 5) and name:
            layouts[(kind, name)].add(signature(index))
    return hashlib.sha256(raw).hexdigest(), len(raw), layouts


def compare_bytes(old_raw: bytes, new_raw: bytes) -> dict:
    old_sha, old_size, a = parse(old_raw)
    new_sha, new_size, b = parse(new_raw)
    common = a.keys() & b.keys()
    changed = sorted(name for kind, name in common if a[(kind, name)] != b[(kind, name)])
    names = lambda keys: sorted(name for kind, name in keys)
    selected = {}
    for name in sorted({n for _, n in a.keys() | b.keys()}):
        rows = []
        for table in (a, b):
            rows.append([[s[2], len(s[3])] for s in table.get((4, name), set())])
        selected[name] = rows
    return {'old': {'sha256': old_sha, 'bytes': old_size}, 'new': {'sha256': new_sha, 'bytes': new_size},
            'common': len(common), 'changed': changed, 'added': names(b.keys() - a.keys()),
            'removed': names(a.keys() - b.keys()), 'selected': selected}


def compare(old: Path, new: Path) -> dict:
    return compare_bytes(old.read_bytes(), new.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--type', action='append', dest='types', default=[],
                        help='struct to print; repeat or omit to omit selected detail')
    args = parser.parse_args()
    try:
        data = compare(args.old, args.new)
    except (OSError, struct.error, UnicodeDecodeError, BtfError) as exc:
        parser.exit(1, f'BTF error: {exc}\n')
    data['selected'] = {k: data['selected'][k] for k in args.types if k in data['selected']}
    text = json.dumps(data, indent=2, ensure_ascii=False) + '\n'
    if args.output:
        args.output.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
