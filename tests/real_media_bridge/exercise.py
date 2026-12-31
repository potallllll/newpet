"""Disposable, loopback-only real Spring/MySQL8/Redis/physical bytes acceptance. No production data or servers."""
import argparse, base64, importlib.util, time, socket, contextlib, hashlib, http.client, http.server, json, os, re, secrets, ssl, struct, subprocess, sys, tempfile, threading, zlib
from pathlib import Path
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import verify_k2 as k
from unified_login import identity
def png():
 def chunk(tag,b):return struct.pack('!I',len(b))+tag+b+struct.pack('!I',zlib.crc32(tag+b)&0xffffffff)
 return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',4,4,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(bytes(4*(1+4*4))))+chunk(b'IEND',b'')
class Proxy(http.server.BaseHTTPRequestHandler):
 # Test-only TLS termination. Bound the declared in-flight bytes and body workers;
 # never collect a full upload before forwarding it to the actual servlet receiver.
 lock=threading.Lock(); held=0; active=0
 def log_message(self,*a):pass
 def relay(self):
  port=self.server.upstream
  if not port or self.headers.get('Transfer-Encoding'): self.send_error(400);return
  n=int(self.headers.get('Content-Length',0))
  if n<0 or n>10*1024*1024: self.send_error(413);return
  with Proxy.lock:
   if Proxy.active>=16 or n>32*1024*1024-Proxy.held:self.send_error(503);return
   Proxy.held+=n;Proxy.active+=1
  c=http.client.HTTPConnection('127.0.0.1',port,timeout=15)
  try:
   due=time.monotonic()+15
   c.putrequest(self.command,self.path,skip_accept_encoding=True)
   for key,val in self.headers.items():
    if key.lower() not in ('connection','host'):c.putheader(key,val)
   c.endheaders()
   left=n
   while left:
    remaining=due-time.monotonic()
    if remaining<=0:raise TimeoutError('fixture upload expired')
    self.connection.settimeout(remaining);c.sock.settimeout(remaining)
    chunk=self.rfile.read1(min(left,8192))
    if not chunk:raise ConnectionError('fixture upload short')
    c.send(chunk);left-=len(chunk)
   self.connection.settimeout(25);c.sock.settimeout(25)
   r=c.getresponse();b=r.read();self.send_response(r.status)
   for k,v in r.getheaders():
    if k.lower() not in ('connection','date','server','keep-alive','transfer-encoding','content-length'):self.send_header(k,v)
   self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
  finally:
   c.close()
   with Proxy.lock:
    Proxy.held-=n;Proxy.active-=1
 do_GET=do_POST=do_PUT=relay
class Client:
 def __init__(self,port,ca):self.origin=f'https://127.0.0.1:{port}';self.port=port;self.ca=ca
 def request(self,method,path,*,who=None,b=None,key=None,headers=None,want=200,binary=False):
  c=http.client.HTTPSConnection('127.0.0.1',self.port,context=self.ca,timeout=25)
  h=dict(headers or {})
  if who:h.update({'X-Miniapp-Client':who['audience'],'Authorization':'Bearer '+who['token']})
  if key:h['Idempotency-Key']=key
  if isinstance(b,dict):b=json.dumps(b).encode();h['Content-Type']='application/json'
  try:
   c.request(method,path,b,h);r=c.getresponse();raw=r.read()
   if r.status!=want:
    try:err=json.loads(raw).get('code')
    except Exception:err='non-json'
    raise AssertionError((method,re.sub(r'/bytes/.*','/bytes/[redacted]',path),r.status,err,'expected',want))
   assert r.headers.get('X-Request-ID') and 'no-store' in r.headers.get('Cache-Control',''),(r.status,tuple(r.headers.keys()))
   if binary or not raw:return raw
   packet=json.loads(raw)
   return packet.get('data',packet)
  finally:c.close()
 def create(self,who,data,key,purpose='service_photo',registration=False,want=201):
  return self.request('POST','/api/v1/'+('isolated-media/registration/' if registration else 'media/')+'upload-intents',who=who,b={'media_purpose':purpose,'mime_type':'image/png','size_bytes':len(data)},key=key,want=want)
 def path(self,url):
  assert url.startswith(self.origin+'/api/v1/isolated-media/bytes/') and re.fullmatch('/api/v1/isolated-media/bytes/[A-Za-z0-9_-]{43}',urlsplit(url).path)
  return urlsplit(url).path
 def proof(self,who,link,m,want=200):
  return self.request('POST','/api/v1/isolated-media/proof',who=who,b={'ticket':self.path(link).rsplit('/',1)[1],'method':m},want=want)
 def bytes(self,link,m,proof,b=None,want=200):
  return self.request(m,self.path(link),headers={'X-NewPet-Media-Proof':proof,**({'Content-Type':'image/png'} if m=='PUT' else {})},b=b,want=want,binary=True)
 def put(self,who,asset,data):
  u=asset['upload_url'];p=self.proof(who,u,'PUT');self.bytes(u,'PUT',p['proof'],data,204);return p['proof']
 def complete(self,who,md,key,reg=False,want=200):
  return self.request('POST','/api/v1/'+('isolated-media/registration/' if reg else 'media/')+str(md)+'/complete',who=who,key=key,want=want)
 def download(self,who,md,want=200):return self.request('GET',f'/api/v1/media/{md}/download',who=who,want=want)
