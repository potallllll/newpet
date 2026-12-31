#!/usr/bin/env python3
"""Read-only startup check for a *previously independently attested*, unprivileged clamd generation.
No network, installation, writes, keys or authority to trust a new vendor package or sign a manifest.
The service must exec this verifier then start the same read-only clamd/config/DB/library paths.
"""
import argparse, hashlib, json, os, pwd, re, subprocess, sys, time
from pathlib import Path
def require(ok,msg):
 if not ok:raise ValueError(msg)
def trusted(p,kind):
 p=Path(p);require(p.is_absolute() and p==p.resolve(strict=True),'non-canonical path')
 for a in (p,*p.parents):
  info=a.lstat();require(info.st_uid==0 and not info.st_mode & 0o022,'unexpected file ownership or write access')
 require((p.is_dir() if kind=='dir' else p.is_file()),'unexpected filesystem type');return p
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def parse_json(rows):
 vals={}
 for k,v in rows:require(k not in vals,'duplicate manifest field');vals[k]=v
 return vals
def check_runtime(j,rt,pid):
 lock=trusted(j['runtime_lock_file'],'file');require(lock.stat().st_size<=524288 and digest(lock)==j['runtime_lock_sha256'],'runtime lock digest mismatch')
 t=json.loads(lock.read_text(),object_pairs_hook=parse_json);up=t['upstream']
 require(t['schema']=='newpet-av-runtime-lock/v1' and t['architecture']=='amd64' and t['engine']=='1.4.7','unexpected runtime lock')
 require(up['sha256']=='3bbb8ac72e9f9238d51ec6d52d8c34ab78967061ce6d15908fcbe4c4fb2bea3a' and up['signer_fingerprint'].upper()=='5BADCA2665EF59DCF8A23D8B707F0DB480836771','unexpected upstream artifact')
 for name in ('signature_sha256','public_key_sha256'):require(re.fullmatch('[0-9a-f]{64}',up[name]),'unidentified upstream evidence')
 def rel(v):
  p=Path(v);require(v==p.as_posix() and not p.is_absolute() and '..' not in p.parts and len(p.parts)>=2,'invalid vendor path');return p
 vendor={}
 for it in t['vendor_files']:
  p=rel(it['path']);f=trusted(rt/p,'file');require(p not in vendor and digest(f)==it['sha256'],'vendor file mismatch');vendor[p]=f
 required={'sbin/clamd','bin/sigtool','lib/libclamav.so.12.0.3','lib/libclamunrar.so.12.0.3','lib/libclamunrar_iface.so.12.0.3'}
 require(required.issubset(map(str,vendor)),'incomplete vendor runtime')
 for link,target in t['soname_targets'].items():
  sym=rt/rel(link);actual=rel(target);trusted(sym.parent,'dir')
  require(sym.is_symlink() and sym.lstat().st_uid==0 and actual in vendor and sym.resolve(strict=True)==vendor[actual],'SONAME target mismatch')
 packages={}
 for pkg in t['system_packages']:
  n=pkg['name'];require(re.fullmatch('[a-z0-9][a-z0-9.+:-]*',n) and n not in packages and re.fullmatch('[0-9a-f]{64}',pkg['sha256']),'unknown package provenance')
  # Package archive SHA belongs to the separately authenticated release lock; recheck installed version and every mapped ELF byte.
  v=subprocess.run(['/usr/bin/dpkg-query','-W','-f=${Version}',n],capture_output=True,timeout=5)
  require(v.returncode==0 and v.stdout.decode()==pkg['version'],'system package version mismatch: '+n);packages[n]=pkg
 system=set()
 for x in t['system_elfs']:
  f=trusted(x['path'],'file')
  require((f.is_relative_to('/usr/lib') or f.is_relative_to('/usr/lib64')) and f not in system and x['package'] in packages and digest(f)==x['sha256'],'system ELF mismatch')
  system.add(f)
 mapped={rel(n) for n in t['mapped_vendor_elfs']};require(mapped.issubset(vendor) and system and {'lib/libclamunrar.so.12.0.3','lib/libclamunrar_iface.so.12.0.3'}.issubset(map(str,mapped)),'incomplete loaded library set')
 if pid is not None:
  require(pid>1,'invalid clamd PID');proc=Path('/proc')/str(pid);exe=vendor[Path('sbin/clamd')]
  start=lambda:(proc/'stat').read_text().rsplit(')',1)[1].split()[19]
  before=start();require((proc/'exe').resolve(strict=True)==exe and proc.stat().st_uid==pwd.getpwnam(j['peer_user']).pw_uid,'unexpected running daemon')
  files=set()
  for line in (proc/'maps').read_text().splitlines():
   parts=line.split(maxsplit=5)
   if len(parts)==6 and 'x' in parts[1] and not parts[5].startswith('['):
    require(parts[5].startswith('/') and not parts[5].endswith(' (deleted)'),'unidentified executable mapping')
    mf=Path(parts[5]).resolve(strict=True);files.add(mf)
  expected=system|{vendor[n] for n in mapped}|{exe}
  require(files==expected and start()==before and (proc/'exe').resolve(strict=True)==exe,'running ELF map differs from reviewed lock')
 return digest(lock)
