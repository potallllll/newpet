"""One-shot test callback: export ONLY an owned Docker synthetic run from the reviewed standard-JAR fixture.
No production endpoints permitted. No unwrapped key, dump or plaintext published. Requires the approved GitHub job.
"""
import base64,hashlib,io,ipaddress,json,os,re,secrets,stat,subprocess,sys,time
from pathlib import Path
from types import SimpleNamespace
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'tools/isolated-private-media')]
import matched_recovery as m
from ab_wire_receipt import host
if hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()!='61104776bea9d5f557e003cd68d1f5691405020d6d478bd7e85a76ff35f3abd0':raise RuntimeError("backup helper differs from reviewed input")
def require(x,msg):
 if not x:raise ValueError(msg)
def marker():
 repo=os.environ['GITHUB_REPOSITORY'];run=os.environ['GITHUB_RUN_ID'];attempt=os.environ['GITHUB_RUN_ATTEMPT']
 require(repo=='potallllll/newpet' and run.isdecimal() and attempt.isdecimal() and os.environ.get('GITHUB_EVENT_NAME')=='push' and os.environ.get('GITHUB_ACTIONS')=='true','approved synthetic job required')
 return hashlib.sha256((repo+':'+run+':'+attempt).encode()).hexdigest()[:32]
def former_token(run):return base64.urlsafe_b64encode(hashlib.sha256(('NONPRODUCTION-FIXTURE-ONLY:'+run).encode()).digest()).decode().rstrip('=')
def prepare(client,api,sql,staff,customer,sp,mid,data):
 run=marker()
 # The combined source has already replaced a genuinely scanned photo through a real service PUT.
 history=sql("SELECT DISTINCT m.private_media_id FROM private_media m JOIN private_media_attachment a ON a.private_media_id=m.private_media_id AND a.detached_at IS NOT NULL AND a.resource_kind='service_record' WHERE m.media_purpose='service_photo' AND m.media_state='verified' AND NOT EXISTS (SELECT 1 FROM private_media_attachment a2 WHERE a2.private_media_id=m.private_media_id AND a2.detached_at IS NULL) ORDER BY m.private_media_id").splitlines()
 require(history and all(x.isdecimal() for x in history),'missing previous real detach from combined save')
 old=history[0];client.download(customer,old,404)
 link=client.download(customer,mid)['download_url'];proof=client.proof(customer,link,'GET')['proof'];require(client.bytes(link,'GET',proof)==data,'current source original mismatch')
 # Deliberate isolated operator state on already-scanned, already-detached history; no verified row manufactured.
 require(sql("UPDATE private_media SET media_state='revoked',revoked_at=UTC_TIMESTAMP(3) WHERE media_state='verified' AND private_media_id="+old+"; SELECT ROW_COUNT()")=='1','cannot construct synthetic revoked-history case')
 pending=client.create(staff,data,'r1-pending');client.put(staff,pending,data)
 require(sql("SELECT COUNT(*) FROM private_media WHERE private_media_id="+pending['media_id']+" AND media_state='pending'")=='1','expected real pending draft')
 d=hashlib.sha256(former_token(run).encode()).hexdigest();old=hashlib.sha256(customer['token'].encode()).hexdigest()
 sql("INSERT INTO auth_miniapp_session(token_digest,appid,app_audience,platform_user_id,auth_version,session_epoch,store_id,staff_id,staff_session_generation,store_staff_session_generation,issued_at,idle_expires_at,hard_expires_at) SELECT UNHEX('"+d+"'),appid,app_audience,platform_user_id,auth_version,session_epoch,store_id,staff_id,staff_session_generation,store_staff_session_generation,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 6 HOUR,UTC_TIMESTAMP(3)+INTERVAL 12 HOUR FROM auth_miniapp_session WHERE token_digest=UNHEX('"+old+"')")
 client.request('GET','/api/v1/auth/session',who={'audience':'customer','token':former_token(run)})
 print("PASS actual attachment replacement and old read denial; controlled synthetic detached original marked revoked; synthetic former session positive control",flush=True)