def fixture(fn):
 with tempfile.TemporaryDirectory(prefix='sql-media-bridge-',dir=os.environ.get('MEDIA_PILOT_TMPDIR')) as t:
  d=Path(t);root=d/'files';root.mkdir(mode=0o700);scanner_scratch=d/'scanner';scanner_scratch.mkdir(mode=0o700);cert=d/'fixture.crt';key=d/'fixture.key'
  subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  p=http.server.ThreadingHTTPServer(('127.0.0.1',0),Proxy);p.upstream=None
  ss=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ss.load_cert_chain(cert,key);p.socket=ss.wrap_socket(p.socket,server_side=True)
  th=threading.Thread(target=p.serve_forever,daemon=True);th.start()
  port=p.server_address[1];client=Client(port,ssl.create_default_context(cafile=str(cert)));client.cert=cert;k.ROOT=Path(os.environ['OUT'])/'testroot'
  # Signed/loopback addresses and application ID must be deterministic from trusted configuration.
  env={'JAVA_TOOL_OPTIONS':'-Xms48m -Xmx256m -XX:ActiveProcessorCount=2 -XX:+UseSerialGC','NEWPET_ISOLATEDMEDIA_ENABLED':'true','MEDIA_PILOT_ORIGIN':client.origin,'MEDIA_PILOT_ROOT':str(root),
       'MEDIA_SCAN_MODE':'synthetic-exact-sha','MEDIA_FIXTURE_ACCEPT_SHA':hashlib.sha256(png()).hexdigest(),
       'MEDIA_PILOT_SCAN_SCRATCH':str(scanner_scratch),'NEWPET_SESSION_EPOCH':base64.b64encode(secrets.token_bytes(16)).decode(),'NEWPET_AUTH_KEY':base64.b64encode(secrets.token_bytes(32)).decode()}
  env.update({x:os.environ[x] for x in ('MEDIA_SCAN_MODE','MEDIA_PILOT_SCAN_EXEC','MEDIA_PILOT_SCAN_DB','MEDIA_PILOT_SCAN_LIBS') if x in os.environ})
  def run(base,sql,restart):
   p.upstream=urlsplit(base).port
   assert urlsplit(base).hostname=='127.0.0.1';fn(base,sql,restart,client,root)
  try:k.main(run,client_probe=None,server_control=True,server_env=env,readiness_attempts=300)
  finally:p.shutdown();p.server_close();th.join(2)
