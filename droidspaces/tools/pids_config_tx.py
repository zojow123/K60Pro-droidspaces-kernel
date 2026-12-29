#!/usr/bin/env python3
"""Transactional update of ONLY nested_pids/pids_limit in a stopped container config.
Reuses runtime_tx atomic metadata-preserving replacement. No daemon stop needed,
but guard must be paused and the target container must be stopped."""
import argparse,base64,json,os,re,shutil,stat,sys,time
from pathlib import Path
import runtime_tx as rt

def fail(msg,code=1): print('ERROR:',msg,file=sys.stderr); raise SystemExit(code)

def load_cfg(root,name):
 p=root/'Containers'/name/'container.config'
 if not p.exists() or p.is_symlink() or not p.is_file(): fail(f'config not regular file: {p}')
 if p.stat().st_uid!=0: fail('config not root-owned')
 return p

def parse_one(lines,key):
 pat=re.compile(rb'^\s*'+key.encode()+rb'\s*=')
 idx=[i for i,l in enumerate(lines) if pat.match(l)]
 if len(idx)>1: fail(f'duplicate {key} lines')
 if not idx: return None,None
 i=idx[0];v=lines[i].split(b'=',1)[1].strip()
 try: txt=v.decode('ascii')
 except UnicodeDecodeError: fail(f'non-ascii {key}')
 return txt,i

def render(orig, nested, limit):
 lines=orig.splitlines(keepends=True)
 want=[('nested_pids',str(int(nested)).encode()),('pids_limit',str(limit).encode())]
 for key,val in want:
  _,i=parse_one(lines,key)
  if i is not None:
   l=lines[i];end=b'\r\n' if l.endswith(b'\r\n') else b'\n' if l.endswith(b'\n') else b''
   lines[i]=key.encode()+b'='+val+end
  else:
   if lines and not lines[-1].endswith((b'\n',b'\r')): lines[-1]+=b'\n'
   lines.append(key.encode()+b'='+val+b'\n')
 return b''.join(lines)

def cfg_stopped_check(root,name,offline):
 if offline: return {'offline_skipped':True}
 q=rt.live_processes(root,[name])
 if q['guard']: fail(f"guard active (PID {q['guard']}); pause first")
 if q['containers'].get(name): fail(f'container {name} active (PID {q["containers"][name]}); stop it first')
 return q

def load_manifest(backup):
 p=backup/'manifest.json'
 if not p.is_file() or p.is_symlink(): fail('manifest missing/symlink')
 try:return json.loads(p.read_text())
 except Exception as e:fail(f'bad manifest: {e}')