def export(tag,db,me,sql,dc,out,execsh,rootpw,manifest,jar,data):
 run=marker();head=os.environ['GITHUB_SHA'];require(re.fullmatch('[0-9a-f]{40}',head),'wrong Git ref')
 require(not os.environ.get('ACTIONS_STEP_DEBUG') and os.environ.get('NEWPET_SYNTHETIC_R1')=='YES','opt-in required')
 for obj in (db,me):require(out('inspect','-f','{{index .Config.Labels "newpet.media.fixture"}}',obj)==tag,'not own container')
 require(re.fullmatch('npmit[a-f0-9]{8}',tag) and db==tag+'db' and me==tag+'app','expected isolated synthetic names')
 require(not out('port',db,'3306/tcp',check=False),'database must not be published')
 ip=out('inspect','-f','{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}',db);require(ipaddress.ip_address(ip).is_private,'private bridge only')
 require(re.fullmatch('[0-9a-f]{64}',manifest),'scanner attestation missing')
 outdir=Path(os.environ['NEWPET_AB_OUT']);require(outdir.is_absolute() and outdir.resolve()==outdir and not any(outdir.iterdir()) and stat.S_IMODE(outdir.stat().st_mode)==0o700,'empty private output required')
 cert=Path(os.environ['NEWPET_AB_RECIPIENT_PEM']).read_bytes();pub=serialization.load_pem_public_key(cert);require(isinstance(pub,rsa.RSAPublicKey) and pub.key_size==3072 and pub.public_numbers().e==65537,'recipient key type')
 fp=m.digest(pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo));require(fp==os.environ['NEWPET_AB_APPROVED_RECIPIENT_SHA'],'unapproved recipient')
 execsh('set -e; p=$(pgrep -u npapi -x java); test $(echo $p | wc -w) = 1; kill -TERM $p; for i in $(seq 1 120); do test ! -e /proc/$p && break; sleep .25; done; test ! -e /proc/$p; a=$(pgrep -u npav -x clamd); test $(echo $a | wc -w) = 1; kill -TERM $a; for i in $(seq 1 100); do test ! -e /proc/$a && break; sleep .25; done; test ! -e /proc/$a')
 import mysql.connector
 # Only ephemeral private Docker network; root socket account remains inside the owned DB container.
 pw=secrets.token_hex(24);sql("CREATE USER 'np_r1_reader'@'%' IDENTIFIED BY '"+pw+"'; GRANT SELECT ON newpet_dev.* TO 'np_r1_reader'@'%'; GRANT RELOAD ON *.* TO 'np_r1_reader'@'%'")
 root='/var/lib/npmedia'
 def names(kind):
  return set(out('exec','-u','npapi',me,'find',root+'/'+kind,'-mindepth','1','-maxdepth','1','-printf','%f\\n').splitlines())
 try:
  with mysql.connector.connect(host=ip,user='np_r1_reader',password=pw,database='newpet_dev',charset='utf8mb4',autocommit=True,use_pure=True,allow_local_infile=False,connection_timeout=5,read_timeout=95,write_timeout=95) as c,c.cursor() as cur:
   cur.execute('FLUSH TABLES WITH READ LOCK')
   try:
    f=m.facts(cur);exp=m.expected(f);require(2<=len(exp)<=20,'unexpected source fixture size')
    require(any(v['media_state']=='revoked' for v in f['private_media']) and any(v['detached_at'] is not None for v in f['private_media_attachment']),'no revoked/history')
    dump=dc('exec','-e','MYSQL_PWD='+rootpw,db,'mysqldump','--no-defaults','--default-character-set=utf8mb4','--no-tablespaces','--hex-blob','--skip-lock-tables','--single-transaction','--set-gtid-purged=OFF','-uroot','newpet_dev').stdout
    require(0<len(dump)<=m.CAP//4 and b'CREATE TABLE `private_media`' in dump,'invalid dump')
    listing=names('sealed');drafts=names('quarantine');require(all(re.fullmatch('[a-f0-9]{64}[.]blob',n) for n in listing|drafts),'unexpected file')
    from combined_saves import picture
    # Exact bytes only from reviewed in-code, non-personal 4x4 PNG generators; do not accept arbitrary DB payloads.
    whitelist={m.digest(raw):raw for raw in [data,*(picture(n) for n in (72,48,94,146,10,11,12,13,14))]}
    blobs={}
    for k,(h,sz,version) in exp.items():
     require(h in whitelist and sz==len(whitelist[h]),'refusing any non-reviewed synthetic image')
     file=root+'/sealed/'+k+'.blob';require(out('exec','-u','npapi',me,'stat','-c','%a:%h:%U:%s',file)=='400:1:npapi:'+str(sz),'unexpected ownership')
     raw=dc('exec','-u','npapi',me,'cat',file).stdout;require(raw==whitelist[h],'not the exact synthetic PNG');blobs[k]=m.b64(raw)
    require(f==m.facts(cur) and listing==names('sealed') and drafts==names('quarantine'),'snapshot changed')
    sid=secrets.token_hex(16);doc=dict(snapshot_id=sid,dump=m.b64(dump),dump_sha256=m.digest(dump),facts=f,blobs=blobs,orphan_count=len(listing-{k+'.blob' for k in exp}),draft_count=len(drafts));m.verify(doc)
    body=m.canon(doc);require(len(body)<=m.CAP,'oversize snapshot')
   finally:cur.execute('UNLOCK TABLES')
 finally:sql("DROP USER 'np_r1_reader'@'%'")
 dek=AESGCM.generate_key(bit_length=256);nonce=os.urandom(12);wire=nonce+AESGCM(dek).encrypt(nonce,body,m.MAGIC+sid.encode('ascii'))
 wrapped=pub.encrypt(dek,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None));del dek,body,dump,doc,blobs
 def save(name,value):
  with os.fdopen(os.open(outdir/name,os.O_WRONLY|os.O_EXCL|os.O_CREAT|os.O_NOFOLLOW,0o600),'wb') as f:f.write(value);f.flush();os.fsync(f.fileno())
 sha=m.digest(wire);receipt=dict(schema=1,snapshot=sid,cipher_bytes=len(wire),cipher_sha256=sha)
 save('snapshot.aead',wire);save('wrapped-key.bin',wrapped);save('receipt.json',m.canon(receipt))
 save('a-wire.json',m.canon(host(SimpleNamespace(role='A',run=run,snapshot=sid,cipher=outdir/'snapshot.aead'))))
 t=dict(schema=1,synthetic_only=True,repo=os.environ['GITHUB_REPOSITORY'],head_sha=head,run_id=os.environ['GITHUB_RUN_ID'],attempt=os.environ['GITHUB_RUN_ATTEMPT'],run_nonce=run,snapshot=sid,recipient_spki_sha256=fp,wrapped_key_sha256=m.digest(wrapped),source_jar_sha256=m.digest(Path(jar).read_bytes()),scanner_manifest_sha256=manifest)
 save('transfer.json',m.canon(t));require(len(list(outdir.iterdir()))==5 and len(wrapped)==384,'unexpected artifact shape')
 print('PASS synthetic capture; actual source writers stopped, MySQL shared watermark, verified file bytes, receipts and independently wrapped one-time key',flush=True)
