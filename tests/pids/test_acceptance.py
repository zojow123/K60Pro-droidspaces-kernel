#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import pathlib
import tempfile
import unittest
from droidspaces_acceptance import preflight, find_pids_cgroup
from acceptance import verify_cgroup

class TestEvidenceValidation(unittest.TestCase):
    def test_requested_limit_must_be_applied(self):
        good = {"version": "7.1.0", "pids_limit": 1}
        self.assertTrue(preflight(good, {"pids_limit": 16}, 16))
        for info in ({}, {"pids_limit": 0}, {"pids_limit": 24},
                     {"pids_limit": "16"}, {"pids_limit": True}):
            with self.assertRaises(RuntimeError):
                preflight(good, info, 16)
        with self.assertRaises(RuntimeError):
            preflight({"version": "7.1.0", "pids_limit": 0},
                      {"pids_limit": 16}, 16)

    def test_mapping_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp = pathlib.Path(tmp)/"cg"
            group = mp/"droidspaces"/"pids-test-x"
            group.mkdir(parents=True)
            for f in ("pids.max", "pids.current"):
                (group/f).write_text("16")
            mountinfo = f"1 0 0:1 / {mp} rw - cgroup2 cgroup rw"
            vers, found = find_pids_cgroup(99, "pids-test-x", mountinfo,
                                "0::/droidspaces/pids-test-x/init.scope")
            self.assertEqual((vers, found), (2, group))
            with self.assertRaises(RuntimeError):
                find_pids_cgroup(99, "pids-test-x", mountinfo, "0::/host")
            with self.assertRaises(RuntimeError):
                find_pids_cgroup(99, "other", mountinfo, "0::/droidspaces/pids-test-x")

    def test_mapping_v1_preferred_over_unified(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp = pathlib.Path(tmp)/"legacy"
            group = mp/"droidspaces"/"pids-test-x"
            group.mkdir(parents=True)
            for f in ("pids.max", "pids.current"):
                (group/f).write_text("16")
            mountinfo = f"1 0 0:1 / {mp} rw - cgroup cpus rw,cpu,pids"
            vers, found = find_pids_cgroup(99, "pids-test-x", mountinfo,
                                "0::/dummy\n5:pids,cpu:/droidspaces/pids-test-x")
            self.assertEqual((vers, found), (1, group))

    def test_refuse_regular_filesystem(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                verify_cgroup(pathlib.Path(tmp))

if __name__ == "__main__":
    unittest.main()
