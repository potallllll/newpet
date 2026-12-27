"""Two actual pets, one order, customer-visible care and same-stay snacks without a sale or feeding event."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,order_id,STORE
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);ct=t.customer
 now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
 pets=[t.write('createOwnedPet','/customer/pets','r27-pet-'+str(i),{'pet_name':n,'pet_type':'cat' if i==0 else 'dog','pet_breed':'中华田园'},actor=ct,want=201)['pet_id'] for i,n in enumerate(['芝麻','雪球'])]
 t.write('createAppointment','/customer/stores/910001/appointments','r27-real-link',{'appointment_type':'wash','requested_start_at':(now+timedelta(days=2)).replace(hour=10,minute=0,second=0).isoformat(),'items':[{'pet_id':p,'service_item_id':'910001'} for p in pets]},actor=ct,want=201)
 match=t.get('getLocalCustomer','/staff/customers/910001')['pets'];mirror=[next(p['pet_id'] for p in match if p['pet_name']==n) for n in ['芝麻','雪球']]
 initial=t.write('createBoardingOrder','/staff/boarding-orders','r27-two-stays',{'customer_id':STORE,'items':[{'pet_id':p,'item_original_unit_price':rate,'check_in_at':(now-timedelta(days=1,hours=i+1)).isoformat(),'expected_checkout_at':(now+timedelta(days=i+1)).isoformat(),'boarding_admission_check_status':'no_obvious_issue','boarding_admission_decision':'accepted'} for i,(p,rate) in enumerate(zip(mirror,['40.00','65.50']))]},want=201)
 orig=order_id(initial);m={t.get('getStaffBoarding','/staff/boardings/'+id)['pet_id']:id for id in initial['boarding_ids']};a,b=[m[p] for p in mirror]
 for index,(sid,typ,flag,txt,delta) in enumerate([(a,'other','customer_visible','午后在垫子上休息',20),(a,'feeding','store_internal','仅店内保管交接',10),(b,'walking','customer_visible','散步二十分钟',15)]):
  t.write('recordBoardingCare','/staff/boardings/'+sid+'/care-events','r27-event-'+str(index),{'boarding_event_type':typ,'boarding_event_content':txt,'boarding_event_visibility':flag,'occurred_at':(now-timedelta(minutes=delta)).isoformat()},want=201)
 prod=t.write('createStoreProduct','/staff/products','r27-local-food',{'product_name':'鲜肉小罐','product_category_id':t.category,'sale_price':'15.00','product_enabled':True,'sku_spec_values':{'label':'85g'}},want=201)
 sku=prod['sku_id'];lot=t.write('startStockIntake','/staff/stock-intakes','r27-inbound',{'stock_intake_method':'manual'},want=201)
 t.write('postStockIntake','/staff/stock-intakes/'+lot['stock_intake_id']+'/post','r27-inbound-post',{'stock_intake_row_version':lot['stock_intake_row_version'],'items':[{'sku_id':sku,'stock_intake_quantity':7}]})
 # Isolated pre-existing catalog eligibility fixture, as in M3.2-E2. No feature switch, sale or care row is synthesized.
 sql('UPDATE product_sku SET boarding_feed_enabled=TRUE WHERE sku_id='+sku)
 def dbcounts():return [sql('SELECT COUNT(*) FROM '+x) for x in ('boarding_care_event','payment_record','inventory_movement','inventory_reservation')]
 def web(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],env={**os.environ,'UI_DESIGN_SCENARIO':'customer-stay','UI_APT_PHASE':phase,'UI_STAY_A':a,'UI_STAY_B':b},cwd=ROOT,check=True,timeout=145)
 before=dbcounts();web('active');assert dbcounts()==before
 link=sql('SELECT CONCAT_WS(\'|\',order_id,boarding_id,customer_id) FROM boarding_product_order WHERE store_id=910001');oid,stay,customer=link.split('|');assert stay==a and customer==STORE
 received=t.customer_order(oid);assert received['items'][0]['sku_id']==sku and received['items'][0]['requested_quantity']==2 and received['order']['paid_amount']=='0.00'
 assert sql('SELECT COUNT(*) FROM boarding_product_order')=='1' and sql('SELECT CONCAT_WS(\'|\',on_hand_inventory_qty,reserved_inventory_qty) FROM product_sku WHERE sku_id='+sku)=='7|0'
 row=t.get('getStaffBoarding','/staff/boardings/'+a)
 t.write('confirmBoardingCheckout','/staff/orders/'+orig+'/boarding-checkouts','r27-one-departs',{'order_amount_version':row['order_amount_version'],'items':[{'boarding_id':a,'row_version':row['row_version'],'check_in_at':row['check_in_at'],'actual_checkout_at':now.isoformat()}]},want=201)
 web('split');assert dbcounts()==before
 def own(id):return t.get('getOwnBoarding','/customer/stores/910001/boardings/'+id,actor=ct)
 assert own(a)['boarding_status']=='pending_settlement' and own(b)['boarding_status']=='boarding' and len(own(a)['care_timeline'])==len(own(b)['care_timeline'])==1
 print('PASS customer cold home, exact siblings at ¥40 / ¥65.50 with independently public events only. One 2-unit snack linked only to A; no inventory, reservation, feeding, invoice payment or duplicate. A left without payment, B remains in store and can still request; private care never disclosed.')
if __name__=='__main__':main(scenario,client_probe=None)
