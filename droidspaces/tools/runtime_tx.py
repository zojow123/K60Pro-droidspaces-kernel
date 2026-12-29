#!/usr/bin/env python3
"""Offline-rehearsable, fail-closed Droidspaces binary transaction helper.

Does not stop containers or daemons, and never edits container configs.
Production activate/rollback require daemon, guard and named containers to be
stopped by the operator first. --offline is for synthetic test roots only.
"""
import argparse, base64, hashlib, json, os, shutil, stat, sys, tempfile, time
from pathlib import Path

PROD_ROOTS={'/data/local/Droidspaces','/proc/1/root/data/local/Droidspaces'}

def fail(msg, code=1):
 print('ERROR:', msg, file=sys.stderr); raise SystemExit(code)

def sha_file(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()

def xattr_ctx(p):
 try:
  return base64.b64encode(os.getxattr(p,'security.selinux',follow_symlinks=False)).decode()
 except OSError:
  return None

def meta(p):
 s=os.lstat(p)
 if not stat.S_ISREG(s.st_mode): fail(f'not a regular non-symlink file: {p}')
 return {'sha256':sha_file(p),'size':s.st_size,'mode':stat.S_IMODE(s.st_mode),'uid':s.st_uid,'gid':s.st_gid,'selinux_b64':xattr_ctx(p)}

def proc_lines():
 out=[]
 for p in Path('/proc').glob('[0-9]*/cmdline'):
  try:
   raw=p.read_bytes().replace(b'\0',b' ').decode(errors='replace').strip()
   if raw: out.append((int(p.parent.name),raw))
  except OSError: pass
 return out

def live_processes(root, names):
 res={'offline_skipped':False,'guard':[],'daemon':[],'containers':{}}
 # Guard identifies itself by its exact installed script path.
 for pid,cmd in proc_lines():
  if 'k60-container-guard/service.sh' in cmd: res['guard'].append(pid)
 pidf=root/'droidspacesd.pid'
 if pidf.exists():
  try:
   pid=int(pidf.read_text().strip())
   cmd=Path('/proc',str(pid),'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
   if 'daemon' in cmd: res['daemon'].append(pid)
  except (OSError,ValueError): pass
 for n in names:
  pf=root/'Pids'/f'{n}.pid'; pids=[]
  if pf.exists():
   try:
    pid=int(pf.read_text().strip())
    if Path('/proc',str(pid)).exists(): pids.append(pid)
   except (OSError,ValueError): pass
  res['containers'][n]=pids
 return res

def check_elf(p):
 b=Path(p).read_bytes()
 if len(b)<64 or b[:4]!=b'\x7fELF' or b[4]!=2 or b[5]!=1: fail('candidate is not little-endian ELF64')
 etype=int.from_bytes(b[16:18],'little'); machine=int.from_bytes(b[18:20],'little')
 if etype not in (2,3) or machine!=183: fail('candidate must be AArch64 executable')
 phoff=int.from_bytes(b[32:40],'little'); phentsize=int.from_bytes(b[54:56],'little'); phnum=int.from_bytes(b[56:58],'little')
 if phentsize<56 or phoff+phnum*phentsize>len(b): fail('bad ELF program header')
 for i in range(phnum):
  off=phoff+i*phentsize
  if int.from_bytes(b[off:off+4],'little')==3: fail('candidate has PT_INTERP (not static)')

def load_manifest(backup):
 mp=backup/'manifest.json'
 if not mp.is_file() or mp.is_symlink(): fail('backup manifest missing or symlink')
 try: m=json.loads(mp.read_text())
 except Exception as e: fail(f'invalid backup manifest: {e}')
 return m

def verify_backup(backup, m):
 for rel,rec in m['files'].items():
  p=backup/rel
  if not p.is_file() or p.is_symlink(): fail(f'backup file missing/symlink: {rel}')
  cur=meta(p)
  # Manifest records the ORIGINAL installed metadata for atomic restore.
  # Backup copies are stored 0600 and may inherit backup-dir SELinux labels.
  if cur['sha256']!=rec['sha256'] or cur['size']!=rec['size']: fail(f'backup content changed: {rel}')
  if cur['mode'] & 0o077: fail(f'backup file permissions too open: {rel}')

def check_offline_guard(root,offline):
 if offline and root.as_posix() in PROD_ROOTS: fail('--offline is forbidden on production root')
 if not offline and root.as_posix() in ('', '/', '.'): fail('unsafe production root')

def stopped_check(root,names,offline):
 if offline: return {'offline_skipped':True}
 q=live_processes(root,names)
 if q['guard']: fail(f"container guard is active (PID {q['guard']}); pause explicitly first")
 if q['daemon']: fail(f"droidspaces daemon is active (PID {q['daemon']}); stop it explicitly first")
 for n,pids in q['containers'].items():
  if pids: fail(f'container {n} is active (PID {pids}); stop explicitly first')
 return q

def atomic_install(target, src_bytes, md):
 d=target.parent
 if target.is_symlink() or not target.is_file(): fail(f'target not regular file: {target}')
 fd,tmp=tempfile.mkstemp(prefix='.droidspaces.tx.',dir=d)
 try:
  with os.fdopen(fd,'wb') as f:
   f.write(src_bytes); f.flush(); os.fsync(f.fileno())
  os.chmod(tmp,md['mode']); os.chown(tmp,md['uid'],md['gid'])
  if md.get('selinux_b64'):
   try: os.setxattr(tmp,'security.selinux',base64.b64decode(md['selinux_b64']),follow_symlinks=False)
   except OSError as e: fail(f'cannot preserve SELinux context; target untouched: {e}')
  if sha_file(tmp)!=hashlib.sha256(src_bytes).hexdigest(): fail('temp hash mismatch')
  os.replace(tmp,target)
  dfd=os.open(str(d),os.O_RDONLY|os.O_DIRECTORY)
  try: os.fsync(dfd)
  finally: os.close(dfd)
 except BaseException:
  try:
   if os.path.exists(tmp): os.unlink(tmp)
  except OSError: pass
  raise

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('command',choices=['preflight','backup','activate','rollback','verify'])
 ap.add_argument('--root',required=True); ap.add_argument('--backup-dir',required=True)
 ap.add_argument('--candidate'); ap.add_argument('--candidate-sha256')
 ap.add_argument('--containers',default='server,gpu'); ap.add_argument('--offline',action='store_true')
 ap.add_argument('--fault',choices=['after-replace']); ap.add_argument('--json',action='store_true')
 a=ap.parse_args(); root=Path(a.root); backup=Path(a.backup_dir); names=[x for x in a.containers.split(',') if x]
 if any('/' in n or n in ('.','..') for n in names): fail('bad container name')
 check_offline_guard(root,a.offline)
 if not root.is_dir() or root.is_symlink() or root.stat().st_uid!=0: fail('root must be root-owned directory, not symlink')
 target=root/'bin/droidspaces'; cfgpaths={n:root/'Containers'/n/'container.config' for n in names}
 if a.command=='preflight':
  if not a.candidate or not a.candidate_sha256: fail('preflight needs candidate and pinned SHA256')
  cand=Path(a.candidate)
  if not cand.is_file() or cand.is_symlink(): fail('candidate not regular file')
  ch=sha_file(cand)
  if ch!=a.candidate_sha256.lower(): fail(f'candidate SHA256 mismatch: {ch}')
  check_elf(cand); tm=meta(target)
  if not tm['mode']&0o111: fail('installed target is not executable')
  cfg={n:{'path':str(p),'metadata':meta(p)} for n,p in cfgpaths.items() if p.exists()}
  missing=[n for n,p in cfgpaths.items() if not p.exists()]
  if missing: fail(f'missing container config: {missing}')
  procs=live_processes(root,names)
  ready=a.offline or not(procs['guard'] or procs['daemon'] or any(procs['containers'].values()))
  out={'command':'preflight','ready_for_activation':ready,'offline_process_checks_skipped':a.offline,'target':tm,'candidate':{'sha256':ch,'size':cand.stat().st_size},'configs':cfg,'processes':procs,'expected_selinux_context_preserved':tm['selinux_b64'] is not None}
  print(json.dumps(out,indent=2)); return 0 if ready else 3
 if a.command=='backup':
  if a.candidate and a.candidate_sha256:
   if not Path(a.candidate).is_file() or sha_file(a.candidate)!=a.candidate_sha256.lower(): fail('candidate hash mismatch')
  stopped_check(root,names,a.offline)
  if backup.exists() or backup.is_symlink(): fail('backup directory already exists')
  files={'bin/droidspaces':meta(target)}
  for n,p in cfgpaths.items(): files[f'Containers/{n}/container.config']=meta(p)
  backup.mkdir(parents=True,mode=0o700); os.chmod(backup,0o700)
  for rel in files:
   dst=backup/rel; dst.parent.mkdir(parents=True,mode=0o700,exist_ok=True); shutil.copyfile(root/rel,dst); os.chmod(dst,0o600)
  manifest={'schema':1,'created':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'root':str(root),'files':files}
  try: manifest['boot_id']=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
  except OSError: pass
  (backup/'manifest.json').write_text(json.dumps(manifest,indent=2)); os.chmod(backup/'manifest.json',0o600)
  verify_backup(backup,manifest); print(f'BACKUP_OK {backup}'); return 0
 if a.command in ('activate','rollback'):
  if not a.offline: stopped_check(root,names,a.offline)
  elif root.as_posix() in PROD_ROOTS: fail('offline forbidden on production')
  if a.fault and not a.offline: fail('fault injection only allowed offline')
  m=load_manifest(backup); verify_backup(backup,m)
  orig=m['files']['bin/droidspaces']; cur=meta(target)
  if a.command=='activate':
   if not a.candidate or not a.candidate_sha256: fail('activate needs candidate and pinned SHA256')
   cand=Path(a.candidate)
   if not cand.is_file() or cand.is_symlink() or sha_file(cand)!=a.candidate_sha256.lower(): fail('candidate mismatch')
   check_elf(cand)
   if cur['sha256']!=orig['sha256']: fail('target differs from backup original; refusing activation')
   for rel,rec in m['files'].items():
    if rel=='bin/droidspaces': continue
    if meta(root/rel)['sha256']!=rec['sha256']: fail(f'config changed since backup: {rel}')
   data=cand.read_bytes(); md={'mode':orig['mode'],'uid':orig['uid'],'gid':orig['gid'],'selinux_b64':orig['selinux_b64']}
   try:
    atomic_install(target,data,md)
    if a.fault=='after-replace': raise RuntimeError('injected fault after replace')
   except BaseException as e:
    # Restore original atomically if the swap itself already happened.
    if target.exists() and sha_file(target)!=orig['sha256']:
     atomic_install(target,(backup/'bin/droidspaces').read_bytes(),orig)
     print('AUTO_ROLLBACK_OK',file=sys.stderr)
    fail(f'activation failed: {e}')
   now=meta(target)
   if now['sha256']!=a.candidate_sha256.lower() or now['mode']!=orig['mode'] or now['uid']!=orig['uid'] or now['gid']!=orig['gid'] or now['selinux_b64']!=orig['selinux_b64']: fail('post-activation verification failed')
   state={'active_sha256':now['sha256'],'original_sha256':orig['sha256'],'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
   (backup/'activated.json').write_text(json.dumps(state,indent=2)); os.chmod(backup/'activated.json',0o600)
   print(f'ACTIVATED {now["sha256"]}'); return 0
  # rollback restores the pinned original bytes/metadata atomically.
  if cur['sha256']!=orig['sha256']:
   atomic_install(target,(backup/'bin/droidspaces').read_bytes(),orig)
  now=meta(target)
  if now['sha256']!=orig['sha256'] or now['mode']!=orig['mode'] or now['uid']!=orig['uid'] or now['gid']!=orig['gid'] or now['selinux_b64']!=orig['selinux_b64']: fail('rollback verification failed')
  (backup/'rolled_back.json').write_text(json.dumps({'restored_sha256':orig['sha256'],'time':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2)); os.chmod(backup/'rolled_back.json',0o600)
  print(f'ROLLED_BACK {now["sha256"]}'); return 0
 # verify
 m=load_manifest(backup); verify_backup(backup,m); cur=meta(target)
 orig=m['files']['bin/droidspaces']['sha256']; active=None
 apth=backup/'activated.json'
 if apth.is_file(): active=json.loads(apth.read_text())['active_sha256']
 state='original' if cur['sha256']==orig else ('candidate' if cur['sha256']==active else 'unknown')
 print(json.dumps({'target':cur,'state':state,'configs_unchanged':all(meta(root/rel)['sha256']==rec['sha256'] for rel,rec in m['files'].items() if rel!='bin/droidspaces')},indent=2)); return 0 if state!='unknown' else 2

if __name__=='__main__': raise SystemExit(main())
