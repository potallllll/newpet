"""Re-open original member records after lost replies; real local recording gate only (03c §4.1/4.2)."""
from datetime import datetime, timezone, timedelta
import os, subprocess
from verify_k2 import main,ROOT
from verify_m3_1_b import Shop,STORE,OWN

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:'); t=Shop(base,sql); staff,_=t.staff('join')
    who=t.get('getLocalCustomer','/staff/customers/'+STORE,actor=staff)['customer_name']
    now=datetime.now(timezone(timedelta(hours=8))); yesterday=(now-timedelta(days=1)).replace(hour=10,minute=30,second=0,microsecond=0)
    wallet='/staff/customers/'+STORE+'/wallet'; recharge='/staff/customers/'+STORE+'/recharges'; vouchers='/staff/customers/'+STORE+'/coupons'
    def snapshot():return t.get('getStaffWallet',wallet,actor=staff)
    def call(phase,**kw):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'asset-history','UI_APT_PHASE':phase,'UI_CUSTOMER_NAME':who,'UI_CASH_DAY':yesterday.date().isoformat(),'UI_RECORD_DAY':now.date().isoformat(),**kw},check=True,timeout=220)
    first=None
    for i in range(20):
        r=t.write('recordRecharge',recharge,'asset-history-base-'+str(i),{'row_version':snapshot()['row_version'],'recharge_paid_amount':'1.00','payment_method':'cash','occurred_at':yesterday.isoformat()},want=201,actor=staff)
        if first is None:first=r['recharge_id']
    template=[]
    for i in range(21):
        r=t.write('createCouponTemplate','/owner/coupon-templates','asset-history-ordinary-'+str(i),{'coupon_name':'本店核对券'+str(i+1),'terms':{'coupon_type':'direct_discount','discount_amount':'2.50','validity_days':30,'applicable_scope':{'business_types':['other']}}},want=201)
        template.append(r['coupon_template_id'])
    held=t.write('grantCustomerCoupons',vouchers+'/grants','asset-history-base-grant',{'items':[{'coupon_template_id':template[0],'coupon_grant_quantity':21}],'audit_reason':None},want=201,actor=staff)['coupon_instance_ids']
    assert len(set(held))==21 and snapshot()['available_balance']=='20.00'
    def counts():return [int(sql('SELECT COUNT(*) FROM '+table)) for table in ('wallet_recharge','wallet_ledger','coupon_instance','payment_record','consumption_order')]
    original=counts()
    call('recharge')
    assert counts()==[original[0]+1,original[1]+1,*original[2:]]
    newest=sql('SELECT MAX(recharge_id) FROM wallet_recharge')
    assert sql("SELECT CONCAT_WS('|',recharge_paid_amount,recharge_bonus_amount,DATE_FORMAT(DATE_ADD(occurred_at,INTERVAL 8 HOUR),'%Y-%m-%d %H:%i'),gift_note) FROM wallet_recharge WHERE recharge_id="+newest)=="3.00|0.60|"+yesterday.date().isoformat()+" 10:30|离线登记回执核实"
    after=counts();call('query',UI_OLDEST=first,UI_RECHARGE=newest);assert counts()==after
    call('coupons',UI_FIRST_TEMPLATE=template[0],UI_NEW_TEMPLATE=template[-1],UI_REMOVE=min(held,key=int))
    assert counts()==[after[0],after[1],after[2]+2,after[3],after[4]]
    for op,path,actor in [('getStaffWallet',wallet,staff),('getOwnWallet',OWN+'/wallet',t.customer)]:
        w=t.get(op,path,actor=actor);assert w['available_balance']=='23.60' and w['principal_balance']=='23.00' and w['bonus_balance']=='0.60' and w['available_coupon_count']==22,w
    assert sql("SELECT CONCAT_WS('|',COUNT(*),SUM(removed_at IS NOT NULL)) FROM coupon_instance WHERE customer_id=910001 AND store_id=910001")=='23|1'
    before=counts();call('own');assert counts()==before
    print('PASS real member asset histories: 21 genuine recharges recorded today include actual prior-day receipts, exact original + date/phone/cursor filters; lost successful 201 and replay produce one new original and ledger, 23.60 total. Existing active templates and 21 customer grants paginate; lost grant receipt gives exactly 2 new instances; one of original 21 becomes removed, never deleted. Customer ledger paged independently. No order, payment, or stock operation.')

if __name__=='__main__':main(scenario,client_probe=None,server_env={'NEWPET_WALLET_LOCAL_RECHARGE_ENABLED':'true'})
