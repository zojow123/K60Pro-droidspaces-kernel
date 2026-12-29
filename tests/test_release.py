import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from scripts import verify_release as v


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = self.d = Path(tmp.name)
        lock = v.baseline()
        release = lock['kernel']['release']
        (d / 'utsrelease.h').write_text(f'#define UTS_RELEASE "{release}"\n')
        self.report = dict(modules=404, matched_symbols=3063, crc_mismatches=[], unclassified_missing_imports=[])
        (d / 'abi-report.json').write_text(json.dumps(self.report))
        for name in ['Image', 'Module.symvers', 'kernel.config']:
            (d / name).write_text('fixture')
        (d / 'kernel.config').write_text('# CONFIG_CFS_BANDWIDTH is not set\n# CONFIG_CGROUP_PIDS is not set\n')
        hashes = {'dist/' + p.name: v.sha(p) for p in d.iterdir()}
        for f in ['config/device-baseline.config', 'config/droidspaces.config', 'config/anykernel.sh', v.INVENTORY]:
            hashes[f] = v.sha(v.ROOT / f)
        for p in (v.ROOT / 'patches').glob('*.patch'):
            hashes['patches/' + p.name] = v.sha(p)
        (d / 'build.json').write_text(json.dumps(dict(hashes=hashes, sources=lock, device=lock['device'], rom=lock['rom'], kernel_release=release)))

    def package(self, image):
        d = self.d
        with zipfile.ZipFile(d / v.ZIP, 'w') as z:
            z.writestr('Image', image)
            z.write(d / 'build.json', 'build.json')
            z.write(v.ROOT / 'config/anykernel.sh', 'anykernel.sh')
        (d / 'SHA256SUMS').write_text(''.join(f'{v.sha(d / n)}  {n}\n' for n in ['Image', v.ZIP]))

    def test_valid(self):
        self.package('fixture')
        v.verify(self.d, self.d)

    def test_mixed_zip(self):
        self.package('wrong')
        with self.assertRaisesRegex(ValueError, 'ZIP mismatch: Image'):
            v.verify(self.d, self.d)

    def test_missing_report(self):
        (self.d / 'abi-report.json').unlink()
        with self.assertRaises(FileNotFoundError):
            v.verify(self.d)

    def test_bad_abi(self):
        for key, bad in [('modules', 403), ('matched_symbols', 3062), ('crc_mismatches', ['x']), ('unclassified_missing_imports', ['y'])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                v.check_abi({**self.report, key: bad})

    def test_changed_file(self):
        for name in ('Image', 'kernel.config', 'Module.symvers', 'abi-report.json'):
            p = self.d / name
            old = p.read_bytes()
            p.write_bytes(old + b' ')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'hash mismatch'):
                v.verify(self.d)
            p.write_bytes(old)

    def test_release(self):
        (self.d / 'utsrelease.h').write_text('wrong')
        with self.assertRaisesRegex(ValueError, 'UTS_RELEASE'):
            v.verify(self.d)
