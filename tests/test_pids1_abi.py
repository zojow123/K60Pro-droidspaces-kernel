import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from verify_pids1_abi import (BTF, CAPABILITIES, compare_exports, compare_layouts,
                              config_delta, find_btf, parse_config,
                              parse_symvers, verify_manifest)


def fixture(member_offset=0, pointer=False, reorder=False, extra=False, size=4):
    """Small synthetic BTF v1 blob, not device evidence."""
    strings = b'\0int\0sample\0count\0extra\0'
    def name(s):
        return strings.index(s.encode() + b'\0')
    def record(n, kind, vlen, value, *args):
        return struct.pack('<'+'I'*(3+len(args)), name(n) if n else 0,
                           kind << 24 | vlen, value, *args)
    integer = record('int', 1, 0, 4, 0x01000020)
    if reorder:
        records = [record('sample', 4, 1, size, name('count'), 2, member_offset), integer]
    else:
        records = [integer]
        if pointer:
            records += [record('', 2, 0, 1)]
        records += [record('sample', 4, 1, size, name('count'), 2 if pointer else 1, member_offset)]
    if extra:
        records += [record('extra', 4, 1, 4, name('count'), 1, 0)]
    types = b''.join(records)
    return struct.pack('<HBB5I', 0xeb9f, 1, 0, 24, 0, len(types),
                       len(types), len(strings)) + types + strings


class TestPidsABI(unittest.TestCase):
    def test_same_layout_different_id(self):
        self.assertEqual(BTF(fixture()).layouts(), BTF(fixture(reorder=True)).layouts())

    def test_offset(self):
        old = BTF(fixture()).layouts()
        new = BTF(fixture(member_offset=8)).layouts()
        self.assertIn('struct sample', compare_layouts(old, new)['changed'])

    def test_size(self):
        self.assertIn('struct sample', compare_layouts(BTF(fixture()).layouts(),
                                                       BTF(fixture(size=8)).layouts())['changed'])

    def test_field_type(self):
        self.assertIn('struct sample', compare_layouts(BTF(fixture()).layouts(),
                                                       BTF(fixture(pointer=True)).layouts())['changed'])

    def test_new_type(self):
        delta = compare_layouts(BTF(fixture()).layouts(), BTF(fixture(extra=True)).layouts())
        self.assertEqual(delta['added'], ['struct extra'])
        self.assertEqual(delta['changed'], {})

    def test_missing_type(self):
        delta = compare_layouts(BTF(fixture(extra=True)).layouts(), BTF(fixture()).layouts())
        self.assertEqual(delta['removed'], ['struct extra'])

    def test_raw_binding_and_hash(self):
        raw = fixture()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(find_btf(b'preamble' + raw + b'suffix', expected_sha=digest)[0], raw)
        with self.assertRaises(ValueError):
            find_btf(b'unrelated', raw)
        with self.assertRaises(ValueError):
            find_btf(raw, expected_sha='0'*64)
        with self.assertRaises(ValueError):
            find_btf(raw + raw)

    def test_malformed_btf(self):
        bad = bytearray(fixture())
        struct.pack_into('<I', bad, 20, 0xffffffff)
        with self.assertRaises(ValueError):
            BTF(bad)
        with self.assertRaises(ValueError):
            BTF(fixture() + b'garbage')

    def test_config(self):
        old = { 'CONFIG_'+k: 'y' for k in CAPABILITIES }
        old['CONFIG_CGROUP_PIDS'] = 'n'
        del old['CONFIG_CGROUP_PIDS_K60_KABI']
        new = dict(old, CONFIG_CGROUP_PIDS='y', CONFIG_CGROUP_PIDS_K60_KABI='y')
        self.assertEqual(len(config_delta(old, new)), 2)
        with self.assertRaises(ValueError):
            config_delta(old, dict(new, CONFIG_CFI_CLANG='n'))
        with self.assertRaises(ValueError):
            config_delta(old, dict(new, CONFIG_UNEXPECTED='y'))
        with self.assertRaises(ValueError):
            parse_config('CONFIG_X=y\n# CONFIG_X is not set\n')

    def test_symvers(self):
        old = parse_symvers('0x12345678\tfoo\tvmlinux\tEXPORT_SYMBOL\t\n'
                           '0x87654321\tbar\tmodule\tEXPORT_SYMBOL_GPL\tNS\n')
        new = parse_symvers('0x12345679\tfoo\tvmlinux\tEXPORT_SYMBOL\t\n'
                           '0x87654321\tbar\tmodule\tEXPORT_SYMBOL_GPL\tNS2\n')
        self.assertEqual(set(compare_exports(old, new)['changed']), {'foo', 'bar'})
        for text in ('0x1234 foo vmlinux EXPORT_SYMBOL', '0x12345678 foo',
                     '0x12345678 foo vmlinux EXPORT_SYMBOL\n0x12345678 foo vmlinux EXPORT_SYMBOL'):
            with self.assertRaises(ValueError):
                parse_symvers(text)

    def test_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            (d/'file').write_bytes(b'test')
            digest = hashlib.sha256(b'test').hexdigest()
            (d/'SHA256SUMS').write_text(digest + '  file\n')
            self.assertEqual(verify_manifest(d, {'file'}), ['file'])
            with self.assertRaises(ValueError):
                verify_manifest(d, {'other'})
            (d/'file').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                verify_manifest(d, {'file'})
            (d/'SHA256SUMS').write_text(digest + '  ../escape\n')
            with self.assertRaises(ValueError):
                verify_manifest(d, {'file'})


if __name__ == '__main__':
    unittest.main()
