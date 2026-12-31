"""Disposable fixture ONLY. Caller must first stop API/worker/scanner/GC writers and close outstanding writes.
No production paths, existing DBs, source deletes, credentials in output, backup key export, or execution privileges.
Bounded small synthetic drill, not an all-size production backup agent or off-host DR claim.
"""
import base64, datetime, hashlib, json, os, re, secrets, stat, subprocess, tempfile, time
from decimal import Decimal
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from native_fixture import DisposableServices
from verify_k2 import port

CAP=64*1024*1024
KEY=re.compile(r'[0-9a-f]{64}\Z')
MAGIC=b'newpet-isolated-media-backup-v1:'
def require(x,msg):
    if not x:raise ValueError(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def canon(o):return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')
def b64(b):return base64.b64encode(b).decode('ascii')
def decode(s):return base64.b64decode(s,validate=True)
def conn(n):
    require(n.verified and Path(n.sql('SELECT @@datadir',True)).resolve()==n.dir/'isolated-mysql','not owned disposable database')
    return n.connector.connect(host='127.0.0.1',port=n.mysql_port,user='root',password=n.admin,database='newpet_dev',
      connection_timeout=5,read_timeout=90,write_timeout=90,use_pure=True,autocommit=True,allow_local_infile=False)
def norm(v):
    if isinstance(v,Decimal):return {"decimal":format(v,"f")}
    if isinstance(v,datetime.timedelta):return str(v)
    if isinstance(v,(bytearray,bytes)):return {'hex':bytes(v).hex()}
    if isinstance(v,(datetime.datetime,datetime.date)):return v.isoformat()
    return v
def rows(cur,q):
    cur.execute(q); names=cur.column_names
    return [dict(zip(names,map(norm,row))) for row in cur.fetchall()]
def facts(cur):
    # All metadata including identity, original key/version/digest, scopes, timestamps and detached history.
    # audit records include verification dimensions/policy when the real bridge emits them.
    tables=('private_media','private_media_attachment','store','audit_log','idempotency_record','flyway_schema_history')
    out={}
    for name in tables:
        r=rows(cur,'SELECT * FROM '+name);out[name]=sorted(r,key=canon)
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE' ORDER BY table_name")
    names=[x[0] for x in cur.fetchall()]
    for name in names:
        require(re.fullmatch(r'[a-zA-Z_0-9]+',name),'unexpected table');cur.execute('SELECT COUNT(*) FROM '+name)
        out.setdefault('row-counts',{})[name]=int(cur.fetchone()[0])
    return out
def ascii_col(v):return bytes.fromhex(v['hex']).decode('ascii') if isinstance(v,dict) else v
def expected(f):
    expected={}
    for m in f['private_media']:
        verified=m['verified_at'] is not None
        require(verified==(m['object_version'] is not None and m['verified_sha256'] is not None),'inconsistent facts')
        if not verified:continue
        k=ascii_col(m['object_key']);sha=m['verified_sha256']['hex'];ver=ascii_col(m['object_version'])
        require(KEY.fullmatch(k) and KEY.fullmatch(sha) and ver=='v1-'+sha and k not in expected,'unsupported or conflicting physical receipt')
        expected[k]=(sha,m['declared_size'],ver)
    return expected
def controlled_dir(d):
    require(d.is_absolute() and d==d.resolve(strict=True),'not canonical directory')
    s=d.lstat();require(stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode)==0o700 and s.st_uid==os.getuid(),'not owned private directory')
def contents(p,sz):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW);
    with os.fdopen(fd,'rb') as fh:
        s=os.fstat(fd);require(stat.S_ISREG(s.st_mode) and stat.S_IMODE(s.st_mode)==0o400 and s.st_uid==os.getuid()
            and s.st_nlink==1 and 0<sz<=10*1024*1024 and s.st_size==sz,'unsafe sealed object')
        b=fh.read(sz+1);require(len(b)==sz,'incomplete file');return b