def main(a):
 m=trusted(a.manifest,'file');require(m.stat().st_size<=16384 and digest(m)==a.sha256,'manifest SHA mismatch')
 j=json.loads(m.read_text(),object_pairs_hook=parse_json);rt=trusted(a.prefix,'dir');db=trusted(a.db,'dir');conf=trusted(a.config,'file')
 require(j['schema']=='newpet-clamd-1' and j['engine']=='1.4.7','unexpected generation')
 runtime=check_runtime(j,rt,a.pid)
 # Library symlinks installed by the official package must land within the immutable generation.
 lib=trusted((rt/'lib/libclamav.so.12').resolve(strict=True),'file');require(lib.is_relative_to(rt/'lib'),'external library')
 daemon=trusted(rt/'sbin/clamd','file');sig=trusted(rt/'bin/sigtool','file');trusted(rt/'lib','dir')
 for p,k in [(daemon,'clamd_sha256'),(lib,'libclamav_sha256'),(conf,'config_sha256')]:require(digest(p)==j[k],k+' mismatch')
 expected={'main.cvd','daily.cvd','bytecode.cvd'};require({p.name for p in db.iterdir()}==expected,'unexpected database set')
 for name in sorted(expected):
  p=trusted(db/name,'file');require(digest(p)==j[name.split('.')[0]+'_sha256'],'database digest mismatch')
  verify=subprocess.run([sig,'--info',p],env={'LANG':'C','TZ':'UTC','LD_LIBRARY_PATH':str(rt/'lib')},capture_output=True,timeout=120)
  require(verify.returncode==0 and b'Verification OK.' in verify.stdout,'official signature not verified')
 with (db/'daily.cvd').open('rb') as f:header=f.read(512).decode('ascii').strip().split(':')
 require(len(header)>=9 and header[0]=='ClamAV-VDB' and header[2]==j['daily_serial'],'unexpected daily identifier')
 epoch=int(header[8]);require(0<=int(time.time())-epoch<=3*86400,'daily not current')
 require(time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(epoch))==j['daily_built_at'],'daily build instant mismatch')
 v=subprocess.run([daemon,'--config-file='+str(conf),'--version'],env={'LANG':'C','TZ':'UTC','LD_LIBRARY_PATH':str(rt/'lib')},capture_output=True,timeout=10)
 require(v.returncode==0 and v.stdout.decode().strip().split('/')[0]=='ClamAV 1.4.7','binary version mismatch')
 directives={}
 for line in conf.read_text().splitlines():
  line=line.strip()
  if not line or line.startswith('#'):continue
  key,_,value=line.partition(' ');key=key.lower();require(key not in directives,'duplicate clamd directive');directives[key]=value.strip()
 for k,v in {'databasedirectory':str(db),'officialdatabaseonly':'yes','failifcvdolderthan':'3','localsocket':j['socket'],
             'localsocketgroup':j['socket_group'],'localsocketmode':'660','concurrentdatabasereload':'no','selfcheck':'0'}.items():
  require(directives.get(k,'').lower()==v.lower() if k not in ('localsocket','databasedirectory','localsocketgroup') else directives.get(k)==v,'configuration mismatch: '+k)
 require(not {'tcpsocket','tcpaddr','include','example'}.intersection(directives),'unexpected listener or supplemental configuration')
 print('GENERATION_OK',a.sha256,'runtime_lock='+runtime,'actual_maps='+('verified' if a.pid else 'pending-post-start'),'engine=1.4.7 daily='+j['daily_serial'])
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--pid',type=int,help='post-start: compare actual running executable mappings before admitting requests')
 for k in ('manifest','sha256','prefix','db','config'):ap.add_argument('--'+k,required=True)
 try:main(ap.parse_args())
 except (ValueError,OSError,KeyError,subprocess.SubprocessError) as ex:sys.exit('GENERATION_REJECTED: '+str(ex))
