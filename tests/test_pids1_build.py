"""Run integration-gate tests locally; no kernel/device or privileged operations."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/pids1'))
from verify_trees import checked
from check_config import FEATURES, GUARDS, check, parse


class PidsBuild(unittest.TestCase):
    def test_pids_profile_no_flash_even_if_stable_requested(self):
        env = {**os.environ, 'GITHUB_REF':'refs/heads/experiment/pids-1-local','KERNEL_PROFILE':'stable'}
        r = subprocess.run(['bash','scripts/package.sh'],cwd=ROOT,env=env,capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0); self.assertIn('no flash ZIP',r.stderr)

    def test_ci_pids_is_explicit_readonly_and_no_binary_upload(self):
        workflow=(ROOT/'.github/workflows/build-kernel.yml').read_text()
        job=workflow.split('\n  pids1:\n',1)[1]
        self.assertIn("github.event_name == 'workflow_dispatch'",job)
        self.assertIn("github.event_name == 'push' && contains(github.event.head_commit.message, '[pids1-ci]')",job)
        self.assertIn("github.repository == 'zojow123/K60Pro-droidspaces-kernel'",job)
        self.assertIn('branches: [main, experiment/pids-1-local]',workflow)
        self.assertIn("github.ref == 'refs/heads/experiment/pids-1-local'",job)
        self.assertIn('persist-credentials: false',job)
        self.assertIn('scripts/verify_cpu1.py "$reference" --run4',job)
        self.assertIn('experiments/pids1/build.sh --full',job)
        upload=job.split('          path: |',1)[1]
        self.assertNotIn('dist-pids1/Image',upload);self.assertNotIn('*.zip',upload)
        self.assertNotIn('scripts/package.sh',job);self.assertNotIn('contents: write',job)
        self.assertEqual(job.count("if: success() && github.event_name == 'push' && contains(github.event.head_commit.message, '[pids1-image]')"),2)
        self.assertIn('git diff --exit-code 9de2d2d3badc1603a2fb89b1664dea27e93bc01a',job)
        self.assertIn('path: pids1-offline-candidate/',job)
        self.assertIn('PIDS1-EXPERIMENTAL-NOT-STABLE-socrates-OS3.0.304.0.WMKCNXM-',job)

    def test_pids_explicit_profile(self):
        env = {**os.environ,'GITHUB_REF':'refs/heads/scratch','KERNEL_PROFILE':'pids1'}
        r = subprocess.check_output(['bash','-c','source scripts/profile.sh; echo "$profile"'],cwd=ROOT,env=env,text=True)
        self.assertEqual(r.strip(),'pids1')

    def test_tree_matches_git_modes_symlink_order_and_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'abc').mkdir();(p/'abc'/'inside').write_text('A\n');(p/'abc.bin').write_bytes(b'B');(p/'run').write_text('run');(p/'run').chmod(0o755);(p/'alias').symlink_to('abc/inside')
            def git(*args):
                return subprocess.check_output(['git','-C',d,*args],text=True).strip()
            git('init','-q');git('add','-A');want=git('write-tree');self.assertEqual(checked(p,want,ignore={'.git'}),want)
            (p/'run').chmod(0o644)
            with self.assertRaises(ValueError): checked(p,want,ignore={'.git'})

    def test_config_minimal_delta(self):
        base=parse((ROOT/'config/droidspaces.config').read_text());base.update(dict.fromkeys(GUARDS,'y'));base['CONFIG_CGROUP_PIDS']='n'
        def render(cfg):
            return '\n'.join(k+'='+v if v!='n' else '# '+k+' is not set' for k,v in cfg.items())
        cand={**base,**dict.fromkeys(FEATURES,'y')};check(render(cand),render(base))
        with self.assertRaises(ValueError):check(render({**cand,'CONFIG_CFI_CLANG':'n'}),render(base))
        with self.assertRaises(ValueError):check(render({**cand,'CONFIG_UNRELATED':'y'}),render(base))
        with self.assertRaises(ValueError):check(render(cand)+'\nCONFIG_CGROUP_PIDS=y')

    def test_btf_public_enum_values_not_just_storage(self):
        import struct
        sys.path.insert(0, str(ROOT / 'scripts'))
        from verify_pids1_abi import BTF, public_subsystem_ids
        names=b'\0cgroup_subsys_id\0cpu_cgrp_id\0CGROUP_SUBSYS_COUNT\0'
        ofs=lambda key: names.index(key+b'\0')
        def enum(value):
            body=struct.pack('<7I',ofs(b'cgroup_subsys_id'),(6<<24)|2,4,ofs(b'cpu_cgrp_id'),value,ofs(b'CGROUP_SUBSYS_COUNT'),7)
            hdr=struct.pack('<HBB5I',0xeb9f,1,0,24,0,len(body),len(body),len(names))
            return BTF(hdr+body+names)
        self.assertEqual(public_subsystem_ids(enum(1)), [('cpu_cgrp_id',1),('CGROUP_SUBSYS_COUNT',7)])
        self.assertNotEqual(public_subsystem_ids(enum(0)),public_subsystem_ids(enum(1)))

    def test_patch_additions_do_not_forge_kmi(self):
        # Never mask new public ABI using symbol version substitution or genksyms-only fields.
        patch=(ROOT/'experiments/limits/pids-sidecar.patch').read_text()
        added='\n'.join(s for s in patch.splitlines() if s.startswith('+') and not s.startswith('+++'))
        for forbidden in ['__GENKSYMS__','EXPORT_SYMBOL','CONFIG_MODULE_FORCE_LOAD','android_kabi.h']:
            self.assertNotIn(forbidden, added)
        self.assertNotIn('+++ b/include/linux/cgroup-defs.h',patch)
        self.assertIn('config CGROUP_PIDS_K60_KABI',patch)
