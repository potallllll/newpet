"""03b §7: original order vs true per-pet history. Real two same-name personal pets with a shared order."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m2_2_a import CHECKS
from verify_m3_1_b import Shop,STORE,OWN

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:'); t=Shop(base,sql);now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    first=t.get('listOwnedPets','/customer/pets',actor=t.customer)['items'][0]; dog=first['pet_id']; name=first['pet_name']
    cat=t.write('createOwnedPet','/customer/pets','r34-same-name',{'pet_name':name,'pet_type':'cat','pet_breed':'测试短毛'},actor=t.customer,want=201)['pet_id']
    empty=t.write('createOwnedPet','/customer/pets','r34-empty',{'pet_name':'新芽','pet_type':'cat','pet_breed':'测试长毛'},actor=t.customer,want=201)['pet_id']
    t.write('createAppointment',OWN+'/appointments','r34-real-link',{'appointment_type':'wash','requested_start_at':(now+timedelta(days=3)).replace(hour=11,minute=5).isoformat(),'items':[{'pet_id':p,'service_item_id':i} for p,i in [(dog,'910001'),(cat,'910002')]]},actor=t.customer,want=201)
    # Use independent SQL to verify actual personal ↔ local ID mapping, never a name-based join.
    local=[sql("SELECT CAST(store_pet_id AS CHAR) FROM store_pet WHERE store_id=910001 AND owner_pet_id="+p) for p in [dog,cat]]
    assert all(i.isdigit() for i in local) and local[0]!=local[1] and cat!=dog
    od=t.write('createQuickServiceOrder','/staff/service-orders','r34-two-actual',{'customer_id':STORE,'entry_kind':'member','items':[{'pet_id':p,'service_item_id':i,'item_original_unit_price':price,'pre_service_check_items':CHECKS} for p,i,price in zip(local,['910001','910002'],['80.00','120.00'])]},want=201)
    oid=od['order']['order_id'];ids={t.get('getOwnService',OWN+'/service-records/'+s,actor=t.customer)['pet_id']:s for s in od['service_record_ids']};assert set(ids)=={dog,cat}
    for p,note in [(dog,'犬只已完成基础洗护'),(cat,'猫咪已完成深度洗护')]:
        sid=ids[p];st=t.get('getStaffService','/staff/service-records/'+sid)
        t.write('completeService','/staff/service-records/'+sid+'/complete','r34-finish-'+sid,{'service_record_version':st['service_record_version'],'post_service_has_new_abnormality':False,'service_summary':note})
    bd=t.write('createBoardingOrder','/staff/boarding-orders','r34-cat-stay',{'customer_id':STORE,'items':[{'pet_id':local[1],'item_original_unit_price':'31.50','check_in_at':(now-timedelta(hours=2)).isoformat(),'expected_checkout_at':(now+timedelta(days=1)).isoformat(),'boarding_admission_check_status':'no_obvious_issue','boarding_admission_decision':'accepted'}]},want=201);bid,=bd['boarding_ids']
    sku=t.create_sku('r34-history-stock',quantity=12)['sku_id']
    original_products=[t.product_request('r34-cross-page-'+str(i),sku)['order']['order_id'] for i in range(8)]
    assert len(set(original_products))==8 and sql('SELECT COUNT(*) FROM consumption_order')=='10'
    def flags():
        return [t.get('getOwnService',OWN+'/service-records/'+ids[p],actor=t.customer)['service_result_viewed'] for p in [dog,cat]]
    def joints():
        assert t.get('getOwnBoarding',OWN+'/boardings/'+bid,actor=t.customer)['pet_id']==cat
        assert len(t.customer_order(oid)['items'])==2 and t.customer_order(oid)['order']['paid_amount']=='0.00'
        assert sql('SELECT COUNT(*) FROM service_record')=='2' and sql('SELECT COUNT(*) FROM boarding_stay')=='1' and sql('SELECT COUNT(*) FROM payment_record')=='0'
    def web(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'per-pet-history','UI_APT_PHASE':phase,'UI_PET_DOG_SVC':ids[dog],'UI_PET_CAT_SVC':ids[cat],'UI_PET_SHARED_ORDER':oid},timeout=160,check=True)
    joints();assert flags()==[False,False]
    for mode in ('browse','recover','stale'):
        web(mode);joints();assert flags()==[False,False]
    web('dog');joints();assert flags()==[True,False]
    web('cat');joints();assert flags()==[True,True]
    assert sql('SELECT GROUP_CONCAT(viewed_result_revision ORDER BY service_record_id) FROM service_record')=='1,1'
    print('PASS per-pet saved order and stay scope: two same-named pets on one order, eight newer unrelated product orders, one real boarding, one empty profile. Listing/reading stay did not acknowledge either wash; each explicit chosen result acknowledged only itself; no extra orders, stays or payments.')
if __name__=='__main__':main(scenario,client_probe=None)
