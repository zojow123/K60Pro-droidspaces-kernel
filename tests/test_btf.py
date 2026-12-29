import struct
import unittest

from tools import btf_layout as b


def table(size=4, struct_name=b'S', member_name=b'x'):
    strings = b'\0int\0' + struct_name + b'\0' + member_name + b'\0'
    name = strings.index(struct_name)
    member = strings.index(member_name)
    types = struct.pack('<IIII', strings.index(b'int'), 1 << 24, 4, 0)
    types += struct.pack('<IIIIII', name, (4 << 24) | 1, size, member, 1, 0)
    header = struct.pack('<HBBIIIII', 0xeb9f, 1, 0, 24, 0, len(types), len(types), len(strings))
    return header + types + strings


class BtfTests(unittest.TestCase):
    def test_parse_and_compare(self):
        raw = table()
        sha, length, layout = b.parse(raw)
        self.assertEqual(length, len(raw))
        key = (4, 'S')
        sig = next(iter(layout[key]))
        self.assertEqual((sig[0], sig[1], sig[2], len(sig[3])), (4, 'S', 4, 1))
        self.assertEqual(sig[3][0][:3], ('x', 0, 0))
        self.assertEqual(len(sha), 64)
        self.assertEqual(next(iter(b.parse(b'prefix' + raw)[2][key]))[2], 4)
        diff = b.compare_bytes(raw, table(size=8))
        self.assertEqual(diff['changed'], ['S'])

    def test_reject_malformed(self):
        with self.assertRaises(b.BtfError):
            b.extract(b'not BTF')
        with self.assertRaises((b.BtfError, struct.error)):
            b.parse(table()[:-2])


if __name__ == '__main__':
    unittest.main()
