#!/usr/bin/env python3
"""Transactional config update for the Droidspaces 7.6.0 upgrade (stage 1).

Removes the obsolete `nested_pids=1` line (7.6.0 delegates pids natively) and
keeps every other byte identical. Reuses runtime_tx atomic metadata-preserving
replacement. Requires guard, daemon and target container stopped; --offline is
for synthetic test roots only and is refused on production roots."""
import argparse, hashlib, json, os, re, shutil, sys, time
from pathlib import Path
import runtime_tx as rt

KEY=b'nested_pids'
PAT=re.compile(rb'^\s*nested_pids\s*=')

def fail(msg,code=1): print('ERROR:',msg,file=sys.stderr); raise SystemExit(code)

def load_cfg(root,name):
 p=root/'Containers'/name/'container.config'
 if not p.exists() or p.is_symlink() or not p.is_file(): fail(f'config not regular file: {p}')
 if p.stat().st_uid!=0: fail('config not root-owned')
 return p

def render(orig):
 lines=orig.splitlines(keepends=True)
 idx=[i for i,l in enumerate(lines) if PAT.match(l)]
 if len(idx)!=1: fail(f'expected exactly one nested_pids line, found {len(idx)}')
 val=lines[idx[0]].split(b'=',1)[1].strip()
 if val!=b'1': fail(f'unexpected nested_pids value {val!r}')
 del lines[idx[0]]
 return b''.join(lines)

def stopped_check(root,name,offline):
 if offline: return {'offline_skipped':True}
 q=rt.live_processes(root,[name])
 if q['guard']: fail(f"guard active (PID {q['guard']}); pause first")
 if q['daemon']: fail(f"daemon active (PID {q['daemon']}); stop it first")
 if q['containers'].get(name): fail(f'container {name} active (PID {q["containers"][name]}); stop it first')
 return q

def load_manifest(backup):
 p=backup/'manifest.json'
 if not p.is_file() or p.is_symlink(): fail('manifest missing/symlink')
 try: return json.loads(p.read_text())
 except Exception as e: fail(f'bad manifest: {e}')

def verify_backup(backup,m):
 p=backup/'container.config'
 if not p.is_file() or p.is_symlink(): fail('backup config missing/symlink')
 cur=rt.meta(p); rec=m['original']
 if cur['sha256']!=rec['sha256'] or cur['size']!=rec['size']: fail('backup config content changed')
 if cur['mode']&0o077: fail('backup config permissions too open')


def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('command',choices=['preflight','backup','activate','rollback','verify'])
 ap.add_argument('--root',required=True); ap.add_argument('--backup-dir',required=True); ap.add_argument('--container',required=True)
 ap.add_argument('--offline',action='store_true'); ap.add_argument('--fault',choices=['after-replace'])
 a=ap.parse_args(); root=Path(a.root); backup=Path(a.backup_dir); name=a.container
 if not re.fullmatch('[A-Za-z0-9._-]+',name) or name in ('.','..'): fail('bad container name')
 rt.check_offline_guard(root,a.offline)
 if not root.is_dir() or root.is_symlink() or root.stat().st_uid!=0: fail('bad root')
 cfg=load_cfg(root,name)
 if a.command=='verify':
  m=load_manifest(backup); verify_backup(backup,m); cur=rt.meta(cfg)
  state='original' if cur['sha256']==m['original']['sha256'] else ('desired' if cur['sha256']==m['desired']['sha256'] else 'unknown')
  print(json.dumps({'target':cur,'state':state,'container':name},indent=2)); return 0 if state!='unknown' else 2
 if a.command=='preflight':
  orig=cfg.read_bytes(); md=rt.meta(cfg); planned=render(orig); nsha=hashlib.sha256(planned).hexdigest()
  if nsha==md['sha256']: fail('config already has no nested_pids line')
  q=rt.live_processes(root,[name]) if not a.offline else {'offline_skipped':True}
  ready=a.offline or not(q['guard'] or q['daemon'] or q['containers'].get(name))
  print(json.dumps({'command':'preflight','container':name,'config':str(cfg),'desired':{'sha256':nsha,'size':len(planned),'removed_keys':['nested_pids']},'current':md,'ready_for_activation':ready,'processes':q,'process_checks_skipped':a.offline},indent=2)); return 0 if ready else 3
 if a.command=='backup':
  stopped_check(root,name,a.offline)
  if backup.exists() or backup.is_symlink(): fail('backup dir exists')
  orig=cfg.read_bytes(); md=rt.meta(cfg); planned=render(orig); dsha=hashlib.sha256(planned).hexdigest()
  backup.mkdir(parents=True,mode=0o700); os.chmod(backup,0o700)
  shutil.copyfile(cfg,backup/'container.config'); os.chmod(backup/'container.config',0o600)
  m={'schema':'upgrade-760-config-v1','created':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'root':str(root),'container':name,'config_path':str(cfg),'original':md,'desired':{'sha256':dsha,'size':len(planned),'removed_keys':['nested_pids']}}
  try: m['boot_id']=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
  except OSError: pass
  (backup/'manifest.json').write_text(json.dumps(m,indent=2)); os.chmod(backup/'manifest.json',0o600)
  verify_backup(backup,m); print('CONFIG_BACKUP_OK',backup); return 0
 if a.command in ('activate','rollback'):
  stopped_check(root,name,a.offline)
  if a.fault and not a.offline: fail('fault only offline')
  m=load_manifest(backup); verify_backup(backup,m)
  if m.get('container')!=name: fail('backup container mismatch')
  om=m['original']; orig_bak=(backup/'container.config').read_bytes(); cur=rt.meta(cfg)
  if a.command=='activate':
   planned=render(orig_bak); psha=hashlib.sha256(planned).hexdigest()
   if m['desired']['sha256']!=psha: fail('desired config differs from backup plan')
   if cur['sha256']!=om['sha256']: fail('config drifted from backup original')
   try:
    rt.atomic_install(cfg,planned,om)
    if a.fault=='after-replace': raise RuntimeError('injected fault')
   except BaseException as e:
    if cur_s:=cfg.read_bytes() if cfg.exists() else b'':
     if hashlib.sha256(cur_s).hexdigest()!=om['sha256']: rt.atomic_install(cfg,orig_bak,om); print('AUTO_ROLLBACK_OK',file=sys.stderr)
    fail(f'activate failed: {e}')
   got=rt.meta(cfg)
   if got['sha256']!=psha or got['mode']!=om['mode'] or got['uid']!=om['uid'] or got['gid']!=om['gid'] or got['selinux_b64']!=om['selinux_b64']: fail('post-activate mismatch')
   (backup/'activated.json').write_text(json.dumps({'active_sha256':psha,'original_sha256':om['sha256'],'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2)); os.chmod(backup/'activated.json',0o600)
   print('CONFIG_ACTIVATED',name,psha); return 0
  if cur['sha256']!=om['sha256']:
   rt.atomic_install(cfg,orig_bak,om)
  got=rt.meta(cfg)
  if got['sha256']!=om['sha256'] or got['mode']!=om['mode'] or got['uid']!=om['uid'] or got['gid']!=om['gid'] or got['selinux_b64']!=om['selinux_b64']: fail('rollback verification failed')
  (backup/'rolled_back.json').write_text(json.dumps({'restored_sha256':om['sha256'],'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2)); os.chmod(backup/'rolled_back.json',0o600)
  print('CONFIG_ROLLED_BACK',name,om['sha256']); return 0

if __name__=="__main__": raise SystemExit(main())
