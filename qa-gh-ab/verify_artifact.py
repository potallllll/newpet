"""Download a single exact permitted public synthetic Actions artifact to a fresh directory; verify before extraction.
No credentials or external URLs are printed. gh CLI must already be authenticated for Actions read.
"""
import argparse,datetime as dt,hashlib,io,json,os,re,stat,subprocess,tempfile,zipfile
from pathlib import Path
REPO="potallllll/newpet"
BRANCH="audit/newpet-synthetic-r1-20261231"
WF=".github/workflows/newpet-synthetic-r1.yml"
LIMIT=64*1024*1024+64
FP="7c2fe64862ca505d39bad83e138e56e8937256f7963e8b69ce53f8ef8ffb183a"
NAMES={"snapshot.aead","receipt.json","wrapped-key.bin","a-wire.json","transfer.json"}
def need(v,s):
 if not v:raise ValueError(s)
def gh(path):
 return json.loads(subprocess.check_output(["gh","api","repos/"+REPO+"/actions/"+path],timeout=25))
def check_zip(raw,run,attempt,head,expected_jar):
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  n=z.infolist();need(len(n)==5 and {x.filename for x in n}==NAMES,"not exactly five expected files")
  for x in n:
   need(not x.is_dir() and not stat.S_ISLNK(x.external_attr>>16) and not x.flag_bits&1 and 0<x.file_size<=(LIMIT if x.filename=="snapshot.aead" else 4096),"disallowed ZIP entry")
  need(sum(x.file_size for x in n)<=LIMIT+16384,"oversized artifact")
  f={k:z.read(k) for k in NAMES}
 r,t,w=(json.loads(f[k]) for k in ["receipt.json","transfer.json","a-wire.json"]);keyhash=hashlib.sha256(f['wrapped-key.bin']).hexdigest()
 need(set(r)=={'schema','snapshot','cipher_bytes','cipher_sha256'} and type(r['schema']) is int and r['schema']==1 and type(r['cipher_bytes']) is int,'unexpected source receipt schema')
 need(set(w)=={'schema','lane','role','run','snapshot','machine_tag','cipher_bytes','cipher_sha256','utc'} and type(w['schema']) is int and w['schema']==1 and w['lane']=='synthetic-offhost-wire' and re.fullmatch('[0-9a-f]{64}',w['machine_tag']) and re.fullmatch(r'20[0-9][0-9]-[0-9]{2}-[0-9]{2}T[0-9:.]+[+]00:00',w['utc']) and dt.datetime.fromisoformat(w['utc']).utcoffset()==dt.timedelta(0),'unexpected source wire receipt')
 require=set(t)=={"schema","synthetic_only","repo","head_sha","run_id","attempt","run_nonce","snapshot","recipient_spki_sha256","wrapped_key_sha256","source_jar_sha256","scanner_manifest_sha256"}
 need(require and t["schema"]==1 and t["synthetic_only"] is True and t["repo"]==REPO and t["head_sha"]==head and t["run_id"]==run and t["attempt"]==attempt and t["recipient_spki_sha256"]==FP and t["wrapped_key_sha256"]==keyhash and len(f['wrapped-key.bin'])==384,"unexpected source or key metadata")
 need(t['source_jar_sha256']==expected_jar and re.fullmatch('[0-9a-f]{64}',t['scanner_manifest_sha256']),'wrong source candidate')
 rn=hashlib.sha256((REPO+':'+run+':'+attempt).encode()).hexdigest()[:32];need(t['run_nonce']==w['run']==rn and w['role']=='A' and t['snapshot']==r['snapshot']==w['snapshot'] and re.fullmatch('[0-9a-f]{32}',t['snapshot']),'wrong batch')
 sha=hashlib.sha256(f['snapshot.aead']).hexdigest();need(sha==r['cipher_sha256']==w['cipher_sha256'] and r['cipher_bytes']==w['cipher_bytes']==len(f['snapshot.aead']),'wrong envelope')
 return f
def main():
 p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--attempt',required=True);p.add_argument('--head',required=True);p.add_argument('--jar',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 need(a.run.isdecimal() and a.attempt.isdecimal() and re.fullmatch('[0-9a-f]{40}',a.head) and re.fullmatch('[0-9a-f]{64}',a.jar),'invalid expected identifiers')
 r=gh('runs/'+a.run);need(r['repository']['full_name']==REPO and r['head_repository']['full_name']==REPO and r['event']=='push' and r['head_sha']==a.head and r['head_branch']==BRANCH and r['path']==WF and str(r['run_attempt'])==a.attempt and r['conclusion']=='success','wrong workflow run/attempt or failed run')
 arts=gh('runs/'+a.run+'/artifacts?per_page=100');name='newpet-synthetic-r1-'+a.run+'-'+a.attempt
 ar=[x for x in arts['artifacts'] if x['name']==name and not x['expired']];need(len(ar)==1,'missing/ambiguous/expired artifact')
 ar=ar[0];need(0<ar['size_in_bytes']<=LIMIT+1_000_000 and re.fullmatch('sha256:[0-9a-f]{64}',ar.get('digest','')),'no acceptable provider digest')
 with tempfile.TemporaryFile() as out:
  subprocess.run(['gh','api','repos/'+REPO+'/actions/artifacts/'+str(ar['id'])+'/zip'],stdout=out,check=True,timeout=90)
  size=out.tell();need(size==ar['size_in_bytes'] and size<=LIMIT+1_000_000,'wrong downloaded ZIP size');out.seek(0);raw=out.read()
 need('sha256:'+hashlib.sha256(raw).hexdigest()==ar['digest'],'GitHub ZIP digest mismatch')
 checked=check_zip(raw,a.run,a.attempt,a.head,a.jar)
 need(a.out.is_absolute() and not a.out.exists() and a.out.parent.resolve(strict=True)==a.out.parent,'use new canonical directory')
 a.out.mkdir(mode=0o700)
 for name,data in checked.items():
  with os.fdopen(os.open(a.out/name,os.O_WRONLY|os.O_EXCL|os.O_CREAT,0o600),'wb') as out:out.write(data)
 print(json.dumps(dict(artifact_id=ar['id'],provider_digest=ar['digest'],run=a.run,attempt=a.attempt,allowed_names=5,retention_expires_at=ar['expires_at'],key_unwrapped=False),sort_keys=True))
if __name__=='__main__':main()
