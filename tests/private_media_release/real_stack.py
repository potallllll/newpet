"""Private media release IT. Only creates loopback-published, labeled disposable containers without production access.
Provide the 1.4.7 official DEB + independently verified CVD directory and the standard backend jar.
The only seeded authority is synthetic K1 actors/sessions; bytes, verification, attachment and reads use the unmodified JAR.
"""
import argparse, base64, contextlib, hashlib, io, json, os, pathlib, re, secrets, shutil, socket, ssl, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error
from pathlib import Path
R=Path(__file__).resolve().parents[2];sys.path.insert(0,str(R/'tests/real_media_bridge'))
import exercise as e
from http.server import ThreadingHTTPServer
class Canonical(e.Client):
 def path(self,url):
  p=e.urlsplit(url);assert url.startswith(self.origin+'/api/v1/media/private/bytes/') and re.fullmatch('/api/v1/media/private/bytes/[A-Za-z0-9_-]{43}',p.path) and not p.query and not p.fragment;return p.path
 def request(self,method,path,**kw):return super().request(method,path.replace('/isolated-media/','/media/private/'),**kw)
def run(args):
 tag='npmit'+secrets.token_hex(4); lab='newpet.media.fixture='+tag
 me,db,rd=tag+'app',tag+'db',tag+'redis';net=tag+'net';pyvol=tag+'python'
 rootpw=secrets.token_hex(20);pw=secrets.token_hex(20);epoch=secrets.token_bytes(16);nonce=base64.b64encode(secrets.token_bytes(32)).decode()
 token=lambda:secrets.token_urlsafe(32)
 def dc(*v,data=None,check=True):
  result=subprocess.run(['docker',*map(str,v)],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=220)
  if check and result.returncode:
   # Do not print command inputs, including session or disposable DB credentials.
   raise RuntimeError('docker '+v[0]+' failed: '+result.stderr.decode(errors='replace')[-600:])
  return result
 def out(*v,**kw):return dc(*v,**kw).stdout.decode(errors='replace').strip()
 def sql(q):return out('exec','-i','-e','MYSQL_PWD='+rootpw,db,'mysql','--default-character-set=utf8mb4','-uroot','--batch','--raw','--skip-column-names','newpet_dev',data=q.encode())
 def poll(fn,sec=85):
  t=time.monotonic()+sec
  while time.monotonic()<t:
   try:
    got=fn()
    if got:return got
   except Exception:pass
   time.sleep(.7)
  raise RuntimeError('timed out waiting for fixture readiness')
 def execsh(sh):return out('exec','-i',me,'bash','-se',data=sh.encode())
 def who(uid,staff=False):
  t=token();d=hashlib.sha256(t.encode()).hexdigest();aud='staff' if staff else 'customer'
  sel=("SELECT t.store_id,t.staff_id,t.staff_session_generation,o.store_staff_session_generation FROM staff t JOIN store o ON o.store_id=t.store_id WHERE t.platform_user_id="+uid) if staff else None
  bound=sql(sel).split('\t') if sel else ['NULL']*4
  sql("INSERT INTO auth_miniapp_session(token_digest,appid,app_audience,platform_user_id,auth_version,session_epoch,store_id,staff_id,staff_session_generation,store_staff_session_generation,issued_at,idle_expires_at,hard_expires_at) SELECT UNHEX('%s'),'wx0000000000000003','%s',platform_user_id,auth_version,UNHEX('%s'),%s,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 2 HOUR,UTC_TIMESTAMP(3)+INTERVAL 12 HOUR FROM platform_user WHERE platform_user_id=%s"%(d,aud,epoch.hex(),','.join(bound),uid))
  return dict(audience=aud,token=t)
 def ready():
  with urllib.request.urlopen(f'http://127.0.0.1:{apiport}/actuator/health',timeout=2) as q:return q.status==200
 def jstart(enabled=True):
  dc('exec','-d','-e','NEWPET_AUTH_KEY='+nonce,'-e','NEWPET_SESSION_EPOCH='+base64.b64encode(epoch).decode(),'-e','NEWPET_DB_PASSWORD='+pw,me,'runuser','-u','npapi','--','sh','-c','umask 077; exec "$@" >/tmp/newpet-media-it-api.log 2>&1','sh','java','-Xms32m','-Xmx260m','-XX:ActiveProcessorCount=2','-Djava.awt.headless=true','-jar','/input/app.jar',
   '--newpet.media.origin='+client.origin,'--newpet.media.enabled='+str(enabled).lower(),'--newpet.media.root=/var/lib/npmedia','--newpet.media.quota-bytes=33554432','--newpet.media.reserve-free-bytes=2097152','--newpet.media.max-entries=100','--newpet.media.scanner.manifest=/srv/np/generation.json','--newpet.media.scanner.manifest-sha256='+manifest,'--server.address=0.0.0.0','--server.port=8080','--spring.datasource.url=jdbc:mysql://'+db+':3306/newpet_dev?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&allowPublicKeyRetrieval=true&sslMode=DISABLED','--spring.data.redis.host='+rd,'--spring.data.redis.port=6379','--spring.flyway.enabled=true','--newpet.auth.mock-auth-enabled=false')
 def clamd():dc('exec','-d','-e','TZ=UTC','-e','LD_LIBRARY_PATH=/srv/np/vendor/usr/local/lib',me,'runuser','-u','npav','--','/srv/np/vendor/usr/local/sbin/clamd','--foreground','--config-file=/srv/np/clamd.conf')
 def assert_clean():
  assert sql("SELECT COUNT(*) FROM payment_record")=='0'
 try:
  dc('network','create','--label',lab,net)
  dc('run','-d','--label',lab,'--name',db,'--network',net,'--memory','1050m','-e','MYSQL_DATABASE=newpet_dev','-e','MYSQL_USER=newpet_dev','-e','MYSQL_PASSWORD='+pw,'-e','MYSQL_ROOT_PASSWORD='+rootpw,'mysql:8.0.46','--default-time-zone=+00:00')
  dc('run','-d','--label',lab,'--name',rd,'--network',net,'--memory','96m','redis:7.4.11-alpine')
  # Same Ubuntu runtime as JRE/clamd; a read-only fixture Python installation runs the actual Linux release guard.
  dc('volume','create','--label',lab,pyvol)
  dc('run','--rm','--network','none','--label',lab,'--mount',f'type=volume,src={pyvol},dst=/qa-python','python:3.12-slim-bookworm','sh','-c','cp -a /usr/local/. /qa-python/')
  binds=['--mount',f'type=volume,src={pyvol},dst=/opt/qa-python,readonly']
  for src,dst in ((args.deb,'/input/vendor.deb'),*((Path(args.db)/n,'/db/'+n) for n in ('main.cvd','daily.cvd','bytecode.cvd')),(args.jar,'/input/app.jar'),(args.runtime_lock,'/input/runtime-lock.json'),(R/'tools/private-media/verify_clamd_generation.py','/input/verify.py'),(R/'tests/private_media_release/prepare_it.sh','/input/prep.sh')):
   binds+=['--mount',f'type=bind,src={Path(src).resolve()},dst={dst},readonly']
  dc('run','-d','--name',me,'--hostname','np-media-it','--network',net,'--label',lab,'--memory','2350m','--cpus','2','--cap-add','SYS_PTRACE','-p','127.0.0.1::8080',*binds,'eclipse-temurin:21-jre-noble','sleep','infinity')
  prep=execsh('bash -x /input/prep.sh');manifest=re.search(r'IT_VERIFIED_CVD_MANIFEST=([0-9a-f]{64})',prep).group(1)
  print('PASS pinned official DEB and exactly three verified CVDs; generation',manifest,flush=True)
  verifier="env PYTHONHOME=/opt/qa-python LD_LIBRARY_PATH=/opt/qa-python/lib /opt/qa-python/bin/python3 /input/verify.py --manifest /srv/np/generation.json --sha256 "+manifest+" --prefix /srv/np/vendor/usr/local --db /srv/np/db --config /srv/np/clamd.conf"
  print(execsh(verifier),flush=True)
  clamd();poll(lambda:execsh('test -S /run/npav/clamd.sock; echo yes')=='yes')
  print(execsh(verifier+' --pid "$(pgrep -x clamd)"'),flush=True)
  poll(lambda:sql('SELECT 1')=='1');apiport=int(out('port',me,'8080/tcp').split(':')[-1])
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);cert=p/'it.crt';pem=p/'it.key'
   subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(pem),'-out',str(cert)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=30)
   proxy=ThreadingHTTPServer(('127.0.0.1',0),e.Proxy);proxy.upstream=apiport
   tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,pem);proxy.socket=tls.wrap_socket(proxy.socket,server_side=True);threading.Thread(target=proxy.serve_forever,daemon=True).start()
   client=Canonical(proxy.server_address[1],ssl.create_default_context(cafile=str(cert)))
   execsh('mv /var/lib/npmedia /var/lib/npmedia-held')
   jstart();poll(ready)
   print('PASS standard jar boot; roles, medium routes and SQL migration ready',flush=True)
   sql((R/'infra/seed/local-test.sql').read_text(encoding='utf8').replace('YOUR_UNIFIED_APPID','wx0000000000000003'))
   staff=who('910002',True);customer=who('910001');founder=who('910001');data=e.png();dg=hashlib.sha256(data).hexdigest()
   api=e.k.http_client('http://127.0.0.1:'+str(apiport)+'/api/v1',set())
   api('getSessionContext','GET','/auth/session',**staff)
   client.create(staff,data,'it-cold-missing',want=503)
   assert sql('SELECT COUNT(*) FROM private_media')=='0'
   assert execsh('test ! -e /var/lib/npmedia; grep -q PRIVATE_MEDIA_UNAVAILABLE /tmp/newpet-media-it-api.log; echo yes')=='yes'
   execsh('mv /var/lib/npmedia-held /var/lib/npmedia')
   poll(lambda:client.create(staff,data,'it-cold-restored')['media_id'],20)
   print('PASS missing private volume during JVM start: authenticated business available, media returns 503 without writes or fallback, bounded recovery',flush=True)
   sid,sp,start,od=e.create_service(api,staff,customer)
   client.create(customer,data,'it-wrong-scope',want=403)
   a=client.create(staff,data,'it-staff-photo');mid=a['media_id'];assert client.create(staff,data,'it-staff-photo')['media_id']==mid
   one=client.put(staff,a,data);client.bytes(a['upload_url'],'PUT',one,data,404)
   assert client.complete(staff,mid,'it-staff-done')['acknowledged']
   assert client.complete(staff,mid,'it-staff-done')['acknowledged']
   assert sql("SELECT CONCAT(media_state,'|',LOWER(HEX(verified_sha256))) FROM private_media WHERE private_media_id="+mid)=='verified|'+dg
   assert sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(new_state,'$.scanner_policy')) FROM audit_log WHERE action_key='media.complete' AND object_id="+mid)=='clamav:g1:'+manifest
   client.download(staff,mid,404)
   if args.check_saves:
    from combined_saves import exercise as save_flow
    save_flow(client,api,sql,staff,customer,None,sp,sid,start,mid,data)
   else:
    photo={'comparison_group':'full_body','media_stage':'after','media_asset_ref':mid}
    api('completeService','POST',sp+'/complete',**staff,key='it-service-done',body={'service_record_version':start['service_record_version'],'post_service_has_new_abnormality':False,'media':[photo]})
   for role in [staff,customer]:
    link=client.download(role,mid)['download_url'];proof=client.proof(role,link,'GET')['proof']; assert client.bytes(link,'GET',proof)==data
   assert sql('SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id='+mid+' AND detached_at IS NULL')=='1'
   print('PASS actual service photo intent, one-use proof, real 1.4.7 verification, idempotent finish, business attach, owner+customer exact-byte read-back',flush=True)
   docs=[]
   for purpose in ['store_front','business_license']:
    a=client.create(founder,data,'it-reg-'+purpose,purpose,True);client.put(founder,a,data);md=a['media_id'];client.complete(founder,md,'it-done-'+purpose,True);docs.append(md)
   if args.check_saves:
    saved_store_count=sql('SELECT COUNT(*) FROM store')
    assert sql("SELECT COUNT(*) FROM idempotency_record WHERE action_key='media.complete."+docs[0]+"' AND record_state='completed'")=='1'
    sql("DELETE FROM idempotency_record WHERE action_key='media.complete."+docs[0]+"' AND record_state='completed'")
    client.request('POST','/api/v1/owner/store',who=founder,key='it-untrusted-first-store',b={'store_name':'Synthetic incomplete material','store_address':'Synthetic test','store_front_photo_ref':docs[0],'store_business_license_ref':docs[1]},want=404)
    assert sql('SELECT COUNT(*) FROM store')==saved_store_count and sql('SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id IN ('+','.join(docs)+')')=='0'
    replacement=client.create(founder,data,'combo-new-front','store_front',True);client.put(founder,replacement,data);docs[0]=replacement['media_id'];client.complete(founder,docs[0],'combo-new-front-done',True)
    print('PASS first registration rejects incomplete historical receipt without creating store/attachment; intact independently verified replacement succeeds',flush=True)
   result=client.request('POST','/api/v1/owner/store',who=founder,key='it-first-store',b={'store_name':'Synthetic media fixture','store_address':'Synthetic test location','store_front_photo_ref':docs[0],'store_business_license_ref':docs[1]},want=201)
   # Use real issued context switch, not direct document attachment or invented staff authority.
   switch=client.request('POST','/api/v1/auth/session/switch',who=founder,b={'target_context':'staff'})
   owner={'audience':'staff','token':switch['access_token']}
   for purpose,md in zip(['store_front','business_license'],docs):
    ep='/api/v1/media/private/materials/owner/current/'+purpose+'/'+md
    assert client.request('GET',ep,who=owner,binary=True)==data
    client.request('GET',ep,who=staff,want=404)
   print('PASS two newly registered real originals, store registration re-scope, original owner reads, other store denied',flush=True)
   prepurl='/api/v1/media/private/owner-materials/'
   pa=client.request('POST',prepurl+'upload-intents',who=owner,key='it-prep-front',b={'media_purpose':'store_front','mime_type':'image/png','size_bytes':len(data)},want=201)
   client.put(owner,pa,data);pm=pa['media_id'];client.request('POST',prepurl+pm+'/complete',who=owner,key='it-prep-done')
   assert client.request('GET','/api/v1/media/private/materials/owner/prepared/store_front/'+pm,who=owner,binary=True)==data
   client.request('GET','/api/v1/media/private/materials/owner/current/store_front/'+pm,who=owner,want=404)
   assert sql('SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id='+pm)=='0'
   print('PASS owner preparations never replace current photos; no review/shadow attachment',flush=True)
   # No test control endpoint. Stop only our own isolated clamd and verify ordinary APIs still work.
   lost=client.create(staff,data,'it-av-out');client.put(staff,lost,data);lm=lost['media_id']
   execsh("kill $(pgrep -x clamd); for x in $(seq 1 60); do test ! -S /run/npav/clamd.sock && exit 0; sleep .2; done; exit 1")
   client.complete(staff,lm,'it-av-out-done',want=503)
   client.create(staff,data,'it-av-no-intent',want=503);client.download(staff,mid,want=503)
   client.request('GET','/api/v1/media/private/materials/owner/current/store_front/'+docs[0],who=owner,want=503)
   assert sql("SELECT COUNT(*) FROM private_media WHERE private_media_id="+lm+" AND media_state='pending' AND object_version IS NULL")=='1'
   assert sql("SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id="+lm)=='0'
   api('getStaffService','GET',sp,**staff);assert_clean();print('PASS stopped AV rejects completion, no receipt/attachment, authenticated business still reads, 0 payments',flush=True)
   clamd();poll(lambda:client.download(staff,mid),45)
   assert client.complete(staff,lm,'it-av-out-done')['acknowledged']
   assert client.complete(staff,lm,'it-av-out-done')['acknowledged']
   assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='media.complete' AND object_id="+lm)=='1'
   execsh('mv /var/lib/npmedia /var/lib/npmedia-held');client.download(staff,mid,want=503)
   api('getStaffService','GET',sp,**staff);execsh('mv /var/lib/npmedia-held /var/lib/npmedia')
   two=client.download(staff,mid)['download_url'];assert client.bytes(two,'GET',client.proof(staff,two,'GET')['proof'])==data
   print('PASS stopped AV blocks new writes and private reads; genuine recovery seals exactly once; hot storage outage isolates media only and original bytes return intact',flush=True)
   if args.check_saves:
    import verify_service_photo_saves as original
    from combined_saves import picture
    def actual_upload(n):
     raw=picture(10+n-971001);obj=client.create(staff,raw,'states-intent-'+str(n));client.put(staff,obj,raw);md=obj['media_id'];client.complete(staff,md,'states-complete-'+str(n))
     assert sql("SELECT CONCAT(media_state,'|',LOWER(HEX(verified_sha256))) FROM private_media WHERE private_media_id="+md)=='verified|'+hashlib.sha256(raw).hexdigest()
     return md
    def restart_api(enabled):
     execsh('test "$(hostname)" = np-media-it; pkill -TERM -u npapi -x java; for x in $(seq 1 100); do pgrep -u npapi -x java >/dev/null || exit 0; sleep .2; done; exit 1')
     jstart(enabled);poll(ready)
    original.exercise('http://127.0.0.1:'+str(apiport)+'/api/v1',sql,restart_api,lambda:(who('910002',True),who('910001')),actual_upload,owner)
   proxy.shutdown();proxy.server_close()
 finally:
  for obj in [me,rd,db]:
   if out('inspect','-f','{{index .Config.Labels "newpet.media.fixture"}}',obj,check=False)==tag:dc('rm','-f','-v',obj,check=False)
  if out('volume','inspect','-f','{{index .Labels "newpet.media.fixture"}}',pyvol,check=False)==tag:dc('volume','rm',pyvol,check=False)
  if out('network','inspect','-f','{{index .Labels "newpet.media.fixture"}}',net,check=False)==tag:dc('network','rm',net,check=False)
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--deb',required=True);a.add_argument('--db',required=True);a.add_argument('--jar',required=True);a.add_argument('--runtime-lock',required=True);a.add_argument('--check-saves',action='store_true');run(a.parse_args())
