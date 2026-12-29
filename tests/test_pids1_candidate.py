"""No boot or physical-device operations: only candidate retention checks."""
import importlib.util
import json
import pathlib
import struct
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("pids1_stage",ROOT/"experiments/pids1_candidate/stage.py")
stage=importlib.util.module_from_spec(spec);spec.loader.exec_module(stage)

class TestPidsCandidate(unittest.TestCase):
    def sample(self):
        d=bytearray(256)
        d[:2]=b"MZ"
        struct.pack_into("<QQQQQQII",d,8,0,4096,10,0,0,0,0x644D5241,64)
        d[64:68]=b"PE\0\0";struct.pack_into("<H",d,68,0xAA64)
        return d

    def test_valid_raw_header(self):
        self.assertEqual(stage.raw_header(self.sample())["pe_machine"],"AA64")

    def test_reject_android_boot_or_wrong_elf_efi_machine(self):
        d=self.sample();d[:8]=b"ANDROID!"
        with self.assertRaises(ValueError):stage.raw_header(d)
        d=self.sample();d[68:70]=b"\0\0"
        with self.assertRaises(ValueError):stage.raw_header(d)

    def test_reject_invalid_extent_or_magic(self):
        d=self.sample();struct.pack_into("<Q",d,16,1)
        with self.assertRaises(ValueError):stage.raw_header(d)
        d=self.sample();d[56:60]=b"\0\0\0\0"
        with self.assertRaises(ValueError):stage.raw_header(d)

    def test_refuse_block_or_missing_gate(self):
        with self.assertRaises(ValueError):stage.check_gate({"status":"BLOCK"})
        with self.assertRaises(ValueError):stage.check_gate({"status":"PASS_OFFLINE_ONLY"})
