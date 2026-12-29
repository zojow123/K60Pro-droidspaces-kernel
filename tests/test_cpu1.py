import gzip
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import verify_cpu1 as cpu


class CpuProfile(unittest.TestCase):
    def test_profile_dispatch(self):
        for ref, profile, expected in [('main', '', 'stable'), ('main', 'cpu1', 'cpu1'),
                                       ('experiment/cpu-1', 'stable', 'cpu1'),
                                       ('review/cpu1-validation', '', 'cpu1')]:
            result = subprocess.check_output(['bash', '-c',
                'GITHUB_REF=refs/heads/"$1"; KERNEL_PROFILE=$2; source scripts/profile.sh; echo "$profile"',
                'test', ref, profile], cwd=ROOT, text=True)
            self.assertEqual(result.strip(), expected)

    def test_pinned_patch(self):
        lines = (cpu.LIMITS / 'run4.sha256').read_text().splitlines()
        self.assertEqual(len(lines), 9)
        self.assertIn(cpu.sha(cpu.LIMITS / 'cpu-sidecar.patch') + '  cpu-sidecar.patch', lines)

    def test_no_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'stale.ZIP').touch()
            with self.assertRaisesRegex(ValueError, 'Image only'):
                cpu.verify(Path(tmp))

    def test_embedded(self):
        payload = b'CONFIG_CFS_BANDWIDTH=y\n'
        self.assertEqual(cpu.embedded(b'headIKCFG_ST' + gzip.compress(payload) + b'IKCFG_ED'), payload)
        with self.assertRaises(ValueError):
            cpu.embedded(b'IKCFG_ST')

    def test_config(self):
        keys = 'CFS_BANDWIDTH FAIR_GROUP_SCHED MODVERSIONS DEBUG_INFO_BTF DEBUG_INFO_BTF_MODULES LTO_CLANG_FULL CFI_CLANG MODULE_SIG_PROTECT'
        valid = ''.join('CONFIG_' + k + '=y\n' for k in keys.split()) + '# CONFIG_CGROUP_PIDS is not set\n'
        cpu.check_config(valid)
        for bad in [valid.replace('BANDWIDTH=y', 'BANDWIDTH=n'), valid + 'CONFIG_CGROUP_PIDS=y\n']:
            with self.assertRaises(ValueError):
                cpu.check_config(bad)
