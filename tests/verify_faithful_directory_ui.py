"""Local store customers and pets, same-name disambiguation, positive wallet and independently verified unbound records."""
from datetime import datetime,timezone
import os,subprocess
from verify_k2 import main,ROOT
from verify_m3_1_b import Shop
def scenario(base,sql,start):
 assert base.startswith('http://127.0.0.1:');start(overrides={'NEWPET_WALLET_LOCAL_RECHARGE_ENABLED':'true'});t=Shop(base,sql);staff,sid=t.staff('join');_,outside=t.other()
 ids=[]
 for i,(name,mob,breed) in enumerate([('南窗顾客','13700001871','中华田园'),('北窗顾客','13700001872','金毛')]):
  row=t.write('createLocalCustomer','/staff/customers','r29-c-'+str(i),{'customer_name':name,'customer_contact_mobile':mob},actor=staff,want=201)
  cid=row['customer_id'];ids.append(cid);t.write('createLocalPet','/staff/customers/'+cid+'/pets','r29-p-'+str(i),{'pet_name':'团团','pet_type':'dog','pet_breed':breed},actor=staff,want=201)
 def wallet(cid):return t.get('getStaffWallet','/staff/customers/'+cid+'/wallet',actor=staff)
 t.write('recordRecharge','/staff/customers/'+ids[0]+'/recharges','r29-real-wallet',{'row_version':wallet(ids[0])['row_version'],'recharge_paid_amount':'50.00','recharge_bonus_amount':'8.00','recharge_bonus_coupon_items':[],'wallet_note':'隔离夹具中的线下到账与赠额','payment_method':'cash','occurred_at':datetime.now(timezone.utc).replace(microsecond=0).isoformat()},actor=staff,want=201)
 assert wallet(ids[0])['available_balance']=='58.00'
 start(overrides={'NEWPET_WALLET_LOCAL_RECHARGE_ENABLED':'false'}) # Actual directory browsing must not reopen recharge writes.
 t.get('getLocalCustomer','/staff/customers/'+ids[0],actor=outside,failure=(401,'SESSION_REVOKED'))
 outside=t.login('staff','founder');staff=t.login('staff','join');t.owner=t.login('staff','owner');t.customer=t.login('customer','customer')
 t.get('getLocalCustomer','/staff/customers/'+ids[0],actor=outside,failure=(404,'NOT_FOUND'))
 t.get('getLocalCustomer','/staff/customers/'+ids[0],actor=t.customer,failure=(403,'APP_AUDIENCE_MISMATCH'))
 def counts():return [sql('SELECT COUNT(*) FROM '+x) for x in ('platform_user','owner_pet','consumption_order','wallet_recharge','payment_record')]
 initial=counts();local=t.sql('SELECT COUNT(*) FROM store_customer WHERE store_id=910001');pets=t.sql('SELECT COUNT(*) FROM store_pet WHERE store_id=910001')
 def web(phase,**other):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],env={**os.environ,'UI_DESIGN_SCENARIO':'directory-real','UI_APT_PHASE':phase,**other},cwd=ROOT,check=True,timeout=140)
 web('find');assert initial==counts();web('create')
 cid=sql("SELECT customer_id FROM store_customer WHERE store_id=910001 AND customer_name='窗边小店新客'");assert cid.isdigit() and cid not in ids
 row=t.get('getLocalCustomer','/staff/customers/'+cid,actor=staff);assert row['customer_binding_status']=='unbound' and row['customer_contact_mobile'] is None and row['customer_contact_wechat']=='qa_store_verified_contact'
 assert {p['pet_name']:p['pet_breed'] for p in row['pets']}=={'团团':'中华田园','白雪':'金毛'} and len(row['pets'])==2
 assert sql('SELECT COUNT(*) FROM store_pet WHERE store_id=910001 AND customer_id='+cid+' AND owner_pet_id IS NULL')=='2' and sql('SELECT platform_user_id IS NULL FROM store_customer WHERE customer_id='+cid)=='1'
 assert int(sql('SELECT COUNT(*) FROM store_customer WHERE store_id=910001'))==int(local)+1 and int(sql('SELECT COUNT(*) FROM store_pet WHERE store_id=910001'))==int(pets)+2
 assert [t.get('getLocalCustomer','/staff/customers/'+q,actor=staff)['pets'][0]['pet_breed'] for q in ids]==['中华田园','金毛']
 web('cold',UI_DIR_ID=cid)
 assert counts()==initial and wallet(ids[0])['available_balance']=='58.00' and wallet(cid)['available_balance']=='0.00'
 print('PASS real staff/customer directory: same-name pets traced to separate originals; correct member-order prefill without creating any order; one unbound local customer and two local-only pets, cancelled duplicate saves nothing. No platform user, personal pet, payment or extra recharge; changed search cannot render previous contact.')
if __name__=='__main__':main(scenario,client_probe=None,server_control=True)