def verify(doc,allow_blobs=None):
    require(set(doc)=={'snapshot_id','dump','dump_sha256','facts','blobs','orphan_count','draft_count'},'unrecognized envelope')
    require(re.fullmatch('[0-9a-f]{32}',doc['snapshot_id']),'snapshot id')
    require(digest(decode(doc['dump']))==doc['dump_sha256'],'dump mismatch'); exp=expected(doc['facts'])
    blobs=doc['blobs'] if allow_blobs is None else allow_blobs
    require(set(exp)==set(blobs),'missing or unexpected snapshot files')
    for k,(sha,size,ver) in exp.items():
        z=decode(blobs[k]); require(len(z)==size and digest(z)==sha and ver=='v1-'+digest(z),'mismatched bytes/version')
def capture(n,root,key):
    controlled_dir(root);area=root/'sealed';controlled_dir(area);controlled_dir(root/'quarantine')
    t=time.monotonic()
    with conn(n) as c, c.cursor() as cur:
        # Dedicated connection holds the lock across both the dump and all physical reads.
        # External file writes are separately drained/stopped by the enclosing disposable test.
        cur.execute('FLUSH TABLES WITH READ LOCK')
        try:
            f=facts(cur); exp=expected(f);require(0<len(exp)<=1000,'empty/too-large drill')
            dump=subprocess.check_output([str(n.client.with_name('mysqldump'+n.ext)),'--no-defaults','-h127.0.0.1',
                '-P'+str(n.mysql_port),'-uroot','--no-tablespaces','--hex-blob','--skip-lock-tables','--single-transaction',
                '--set-gtid-purged=OFF','newpet_dev'],env={**os.environ,'MYSQL_PWD':n.admin},stderr=subprocess.PIPE,timeout=60)
            require(0<len(dump)<=CAP//4 and b'CREATE TABLE `private_media`' in dump,'incomplete/oversized source')
            listing={p.name for p in area.iterdir()};blobs={}
            for k,(sha,size,ver) in exp.items():
                b=contents(area/(k+'.blob'),size);require(digest(b)==sha,'mismatched database and file');blobs[k]=b64(b)
            require(all(KEY.fullmatch(name.removesuffix('.blob')) and name.endswith('.blob') for name in listing),'unclassified sealed path')
            orphan=len(listing-{k+'.blob' for k in exp});draft_count=sum(1 for _ in (root/'quarantine').iterdir())
            require(f==facts(cur) and listing=={p.name for p in area.iterdir()},'changed during capture')
            sid=secrets.token_hex(16);doc=dict(snapshot_id=sid,dump=b64(dump),dump_sha256=digest(dump),facts=f,blobs=blobs,orphan_count=orphan,draft_count=draft_count)
            verify(doc);body=canon(doc);require(len(body)<=CAP,'drill snapshot limit')
        finally:cur.execute('UNLOCK TABLES')
    nonce=os.urandom(12); aad=MAGIC+sid.encode('ascii')
    return (sid, nonce+AESGCM(key).encrypt(nonce,body,aad),round(time.monotonic()-t,3))
def unpack(sid,cipher,key):
    require(len(cipher)<=CAP+64,'drill capacity'); doc=json.loads(AESGCM(key).decrypt(cipher[:12],cipher[12:],MAGIC+sid.encode('ascii')))
    require(doc['snapshot_id']==sid,'snapshot id mismatch');verify(doc);return doc
def names(sql):return sql("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE' ORDER BY table_name")
def hook(base,sql,restart,client,root):
    """Called only after the isolated fixture has actually stopped all writers; root is its private media directory."""
    require(base.startswith('http://127.0.0.1:'),'disposable loopback only')
    if not getattr(restart,'newpet_writers_quiesced',False):raise ValueError('caller must stop its isolated JVM/worker and attest drained writes')
    root=Path(root);n=sql.native;key=AESGCM.generate_key(bit_length=256)
    sid,cipher,cap_sec=capture(n,root,key)
    # No cleartext dump/key persisted. The AES key is ephemeral in this synthetic test.
    with tempfile.TemporaryDirectory(prefix='newpet-matched-restore-') as tmp:
        wd=Path(tmp);o=wd/'snapshot.aead'
        with o.open('xb') as f:os.chmod(o,0o600);f.write(cipher);f.flush();os.fsync(f.fileno())
        wire=o.read_bytes(); doc=unpack(sid,wire,key);exp=expected(doc['facts']); k=next(iter(exp))
        for label,badkey,wrongid,blob in [('tamper',key,sid,wire[:-1]+bytes([wire[-1]^1])),('wrong-key',AESGCM.generate_key(bit_length=256),sid,wire),('wrong-snapshot',key,'0'*32,wire)]:
            try:unpack(wrongid,blob,badkey)
            except InvalidTag:pass
            else:raise ValueError(label+' was not rejected')
        for changed in [{i:v for i,v in doc['blobs'].items() if i!=k},{**doc['blobs'],k:b64(b'not the same bytes')},
                        {**doc['blobs'],'f'*64:b64(b'orphan')}]:
            try:verify(doc,changed)
            except ValueError:pass
            else:raise ValueError('mismatched file set was not rejected')
        a,b=port(),port()
        while a==b:b=port()
        restore=DisposableServices(wd,a,b,secrets.token_hex(24));t=time.monotonic()
        try:
            restore.start();require(restore.mysql_port!=n.mysql_port and restore.dir!=n.dir and not names(restore.sql),'not a fresh independent DB instance')
            subprocess.run([str(restore.client),'--no-defaults','-h127.0.0.1','-P'+str(restore.mysql_port),'-uroot','newpet_dev'],
                input=decode(doc['dump']),env={**os.environ,'MYSQL_PWD':restore.admin},check=True,timeout=60,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            with conn(restore) as c,c.cursor() as cur:require(facts(cur)==doc['facts'],'logical dump mismatches snapshot authority')
            area=wd/'private-recovery';area.mkdir(mode=0o700); (area/'sealed').mkdir(mode=0o700);(area/'quarantine').mkdir(mode=0o700)
            for k,(sha,sz,ver) in exp.items():
                out=area/'sealed'/(k+'.blob')
                with open(out,'xb') as dst:os.fchmod(dst.fileno(),0o400);dst.write(decode(doc['blobs'][k]));dst.flush();os.fsync(dst.fileno())
                require(digest(contents(out,sz))==sha,'recovered bytes mismatch')
            fd=os.open(area/'sealed',os.O_RDONLY|os.O_DIRECTORY);os.fsync(fd);os.close(fd)
            require({x.name for x in (area/'sealed').iterdir()}=={k+'.blob' for k in exp},'published unknown object')
            m=doc['facts']['private_media'];at=doc['facts']['private_media_attachment']
            stats=dict(verified=sum(i['media_state']=='verified' for i in m),revoked=sum(i['media_state']=='revoked' for i in m),
              pending=sum(i['media_state']=='pending' for i in m),active_attachments=sum(i['detached_at'] is None for i in at),
              detached_attachments=sum(i['detached_at'] is not None for i in at),restored_versions=len(exp),orphan_sealed_not_promoted=doc['orphan_count'],
              source_drafts_not_published=doc['draft_count'],tables=len(doc['facts']['row-counts']),cipher_bytes=len(wire),capture_seconds=cap_sec,
              restore_seconds=round(time.monotonic()-t,3),same_host=True)
            print('PASS matched recovery: database and files under a single writer barrier; actual second MySQL instance, same host; all media facts and attached/detached rows compared, all table counts; clean empty target; 6 negative checks; '+json.dumps(stats,sort_keys=True),flush=True)
            return stats
        finally:restore.stop()