def verify_backup(backup,m):
 p=backup/'container.config'
 if not p.is_file() or p.is_symlink(): fail('backup config missing/symlink')
 cur=rt.meta(p);rec=m['original']
 if cur['sha256']!=rec['sha256'] or cur['size']!=rec['size']: fail('backup config content changed')
 if cur['mode']&0o077: fail('backup config permissions too open')

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('command',choices=['preflight','backup','activate','rollback','verify'])
 ap.add_argument('--root',required=True);ap.add_argument('--backup-dir',required=True);ap.add_argument('--container',required=True)
 ap.add_argument('--pids-limit',type=int);ap.add_argument('--nested-pids',choices=['on','off']);ap.add_argument('--offline',action='store_true');ap.add_argument('--fault',choices=['after-replace'])
 a=ap.parse_args();root=Path(a.root);backup=Path(a.backup_dir);name=a.container
 if not re.fullmatch('[A-Za-z0-9._-]+',name) or name in ('.','..'): fail('bad container name')
 rt.check_offline_guard(root,a.offline)
 if not root.is_dir() or root.is_symlink() or root.stat().st_uid!=0: fail('bad root')
 cfg=load_cfg(root,name)
 if a.command=='verify':
  m=load_manifest(backup);verify_backup(backup,m);cur=rt.meta(cfg)
  state='original' if cur['sha256']==m['original']['sha256'] else ('desired' if cur['sha256']==m['desired']['sha256'] else 'unknown')
  print(json.dumps({'target':cur,'state':state,'container':name},indent=2));return 0 if state!='unknown' else 2
 if a.command in ('preflight','backup','activate'):
  if a.pids_limit is None or a.nested_pids is None: fail('need --pids-limit and --nested-pids')
  if not 2<=a.pids_limit<=4194304: fail('pids_limit out of range')
  if a.nested_pids!='on': fail('this rollout tool intentionally enables nested PIDs; off not supported')
  nested=True
  orig=cfg.read_bytes();md=rt.meta(cfg);lines=orig.splitlines(keepends=True)
  curv=parse_one(lines,'nested_pids')[0];curp=parse_one(lines,'pids_limit')[0]
  new=render(orig,nested,a.pids_limit)
  import hashlib
  newsha=hashlib.sha256(new).hexdigest()
  if a.command in ('preflight','backup') and newsha==md['sha256']: fail('config already has desired values')
  desired={'nested_pids':1,'pids_limit':a.pids_limit,'sha256':newsha,'size':len(new)}
  if a.command=='preflight':
   q=rt.live_processes(root,[name]) if not a.offline else {'offline_skipped':True}
   ready=a.offline or not(q['guard'] or q['containers'].get(name))
   print(json.dumps({'command':'preflight','container':name,'config':str(cfg),'current_nested_pids':curv,'current_pids_limit':curp,'desired':desired,'current':md,'ready_for_activation':ready,'guard':q.get('guard',[]),'container_pids':q.get('containers',{}).get(name,[]),'process_checks_skipped':a.offline},indent=2));return 0 if ready else 3
  if a.command=='backup':
   cfg_stopped_check(root,name,a.offline)
   if backup.exists() or backup.is_symlink(): fail('backup dir exists')
   backup.mkdir(parents=True,mode=0o700);os.chmod(backup,0o700)
   shutil.copyfile(cfg,backup/'container.config');os.chmod(backup/'container.config',0o600)
   m={'schema':'pids-config-tx-v1','created':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'root':str(root),'container':name,'config_path':str(cfg),'original':md,'desired':desired}
   try:m['boot_id']=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
   except OSError:pass
   (backup/'manifest.json').write_text(json.dumps(m,indent=2));os.chmod(backup/'manifest.json',0o600);verify_backup(backup,m);print('CONFIG_BACKUP_OK',backup);return 0
  # activate: derive intended bytes from the verified BACKUP original, not drifted live file.
  m=load_manifest(backup);verify_backup(backup,m)
  if m['container']!=name: fail('backup container mismatch')
  orig_bak=(backup/'container.config').read_bytes();planned=render(orig_bak,nested,a.pids_limit)
  import hashlib
  planned_sha=hashlib.sha256(planned).hexdigest()
  if m['desired']['sha256']!=planned_sha or m['desired']['pids_limit']!=a.pids_limit: fail('desired config differs from backup plan')
  cfg_stopped_check(root,name,a.offline)
  if a.fault and not a.offline: fail('fault only offline')
  if md['sha256']!=m['original']['sha256']: fail('config drifted from backup original')
  try:
   rt.atomic_install(cfg,planned,m['original'])
   if a.fault=='after-replace': raise RuntimeError('injected fault')
  except BaseException as e:
   if rt.sha_file(cfg)!=m['original']['sha256']: rt.atomic_install(cfg,orig_bak,m['original']);print('AUTO_ROLLBACK_OK',file=sys.stderr)
   fail(f'activate failed: {e}')
  got=rt.meta(cfg);om=m['original']
  if got['sha256']!=planned_sha or got['mode']!=om['mode'] or got['uid']!=om['uid'] or got['gid']!=om['gid'] or got['selinux_b64']!=om['selinux_b64']: fail('post-activate mismatch')
  (backup/'activated.json').write_text(json.dumps({'active_sha256':planned_sha,'original_sha256':om['sha256'],'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2));os.chmod(backup/'activated.json',0o600);print('CONFIG_ACTIVATED',name,planned_sha);return 0
 # rollback: desired parameters come from verified manifest; no CLI limit needed.
 m=load_manifest(backup);verify_backup(backup,m)
 if m['container']!=name: fail('backup container mismatch')
 cfg_stopped_check(root,name,a.offline);cur=rt.meta(cfg);om=m['original'];orig_bak=(backup/'container.config').read_bytes()
 if cur['sha256']!=om['sha256']:
  if cur['sha256']!=m['desired']['sha256']: fail('config unknown vs desired/original; refusing overwrite')
  rt.atomic_install(cfg,orig_bak,om)
 got=rt.meta(cfg)
 if got['sha256']!=om['sha256'] or got['mode']!=om['mode'] or got['uid']!=om['uid'] or got['gid']!=om['gid'] or got['selinux_b64']!=om['selinux_b64']: fail('rollback verification failed')
 (backup/'rolled_back.json').write_text(json.dumps({'restored_sha256':om['sha256'],'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2));os.chmod(backup/'rolled_back.json',0o600);print('CONFIG_ROLLED_BACK',name,om['sha256']);return 0
if __name__=='__main__': raise SystemExit(main())