def create_service(api,auth,cust,suffix="1"):
 at=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=11,minute=0 if suffix=='1' else 30,second=0,microsecond=0)
 ap=api('createAppointment','POST','/customer/stores/910001/appointments',**cust,key='bridge-booking-'+suffix,body={'appointment_type':'wash','requested_start_at':at.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
 pa='/staff/appointments/'+ap['appointment_id'];cf=api('confirmAppointment','POST',pa+'/confirm',**auth,key='bridge-confirm-'+suffix,body={'appointment_version':ap['appointment_version']})
 od=api('convertAppointment','POST',pa+'/convert',**auth,key='bridge-arrive-'+suffix,body={'appointment_version':cf['appointment_version']},want=201)
 sid=od['service_record_ids'][0];sp='/staff/service-records/'+sid
 row=api('getStaffService','GET',sp,**auth);d=api('getStaffAppointment','GET',pa,**auth)
 start=api('startService','POST',sp+'/start',**auth,key='bridge-start-'+suffix,body={'service_record_version':row['service_record_version'],'appointment_version':d['appointment_version'],'pre_service_check_items':{'check_kind':'wash_groom',**{part:{'result':'no_obvious_issue'} for part in ('skin','ears','eyes','mouth','nails','coat')}}})
 return sid,sp,start,od
def await_scanner(c):
 deadline=time.monotonic()+135
 while time.monotonic()<deadline:
  st=c.request('GET','/api/v1/isolated-media/scanner-health')['state']
  if st=='READY': return
  assert st=='WARMING',('AV failed closed',st)
  time.sleep(.5)
 raise AssertionError('AV readiness deadline')
def scenario(base,sql,restart,c,root):
 api=k.http_client(base,set());staff=identity(api,'owner','staff');user=identity(api,'customer','customer');third=identity(api,'new','customer','new')
 data=png();sid,sp,start,od=create_service(api,staff,user)
 # No participant can register credentials via ordinary customer/staff endpoints.
 c.create(user,data,'bridge-customer-forbidden',want=403)
 r=c.create(staff,data,'bridge-intent-key');md=r['media_id'];r2=c.create(staff,data,'bridge-intent-key')
 assert r2['media_id']==md and r2['expires_at']==r['expires_at'] and r2['upload_url']!=r['upload_url']
 c.create(staff,data+b'x','bridge-intent-key',want=409)
 assert sql(f"SELECT CONCAT(media_state,'|',TIMESTAMPDIFF(SECOND,issued_at,upload_expires_at)) FROM private_media WHERE private_media_id={md}")=='pending|600'
 c.proof(user,r['upload_url'],'PUT',404);c.proof(staff,r['upload_url'],'GET',404)
 oldp=c.put(staff,r,data);c.bytes(r['upload_url'],'PUT',oldp,data,404);c.download(staff,md,404)
 # Independently switch scanner OFF and verify SQL remains pending; old sessions preserved by test epoch.
 restart(overrides={'MEDIA_SCAN_MODE':'unavailable'})
 c.complete(staff,md,'bridge-complete-key',want=503)
 assert sql(f"SELECT COUNT(*) FROM private_media WHERE private_media_id={md} AND media_state='pending' AND verified_at IS NULL")=='1'
 assert sql("SELECT COUNT(*) FROM private_media_attachment")=='0'
 api('getStaffService','GET',sp,**staff)
 restart()
 if os.environ.get('MEDIA_SCAN_MODE')=='real-isolated':await_scanner(c)
 # Fail SQL update after physical scan/seal. Only this disposable database owns this trigger.
 sql("CREATE TRIGGER isolate_media_commit BEFORE UPDATE ON private_media FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='synthetic transaction stop'",admin=True)
 try:c.complete(staff,md,'bridge-complete-key',want=500)
 finally:sql('DROP TRIGGER isolate_media_commit',admin=True)
 assert sql(f"SELECT CONCAT(media_state,'|',object_version IS NULL) FROM private_media WHERE private_media_id={md}")=='pending|1'
 assert sql("SELECT COUNT(*) FROM idempotency_record WHERE idempotency_key='bridge-complete-key'")=='0'
 assert len(list((root/'sealed').iterdir()))==1
 c.download(staff,md,404)
 assert c.complete(staff,md,'bridge-complete-key')['acknowledged'];assert c.complete(staff,md,'bridge-complete-key')['acknowledged']
 assert sql(f"SELECT CONCAT(media_state,'|',LOWER(HEX(verified_sha256))) FROM private_media WHERE private_media_id={md}")=='verified|'+hashlib.sha256(data).hexdigest()
 assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='media.complete'")=='1'
 c.download(staff,md,404)
 photo={'comparison_group':'full_body','media_stage':'after','media_asset_ref':md}
 end={'service_record_version':start['service_record_version'],'post_service_has_new_abnormality':False,'media':[photo]}
 done=api('completeService','POST',sp+'/complete',**staff,key='bridge-service-complete',body=end)
 assert done==api('completeService','POST',sp+'/complete',**staff,key='bridge-service-complete',body=end)
 assert api('getStaffService','GET',sp,**staff)['media']==[photo]
 assert api('getOwnService','GET','/customer/stores/910001/service-records/'+sid,**user)['media']==[photo]
 assert sql(f"SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id={md} AND detached_at IS NULL")=='1'
 c.download(third,md,404)
 for who in (staff,user):
  u=c.download(who,md)['download_url'];proof=c.proof(who,u,'GET')['proof']
  assert c.bytes(u,'GET',proof)==data
  c.bytes(u,'GET',proof,want=404)
 old=c.download(staff,md)['download_url'];oldproof=c.proof(staff,old,'GET')['proof']
 restart()
 c.bytes(old,'GET',oldproof,want=404)
 if os.environ.get('MEDIA_SCAN_MODE')=='real-isolated':await_scanner(c)
 u=c.download(user,md)['download_url'];p=c.proof(user,u,'GET')['proof']
 assert c.bytes(u,'GET',p)==data
 u=c.download(user,md)['download_url'];p=c.proof(user,u,'GET')['proof']
 if os.environ.get('MEDIA_CROSS_CLIENT'):
  sid2,_,_,_=create_service(api,staff,user,'2')
  path=root.parent/'protected-miniapp-input.json';path.touch(mode=0o600,exist_ok=False)
  try:
   path.write_text(json.dumps({'disposable_synthetic_fixture':True,'base':c.origin+'/api/v1','ca_cert_path':str(c.cert),'staff_token':staff['token'],'service_record_id':sid2,'app_id':'wx0000000000000003'}))
   script=Path(os.environ['MEDIA_CROSS_CLIENT']).resolve(strict=True)
   out=subprocess.run(['node',str(script),'--existing',str(path)],cwd=script.parent.parent,capture_output=True,text=True,timeout=120)
   if out.returncode:raise AssertionError('miniapp integration failed: '+out.stderr[-350:])
   assert 'external disposable backend' in out.stdout
   print(out.stdout.strip(),flush=True)
  finally:path.unlink(missing_ok=True)
  assert sql(f"SELECT COUNT(*) FROM private_media_attachment WHERE resource_kind='service_record' AND resource_id={sid2} AND detached_at IS NULL")=='1'
 api('logoutSession','DELETE','/auth/session',**user,want=204)
 c.bytes(u,'GET',p,want=404)
 assert sql('SELECT COUNT(*) FROM payment_record')=='0'
 if os.environ.get('MEDIA_SCAN_MODE')=='real-isolated':
  assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='media.complete' AND new_state->>'$.scanner_policy'='clamav:1.4.6/main63-daily28226-bytecode339/official-cvd-v1'")==('2' if os.environ.get('MEDIA_CROSS_CLIENT') else '1')
  print('PASS real warm official ClamAV clean scan attestation in verified transaction; byte-level readback under that same scanner policy',flush=True)
 if os.environ.get('MEDIA_RECOVERY_CALLBACK'):
  restart.stop_owned()
  # One exclusively owned local scheduler/API JVM; no separate Worker in this fixture.
  assert sql.native and sql.native.verified
  with socket.socket() as stopped:
   stopped.settimeout(1);assert stopped.connect_ex(('127.0.0.1',urlsplit(base).port))!=0
  restart.newpet_writers_quiesced=True
  f=Path(os.environ['MEDIA_RECOVERY_CALLBACK']).resolve(strict=True)
  spec=importlib.util.spec_from_file_location('isolated_matched_recovery',f);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
  mod.hook(base,sql,restart,c,root)

 print('PASS TLS / real SQL session/intent/bytes proof; duplicate intent/complete; failed scanner remains pending; seal then SQL rollback and same-key repair; real service/order/customer slot, customer/staff bytes; no download before attach, outsider denied, proof one-use, expiry on restart and revoked session; no payment')
if __name__=='__main__':fixture(scenario)
