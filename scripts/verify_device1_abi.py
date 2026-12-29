#!/usr/bin/env python3
"""Offline DEVICE-1 ABI regression gate against the exact tested CPU-1 Run 4.

A pass establishes only the checks in the report, never boot or runtime safety.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from verify_release import ROOT, INVENTORY, baseline, check_abi, load, require, sha
from verify_cpu1 import embedded, verify as verify_cpu1

BASELINE_BTF_SHA = '61a39f1159414bc0b48b37ffdf6be00aa1626931460a9c1d31ac688e75603ea3'
BASELINE_EXPORTS = 15469  # Run 4 Module.symvers: 15459 vmlinux + 10 mm/zsmalloc
BASELINE_VMLINUX_EXPORTS = 15459
# Prior CPU-1 notes report this number for common named layouts. The parser
# below may count duplicates differently, so this is informational only.
HISTORICAL_COMMON_LAYOUTS = 10618
LAYOUT_HEADER = struct.Struct('<HBB5I')
TYPE_HEADER = struct.Struct('<III')
BTF_MAGIC = b'\x9f\xeb\x01\x00\x18\x00\x00\x00'
FILES = {
    'Image', 'Module.symvers', 'kernel.config', 'utsrelease.h', 'compiler.txt',
    'sources.lock.json', 'cpu-sidecar.patch', 'source.patch',
    'pids-sidecar.patch', 'device1.patch', 'abi-report.json'
}
CAPABILITIES = ('CGROUP_DEVICE', 'CFS_BANDWIDTH', 'CGROUP_PIDS', 'CGROUP_PIDS_K60_KABI', 'FAIR_GROUP_SCHED',
                'MODVERSIONS', 'DEBUG_INFO_BTF', 'DEBUG_INFO_BTF_MODULES',
                'LTO_CLANG_FULL', 'CFI_CLANG', 'KASAN_HW_TAGS',
                'SHADOW_CALL_STACK', 'MODULE_SIG_PROTECT', 'MODULE_SIG', 'IKCONFIG')


def parse_config(text):
    values = {}
    for line in text.splitlines():
        m = re.fullmatch(r'(CONFIG_[A-Z0-9_]+)=(.*)', line)
        v = m.group(2) if m else 'n'
        m = m or re.fullmatch(r'# (CONFIG_[A-Z0-9_]+) is not set', line)
        if not m:
            continue
        require(m.group(1) not in values, f'duplicate config: {m.group(1)}')
        values[m.group(1)] = v
    return values


def config_delta(reference, candidate):
    for name in CAPABILITIES:
        require(candidate.get('CONFIG_' + name) == 'y', 'required: ' + name)
    changed = {key: [reference.get(key), candidate.get(key)]
               for key in sorted(reference.keys() | candidate.keys())
               if reference.get(key) != candidate.get(key)}
    require(changed == {'CONFIG_CGROUP_DEVICE': ['n', 'y'], 'CONFIG_CGROUP_PIDS': ['n', 'y'], 'CONFIG_CGROUP_PIDS_K60_KABI': [None, 'y']},
            f'unexpected config changes: {changed}')
    return changed


def parse_symvers(text):
    entries = {}
    for line in text.splitlines():
        fields = line.split()
        require(len(fields) in (4, 5), f'malformed Module.symvers: {line[:120]}')
        crc, name, module, export = fields[:4]
        require(bool(re.fullmatch(r'0x[0-9a-fA-F]{8}', crc)), f'bad CRC: {name}')
        require(name not in entries, f'duplicate export name: {name}')
        entries[name] = (crc.lower(), module, export, fields[4] if len(fields) == 5 else '')
    require(entries, 'empty Module.symvers')
    return entries


def compare_exports(old, new):
    shared = old.keys() & new.keys()
    return {
        'reference_count': len(old),
        'candidate_count': len(new),
        'removed': sorted(old.keys() - new.keys()),
        'added': sorted(new.keys() - old.keys()),
        'changed': {name: [old[name], new[name]] for name in sorted(shared)
                    if old[name] != new[name]}
    }


def btf_extent(data, pos=0):
    require(pos >= 0 and pos + LAYOUT_HEADER.size <= len(data), 'short BTF header')
    magic, version, flags, header, toff, tlen, soff, slen = LAYOUT_HEADER.unpack_from(data, pos)
    require((magic, version, flags, header) == (0xeb9f, 1, 0, 24), 'BTF little-endian v1 header')
    require(toff == 0 and tlen > 0 and tlen % 4 == 0 and soff >= tlen and slen > 0,
            'bad BTF ranges')
    end = pos + header + soff + slen
    require(end <= len(data), 'BTF extends past input')
    require(data[pos + header + soff] == 0 and data[end - 1] == 0, 'invalid BTF string table')
    return end


class BTF:
    """Canonical direct layout signatures, independent of numeric BTF type IDs."""
    # Extra body size by kind, then bytes per vlen. BTF v1 kinds 1..19.
    SHAPES = {
        1: (4, 0), 2: (0, 0), 3: (12, 0), 4: (0, 12), 5: (0, 12),
        6: (0, 8), 7: (0, 0), 8: (0, 0), 9: (0, 0), 10: (0, 0),
        11: (0, 0), 12: (0, 0), 13: (0, 8), 14: (4, 0),
        15: (0, 12), 16: (0, 0), 17: (4, 0), 18: (0, 0), 19: (0, 12),
    }

    def __init__(self, data):
        require(btf_extent(data) == len(data), 'trailing BTF bytes')
        _, _, _, hdr, toff, tlen, soff, slen = LAYOUT_HEADER.unpack_from(data)
        self.strings = data[hdr + soff:hdr + soff + slen]
        self.names = {0: ''}
        self.types = [None]  # type ID 0 is void
        self.memo = {}
        pos = hdr + toff
        end = pos + tlen
        while pos < end:
            require(pos + TYPE_HEADER.size <= end, 'short BTF type')
            n, info, size = TYPE_HEADER.unpack_from(data, pos)
            pos += TYPE_HEADER.size
            kind, vlen, flag = (info >> 24) & 31, info & 65535, info >> 31
            require(kind in self.SHAPES and not (info & 0x60ff0000), 'unknown BTF type kind/flags')
            base, stride = self.SHAPES[kind]
            size_body = base + stride * vlen
            require(pos + size_body <= end, 'short BTF extra data')
            body = struct.unpack_from('<' + 'I' * (size_body // 4), data, pos) if size_body else ()
            pos += size_body
            self.types.append((kind, self.string(n), size, vlen, flag, body))
        require(pos == end and len(self.types) > 1, 'invalid BTF types')

    def string(self, offset):
        if offset not in self.names:
            require(0 < offset < len(self.strings), 'BTF string offset')
            stop = self.strings.find(b'\0', offset)
            require(stop >= offset, 'BTF unterminated string')
            self.names[offset] = self.strings[offset:stop].decode('utf-8', 'strict')
        return self.names[offset]

    def type(self, index):
        require(0 <= index < len(self.types), f'invalid BTF type ID {index}')
        return self.types[index]

    def fingerprint(self, index, stack=()):
        if index == 0:
            return ('void',)
        if index in stack:
            # Structural cycles are represented without numeric IDs.
            k, name, size, _, _, _ = self.type(index)
            return ('cycle', k, name, size if k in (4, 5) else 0)
        k, name, size, vl, fl, body = self.type(index)
        if k in (4, 5) and name:
            return ('aggregate-ref', k, name, size)
        if k in (6, 19):
            # Layout (size/sign/name), not individual enum values.
            return ('enum', k, name, size, fl)
        stack = stack + (index,)
        require(len(stack) <= 128, 'excessive BTF type nesting')
        if k == 1:
            return ('integer', name, size, body[0])
        if k == 2:
            # Pointer itself is arm64-wide. Target identity detects changed field types.
            return ('pointer', self.fingerprint(size, stack))
        if k == 3:
            return ('array', body[2], self.fingerprint(body[0], stack),
                    self.fingerprint(body[1], stack))
        if k in (4, 5):
            return self.record(index, stack)
        if k == 7:
            return ('forward', name, fl)
        if k in (8, 9, 10, 11, 18):
            return ('modifier', k, name, self.fingerprint(size, stack))
        if k == 12:
            return ('function', name, self.fingerprint(size, stack))
        if k == 13:
            return ('prototype', self.fingerprint(size, stack),
                    tuple(self.fingerprint(body[2*i+1], stack) for i in range(vl)))
        if k == 16:
            return ('float', name, size)
        raise ValueError(f'non-field BTF kind {k}')

    def record(self, index, stack=()):
        k, name, size, vl, fl, body = self.type(index)
        require(k in (4, 5), 'not an aggregate')
        members = []
        for offset in range(0, len(body), 3):
            field, target, packed_offset = body[offset:offset+3]
            bit_offset = packed_offset & 0xffffff if fl else packed_offset
            bits = packed_offset >> 24 if fl else 0
            members.append((self.string(field), bit_offset, bits,
                            self.fingerprint(target, stack)))
        return ('aggregate', k, name, size, tuple(members))

    def layouts(self):
        layouts = collections.defaultdict(set)
        for index, item in enumerate(self.types[1:], 1):
            k, name, *_ = item
            if k not in (4, 5) or not name:
                continue
            signature = self.record(index, (index,))
            digest = hashlib.sha256(repr(signature).encode()).hexdigest()
            layouts[('struct' if k == 4 else 'union') + ' ' + name].add(digest)
        require(layouts, 'BTF contains no named layouts')
        return layouts


def find_btf(image, raw=None, expected_sha=None):
    # If an external raw BTF is supplied, ensure it is actually present in
    # the Image; a separate vmlinux file alone cannot establish binding.
    if raw is not None:
        require(image.find(raw) >= 0, 'raw BTF not contained in Image')
        require(expected_sha is None or hashlib.sha256(raw).hexdigest() == expected_sha,
                'pinned reference BTF SHA256')
        return raw, BTF(raw)
    candidates = []
    pos = -1
    while True:
        pos = image.find(BTF_MAGIC, pos + 1)
        if pos < 0:
            break
        try:
            end = btf_extent(image, pos)
            data = image[pos:end]
            if expected_sha is not None and hashlib.sha256(data).hexdigest() != expected_sha:
                continue
            parsed = BTF(data)
            # Require real named records; filter random valid-looking bytes.
            if not any(x[0] in (4, 5) and x[1] for x in parsed.types[1:]):
                continue
            candidates.append((data, parsed))
        except (UnicodeError, ValueError, struct.error):
            continue
    require(len(candidates) == 1, f'expected one Image BTF match, found {len(candidates)}')
    return candidates[0]


def public_subsystem_ids(btf):
    """Expose value changes that aggregate/enum *layout* checking cannot catch."""
    enums = [x for x in btf.types[1:] if x[0] == 6 and x[1] == 'cgroup_subsys_id']
    require(len(enums) == 1, 'public cgroup_subsys_id enum missing or ambiguous')
    body = enums[0][5]
    return [(btf.string(body[i]), body[i+1]) for i in range(0,len(body),2)]


def compare_layouts(old, new):
    # Dedup identical named records; retain multiple variants for names
    # shared by distinct translation units. No old variant may disappear,
    # and no existing name may acquire a new variant.
    common = old.keys() & new.keys()
    return {
        'reference_names': len(old), 'candidate_names': len(new),
        'reference_variants': sum(map(len, old.values())),
        'candidate_variants': sum(map(len, new.values())),
        'common_names': len(common),
        'removed': sorted(old.keys() - new.keys()),
        'added': sorted(new.keys() - old.keys()),
        'changed': {name: [sorted(old[name]), sorted(new[name])]
                    for name in sorted(common) if old[name] != new[name]}
    }


def verify_manifest(directory, required):
    seen = set()
    for line in (directory / 'SHA256SUMS').read_text().splitlines():
        m = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_.-]+)', line)
        require(m is not None, f'invalid manifest line {line[:120]}')
        digest, name = m.groups()
        path = directory / name
        require(name not in seen and name not in ('.', '..', 'SHA256SUMS'), 'manifest duplicate/reserved file')
        require(not path.is_symlink() and path.is_file(), f'unsafe/missing file {name}')
        require(sha(path) == digest, f'SHA256 mismatch {name}')
        seen.add(name)
    require(required == seen, f'missing/extra manifest entries: {sorted(required ^ seen)}')
    return sorted(seen)


def main_gate(candidate, run4, report, raw_baseline=None, raw_candidate=None):
    lock = baseline()
    require(candidate.resolve() != run4.resolve(), 'candidate and reference must be distinct')
    require(not any(path.suffix.lower() == '.zip' for path in candidate.iterdir()),
            'DEVICE-1 must not produce a flash ZIP')
    verify_cpu1(run4, pinned=True)
    report['reference_run4_verified'] = True
    report['candidate_manifest'] = verify_manifest(candidate, FILES)
    require(load(candidate / 'sources.lock.json') == lock, 'source lock')
    for name in ('cpu-sidecar.patch', 'source.patch'):
        require(sha(candidate / name) == sha(run4 / name), name + ' differs from pinned Run 4')
    layout_patch = ROOT / 'experiments/limits/pids-sidecar.patch'
    require(sha(candidate / 'pids-sidecar.patch') == sha(layout_patch), 'PIDs patch differs from repository')
    require(sha(candidate/'device1.patch') == sha(ROOT/'experiments/limits/device1.patch'), 'DEVICE patch mismatch')
    old_compiler = [l for l in (run4/'compiler.txt').read_text().splitlines()
                    if not l.startswith('InstalledDir:')]
    new_compiler = [l for l in (candidate/'compiler.txt').read_text().splitlines()
                    if not l.startswith('InstalledDir:')]
    require(old_compiler == new_compiler, 'compiler identity differs from pinned Run 4')
    release = lock['kernel']['release']
    require((candidate/'utsrelease.h').read_text().strip() == f'#define UTS_RELEASE "{release}"',
            'stock UTS_RELEASE mismatch')
    image = (candidate/'Image').read_bytes()
    config = (candidate/'kernel.config').read_bytes()
    require(b'Linux version ' + release.encode('ascii') + b' ' in image, 'stock release absent from Image banner')
    require(embedded(image) == config, 'candidate embedded IKCONFIG mismatch')
    report['config_delta'] = config_delta(parse_config((run4/'kernel.config').read_text()),
                                         parse_config(config.decode()))
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp)/'abi.json'
        subprocess.run([sys.executable, str(ROOT/'scripts/check_module_abi.py'),
                        str(candidate/'Module.symvers'), str(ROOT/INVENTORY),
                        '--report', str(fresh)], check=False)
        # Read the recomputed report even for a failing checker.
        actual = load(fresh)
        report['vendor_abi'] = actual
        require(actual == load(candidate/'abi-report.json'), 'candidate ABI report differs from recomputation')
    old_symbols = parse_symvers((run4/'Module.symvers').read_text())
    new_symbols = parse_symvers((candidate/'Module.symvers').read_text())
    report['exports'] = compare_exports(old_symbols, new_symbols)
    vmlinux = sum(entry[1] == 'vmlinux' for entry in old_symbols.values())
    report['reference_vmlinux_exports'] = vmlinux
    require(len(old_symbols) == BASELINE_EXPORTS and vmlinux == BASELINE_VMLINUX_EXPORTS,
            'unexpected Run 4 vmlinux/all-exports counts')
    old_image = (run4/'Image').read_bytes()
    old_raw, old = find_btf(old_image, raw_baseline, BASELINE_BTF_SHA)
    new_raw, new = find_btf(image, raw_candidate)
    report['reference_btf_sha256'] = hashlib.sha256(old_raw).hexdigest()
    report['candidate_btf_sha256'] = hashlib.sha256(new_raw).hexdigest()
    report['layouts'] = compare_layouts(old.layouts(), new.layouts())
    report['public_subsystem_ids'] = public_subsystem_ids(new)
    require(report['public_subsystem_ids'] == public_subsystem_ids(old), 'public cgroup subsystem IDs changed')
    report['historical_common_layouts_reference'] = HISTORICAL_COMMON_LAYOUTS
    check_abi(actual)
    require(not any(report['exports'][x] for x in ('removed', 'added', 'changed')),
            'full export metadata/CRC changed')
    require(not any(report['layouts'][x] for x in ('removed', 'changed')),
            'named layout regressions (added new names allowed)')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--run4', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--reference-btf', type=Path)
    parser.add_argument('--candidate-btf', type=Path)
    args = parser.parse_args()
    report = {'status': 'BLOCK', 'scope': 'Offline source-lock/artifact consistency, exact vendor and full export CRC/metadata, and BTF named layout regression only; not proof of bootability, CFI type equivalence, or runtime behavior.'}
    try:
        main_gate(args.candidate, args.run4, report,
                  args.reference_btf.read_bytes() if args.reference_btf else None,
                  args.candidate_btf.read_bytes() if args.candidate_btf else None)
        report['status'] = 'PASS_OFFLINE_ONLY'
    except (OSError, ValueError, TypeError, KeyError, EOFError, subprocess.CalledProcessError, struct.error) as exc:
        report['reason'] = str(exc)
    finally:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(report['status'] + (': ' + report['reason'] if 'reason' in report else ''))
    return 0 if report['status'] == 'PASS_OFFLINE_ONLY' else 1


if __name__ == '__main__':
    raise SystemExit(main())
