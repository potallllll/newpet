"""Combined acceptance only: every bound media id comes from actual upload and clamd verification."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,struct,zlib
def picture(n):
 def chunk(tag,b):return struct.pack('!I',len(b))+tag+b+struct.pack('!I',zlib.crc32(tag+b)&0xffffffff)
 raw=(b'\0'+bytes([n,13,91,255])*4)*4
 return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',4,4,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
def exercise(c,api,sql,staff,customer,other,sp,sid,start,first,data):
 endpoint='/api/v1'+sp+'/photos';firstphoto={'comparison_group':'skin','media_stage':'before','media_asset_ref':first}
 def save(ver,p,key,who=staff,want=200):return c.request('PUT',endpoint,who=who,key=key,b={'service_record_version':ver,'media':p},want=want)
 def get():return api('getStaffService','GET',sp,**staff)
 def own():return api('getOwnService','GET','/customer/stores/910001/service-records/'+sid,**customer)
 def money():return sql('SELECT CONCAT((SELECT COUNT(*) FROM payment_record),":",(SELECT COUNT(*) FROM wallet_ledger),":",(SELECT SUM(order_amount_version) FROM consumption_order),":",(SELECT COUNT(*) FROM outbox_event))')
 def asset(k,n):
  b=picture(n);a=c.create(staff,b,'combo-intent-'+k);c.put(staff,a,b);mid=a['media_id'];c.complete(staff,mid,'combo-complete-'+k)
  assert sql("SELECT CONCAT(media_state,'|',LOWER(HEX(verified_sha256))) FROM private_media WHERE private_media_id="+mid)=='verified|'+hashlib.sha256(b).hexdigest()
  return mid,b
 def read(who,md):u=c.download(who,md)['download_url'];return c.bytes(u,'GET',c.proof(who,u,'GET')['proof'])
 initial=start['service_record_version'];before=money()
 # Model backup/retention mismatch in this uniquely labeled synthetic DB. The asset itself was
 # really uploaded and scanned; remove only its synthetic successful metadata receipt. Never invent verified rows.
 legacy,_=asset('historic-missing-receipt',72)
 assert sql("SELECT COUNT(*) FROM idempotency_record WHERE action_key='media.complete."+legacy+"' AND result_object_type='audit_log'")=='1'
 sql("DELETE FROM idempotency_record WHERE action_key='media.complete."+legacy+"' AND result_object_type='audit_log'")
 save(initial,[dict(firstphoto,media_asset_ref=legacy)],'combo-untrusted-new-binding',want=404)
 assert get()['media']==[] and sql("SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id="+legacy)=='0'
 print('PASS verified-looking original without its trusted completion receipt cannot be newly attached',flush=True)
 saved=save(initial,[firstphoto],'combo-first-save')
 assert saved==save(initial,[firstphoto],'combo-first-save') and int(saved['service_record_version'])==int(initial)+1
 assert saved['media']==[firstphoto] and get()['media']==saved['media'] and own()['media']==saved['media'] and money()==before
 assert read(staff,first)==data and read(customer,first)==data
 save(saved['service_record_version'],[firstphoto],'combo-customer-save-denied',customer,403)
 if other:save(saved['service_record_version'],[firstphoto],'combo-other-store-denied',other,404)
 second=asset('left',48);third=asset('right',94)
 def spec(md):return {'comparison_group':'ears','media_stage':'after','media_asset_ref':md}
 def race(x):
  try:
   row=save(saved['service_record_version'],[spec(x[0])],'combo-race-'+x[0]);return x,row
  except AssertionError as err:
   assert err.args[0][2:4]==(409,'VERSION_CONFLICT'),err
   return None
 with ThreadPoolExecutor(2) as pool:out=list(pool.map(race,(second,third)))
 ok=[w for w in out if w];assert len(ok)==1;win,receipt=ok[0];assert int(receipt['service_record_version'])==int(saved['service_record_version'])+1
 assert spec(win[0]) in get()['media'] and read(staff,win[0])==win[1]
 loser=third if win==second else second;c.download(staff,loser[0],404)
 fresh=asset('replace',146);new=save(receipt['service_record_version'],[spec(fresh[0])],'combo-replace')
 c.download(staff,win[0],404);assert read(staff,fresh[0])==fresh[1]
 assert get()['media']==new['media'] and own()['media']==new['media'] and money()==before
 assert sql("SELECT CONCAT(SUM(detached_at IS NULL),'|',SUM(detached_at IS NOT NULL)) FROM private_media_attachment WHERE resource_id="+sid+" AND resource_kind='service_record'")=='2|1'
 end={'service_record_version':new['service_record_version'],'post_service_has_new_abnormality':False,'media':new['media']}
 row=api('completeService','POST',sp+'/complete',**staff,key='combo-finish',body=end);again=api('completeService','POST',sp+'/complete',**staff,key='combo-finish',body=end)
 assert row==again and row['media']==get()['media']==own()['media'] and row['service_internal_status']=='completed'
 assert sql("SELECT COUNT(*) FROM private_media_attachment WHERE resource_id="+sid+" AND resource_kind='service_record' AND detached_at IS NULL")=='2'
 assert read(customer,fresh[0])==fresh[1] and read(customer,first)==data
 print('PASS COMBINED: each input scanned; partial save & reopen; repeated receipt; customer cannot write; two competing versions 1 success/1 conflict; replaced old ref denied, exactly two active bindings; final save replay no duplicate; financial state untouched by photo saves',flush=True)
