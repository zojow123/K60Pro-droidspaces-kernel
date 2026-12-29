#!/usr/bin/env python3
import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path as P
ROOT=P('txtest').resolve(); shutil.rmtree(ROOT,ignore_errors=True)
ws=ROOT/'Droidspaces'; (ws/'bin').mkdir(parents=True); (ws/'Containers'/'server').mkdir(parents=True); (ws/'Containers'/'gpu').mkdir(parents=True)
sys.path.insert(0,str(P('.').resolve()))
import runtime_tx as rt
origbin=P('../pids5-760/src/output/droidspaces-aarch64').read_bytes()
cand=P('src/output/droidspaces-aarch64').read_bytes()
(ws/'bin'/'droidspaces').write_bytes(origbin); os.chmod(ws/'bin'/'droidspaces',0o755)
orig={}
for n in ('server','gpu'):
 orig[n]=(P('prod-config-copies')/(n+'.conf')).read_bytes(); p=ws/'Containers'/n/'container.config'; p.write_bytes(orig[n]); p.chmod(0o644)
def sha(p): return hashlib.sha256(P(p).read_bytes()).hexdigest()
def run(args,ok=True):
 z=subprocess.run([sys.executable,'-B']+args,text=True,capture_output=True); out=(z.stdout+z.stderr).strip()
 print("RUN",P(args[0]).name,args[1],args[2:],'rc',z.returncode); print(out[:1200])
 if ok: assert z.returncode==0,(args,z.returncode,out)
 return z
csha=hashlib.sha256(cand).hexdigest()
# --- binary tool ---
bk=ROOT/'bin-backup'
z=run(['runtime_tx.py','preflight','--root',str(ws),'--backup-dir',str(bk),'--candidate',str(P('src/output/droidspaces-aarch64')),'--candidate-sha256',csha,'--offline'])
assert json.loads(z.stdout)['ready_for_activation']
run(['runtime_tx.py','backup','--root',str(ws),'--backup-dir',str(bk),'--candidate',str(P('src/output/droidspaces-aarch64')),'--candidate-sha256',csha,'--offline'])
z=run(['runtime_tx.py','activate','--root',str(ws),'--backup-dir',str(bk),'--candidate',str(P('src/output/droidspaces-aarch64')),'--candidate-sha256',csha,'--offline','--fault','after-replace'],ok=False)
assert z.returncode!=0 and 'AUTO_ROLLBACK_OK' in z.stderr and sha(ws/'bin'/'droidspaces')==hashlib.sha256(origbin).hexdigest(); print('BIN_AUTO_ROLLBACK_OK')
run(['runtime_tx.py','activate','--root',str(ws),'--backup-dir',str(bk),'--candidate',str(P('src/output/droidspaces-aarch64')),'--candidate-sha256',csha,'--offline'])
assert sha(ws/'bin'/'droidspaces')==csha and (ws/'bin'/'droidspaces').stat().st_mode&0o777==0o755; print('BIN_ACTIVATE_OK')
run(['runtime_tx.py','rollback','--root',str(ws),'--backup-dir',str(bk),'--offline'])
assert sha(ws/'bin'/'droidspaces')==hashlib.sha256(origbin).hexdigest(); print('BIN_ROLLBACK_OK')
# --- config tool, both containers ---
for n in ('server','gpu'):
 dbk=ROOT/('cfg-backup-'+n)
 z=run(['config_tx_760.py','preflight','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline'])
 j=json.loads(z.stdout); dsha=j['desired']['sha256']; assert j['current']['sha256']==hashlib.sha256(orig[n]).hexdigest()
 run(['config_tx_760.py','backup','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline'])
 cfg=ws/'Containers'/n/'container.config'
 cfg.write_bytes(orig[n]+b'# drift\n')
 z=run(['config_tx_760.py','activate','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline'],ok=False)
 assert z.returncode!=0 and 'drifted' in z.stderr; cfg.write_bytes(orig[n]); print('CFG_DRIFT_REFUSED',n)
 z=run(['config_tx_760.py','activate','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline','--fault','after-replace'],ok=False)
 assert z.returncode!=0 and 'AUTO_ROLLBACK_OK' in z.stderr and cfg.read_bytes()==orig[n]; print('CFG_AUTO_ROLLBACK_OK',n)
 run(['config_tx_760.py','activate','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline'])
 new=cfg.read_bytes(); assert sha(cfg)==dsha
 removed=b'nested_pids=1\n'; assert new==orig[n].replace(removed,b'',1) and b'nested_pids' not in new and b'pids_limit=' in new
 assert cfg.stat().st_mode&0o777==0o644; print('CFG_ACTIVATE_OK',n,dsha)
 z=run(['config_tx_760.py','verify','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline'])
 assert json.loads(z.stdout)['state']=='desired'
 bad=ROOT/('bad-'+n); shutil.copytree(dbk,bad); bp=bad/'container.config'; bp.write_bytes(bp.read_bytes()[:-1]+b'X')
 z=run(['config_tx_760.py','rollback','--root',str(ws),'--backup-dir',str(bad),'--container',n,'--offline'],ok=False)
 assert z.returncode!=0 and 'backup config content changed' in z.stderr and sha(cfg)==dsha; print('CFG_BAD_BACKUP_REFUSED',n)
 run(['config_tx_760.py','rollback','--root',str(ws),'--backup-dir',str(dbk),'--container',n,'--offline'])
 assert cfg.read_bytes()==orig[n] and sha(cfg)==hashlib.sha256(orig[n]).hexdigest(); print('CFG_ROLLBACK_OK',n)
# prod offline refused
z=run(['config_tx_760.py','preflight','--root','/data/local/Droidspaces','--backup-dir',str(ROOT/'b9'),'--container','server','--offline'],ok=False)
assert z.returncode!=0 and 'forbidden on production root' in z.stderr; print('PROD_OFFLINE_FORBIDDEN')
print('ALL_UPGRADE_TX_TESTS_PASS')
