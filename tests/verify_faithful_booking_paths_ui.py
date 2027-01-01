"""Existing reservation recovery and suggestion branches, with independently checked versions, exact pet sets and SQL."""
from datetime import datetime,timedelta,timezone
import os,subprocess
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);staff,_=t.staff()
    now=datetime.now(timezone(timedelta(hours=8)));slot=(now+timedelta(days=5)).replace(hour=10,minute=20,second=0,microsecond=0);end=slot+timedelta(days=2,hours=2)
    pet=t.write('createOwnedPet','/customer/pets','r47-other',{'pet_name':'果冻','pet_type':'cat','pet_breed':'短毛'},actor=t.customer,want=201)['pet_id']
    def web(phase,id='',**extra):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=165,env={**os.environ,'UI_DESIGN_SCENARIO':'booking-paths','UI_APT_PHASE':phase,'UI_APT_ID':id,'UI_EXTRA_PET':pet,'UI_BOOK_DAY':slot.date().isoformat(),'UI_END_DAY':end.date().isoformat(),'UI_NEW_DAY':(slot+timedelta(days=2)).date().isoformat(),'UI_NEW_END':(end+timedelta(days=2)).date().isoformat(),**extra})
    web('create');oid=sql('SELECT appointment_id FROM appointment');assert oid.isdigit()
    cpath=OWN+'/appointments/'+oid;spath='/staff/appointments/'+oid
    def pair(status,by=None):
        cu=t.get('getOwnAppointment',cpath,actor=t.customer);em=t.get('getStaffAppointment',spath,actor=staff)
        assert cu['appointment_status']==em['appointment_status']==status and cu['appointment_version']==em['appointment_version']
        assert {i['pet_id'] for i in cu['items']}=={STORE,pet} and {i['pet_name'] for i in em['items']}=={'K1 豆豆','果冻'}
        assert datetime.fromisoformat(cu['requested_start_at'])==slot and datetime.fromisoformat(cu['boarding_checkout_at'])==end
        assert sql('SELECT appointment_status FROM appointment WHERE appointment_id='+oid)==('confirmed' if by else status)
        assert sql("SELECT COUNT(*) FROM appointment_revision WHERE appointment_id="+oid+" AND revision_kind='change' AND revision_status='pending'")==('1' if by else '0')
        if by:
            a,b=cu['active_proposal'],em['active_proposal'];assert a['reschedule_proposed_by_actor_type']==b['reschedule_proposed_by_actor_type']==by and a['reschedule_proposal_id']==b['reschedule_proposal_id']
            assert datetime.fromisoformat(a['requested_start_at'])==slot+timedelta(days=2) and datetime.fromisoformat(a['boarding_checkout_at'])==end+timedelta(days=2)
            if by=='customer':assert {i['pet_id'] for i in a['items']}=={pet}
        else:assert not cu.get('active_proposal') and not em.get('active_proposal')
        assert sql('SELECT COUNT(*) FROM boarding_stay')=='0' and sql('SELECT COUNT(*) FROM consumption_order')=='0';return cu
    initial=pair('pending');t.write('confirmAppointment',spath+'/confirm','r47-start',{'appointment_version':initial['appointment_version']},actor=staff);pair('confirmed')
    for side,decision,status in [('customer','customer-withdraw','awaiting_store'),('customer','staff-decline','awaiting_store'),('staff','staff-withdraw','awaiting_customer'),('staff','customer-decline','awaiting_customer')]:
        web(side+'-propose',oid,UI_EVIDENCE_CASE=decision);r=pair(status,side);rev=r['active_proposal']['reschedule_proposal_id']
        web(decision,oid);pair('confirmed');state=sql('SELECT revision_status FROM appointment_revision WHERE appointment_revision_id='+rev)
        assert state==('withdrawn' if decision.endswith('withdraw') else 'rejected'),(decision,state)
    second=t.write('createAppointment',OWN+'/appointments','r47-separate-reject',{'appointment_type':'boarding','requested_start_at':(slot+timedelta(days=1)).isoformat(),'boarding_checkout_at':(end+timedelta(days=1)).isoformat(),'items':[{'pet_id':pet}]},actor=t.customer,want=201)
    web('staff-reject',second['appointment_id']);r=t.get('getOwnAppointment',OWN+'/appointments/'+second['appointment_id'],actor=t.customer);assert r['appointment_status']=='rejected' and r['store_response_reason']=='本次门店无法接待，已核实'
    for i in range(20):
        t.write('createAppointment',OWN+'/appointments','r47-pagination-'+str(i),{'appointment_type':'wash','requested_start_at':(slot+timedelta(days=i+1)).isoformat(),'items':[{'pet_id':STORE,'service_item_id':STORE}]},actor=t.customer,want=201)
    web('list',oid);pair('confirmed')
    assert sql('SELECT COUNT(*) FROM appointment')=='22' and sql('SELECT COUNT(*) FROM payment_record')=='0'
    print('PASS original boarding appointment lost real creation and original-detail receipts then recovered exactly one two-pet booking; four independently re-read customer/staff proposals withdrawn or declined, dates and original pets unchanged; separate explicit rejection retained reason, 22 own list rows, no stay/order/payment.')
if __name__=='__main__':main(scenario,client_probe=None)
