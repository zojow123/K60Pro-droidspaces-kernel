import json
from pathlib import Path
import unittest
from scripts import verify_release as v
from scripts import verify_cpu1 as c1


class Evidence(unittest.TestCase):
    def setUp(self):
        self.e = json.loads((v.ROOT / 'evidence/cpu1-verification.json').read_text())

    def test_pinned_artifacts(self):
        e = self.e
        sums = dict(reversed(line.split()) for line in (v.ROOT / 'experiments/limits/run4.sha256').read_text().splitlines())
        self.assertEqual(sums['Image'], e['candidate']['image_sha256'])
        self.assertEqual(sums['cpu-sidecar.patch'], v.sha(c1.LIMITS / 'cpu-sidecar.patch'))
        lock = v.baseline()
        pins = json.loads((v.ROOT / 'config/archive-checksums.json').read_text())
        self.assertEqual(pins['kernel']['archive_sha256'], e['candidate']['source_archive_sha256'])
        self.assertEqual(pins['toolchain']['archive_sha256'], e['candidate']['compiler_archive_sha256'])
        self.assertEqual(set(pins), {'kernel', 'toolchain'})
        self.assertEqual(lock['kernel']['release'], e['kernel_release'])
        self.assertEqual(e['candidate']['config'], {'CFS_BANDWIDTH': 'y', 'CGROUP_PIDS': 'n'})
        self.assertNotIn('zip', e['candidate']['packaging'].lower().replace('no flash zip', ''))

    def test_tables(self):
        e = self.e
        h = e['host_cgroup_v1']
        for row in h['valid_windows']:
            self.assertEqual(row['suspend_delta'], 0)
            self.assertLessEqual(abs(row['measured_cores'] / row['target_cores'] - 1), .04)
        self.assertTrue(all(row['suspend_delta'] > 0 for row in h['excluded_windows']))
        self.assertLessEqual(h['nested_parent_0_5']['measured_cores'], .51)
        self.assertEqual(h['cpu_groups_after'], 25)
        d = e['droidspaces_v7_1_0']
        self.assertEqual(d['containers'], len(d['windows']))
        for row in d['windows']:
            self.assertEqual(row['quota_us'], row['cpus'] * row['period_us'])
            self.assertEqual(row['throttled_periods'], row['periods'])
            self.assertLessEqual(abs(row['measured_cores'] / row['cpus'] - 1), .005)
            self.assertEqual(row['suspend_delta'], 0)
        self.assertTrue(d['cleanup_verified'] and d['production_container_pid_and_config_unchanged'])
        self.assertFalse(e['runtime']['production_limits_changed'])
        self.assertEqual(sum(e['runtime']['boot_warnings'].values()), 8)
        self.assertEqual(len(e['btf']['added']), 5)
        self.assertEqual(e['btf']['named_struct_union_changed'], 0)
