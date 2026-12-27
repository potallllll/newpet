"""Exact existing owner coupon terms, read-only staff/store performance filters; all data synthetic."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import os,subprocess,json
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,order_id
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql)
    staff,sid=t.staff('join');other,tid=t.staff('join-2')
    p=t.create_sku('trial',50);sku=p['sku_id'];template_path='/owner/coupon-templates'
    for i in range(21):
        t.write('createCouponTemplate',template_path,'r46-prefill-'+str(i),{'coupon_name':'隔离测试护理券 '+str(i),'terms':{'coupon_type':'direct_discount','discount_amount':'1.00','validity_days':14,'applicable_scope':{'business_types':['wash']}}},want=201)
    bill=t.confirm(t.product_request('r46-linked',sku), 'r46-linked-confirm',1,staff=sid,actor=staff)
    t.payment(bill,'r46-paid')
    receiver=t.counter('r46-other',sku,amount='13.20',actor=other);t.payment(receiver,'r46-other-paid')
    for i in range(20): t.counter('r46-list-'+str(i),sku,actor=staff)
    phone=t.get('getLocalCustomer','/staff/customers/'+STORE,actor=staff)['customer_contact_mobile'];today=datetime.now(timezone(timedelta(hours=8))).date()
    def run(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=185,env={**os.environ,'UI_DESIGN_SCENARIO':'owner-filters','UI_APT_PHASE':phase,'UI_STOCK_SKU':sku,'UI_TARGET_STAFF':tid,'UI_PRODUCT_ORDER':order_id(bill),'UI_TEST_CUSTOMER_PHONE':phone,'UI_TODAY':str(today),'UI_YESTERDAY':str(today-timedelta(days=1))})
    def economic():return (sql('SELECT COUNT(*) FROM consumption_order'),sql('SELECT CONCAT_WS(\'|\',COUNT(*),SUM(total_payment_amount)) FROM payment_record'),t.stock(sku),sql('SELECT COUNT(*) FROM wallet_ledger'),sql('SELECT COUNT(*) FROM coupon_instance'))
    before=economic();assert before[0]=='22' and before[1]=='2|23.20' and before[2]==(48,20,28)
    run('template')
    t.get('listGrantableTemplates','/staff/coupon-templates?template_state=all&limit=50',actor=staff,failure=(403,'ACTION_FORBIDDEN'))
    rows=t.get('listGrantableTemplates','/staff/coupon-templates?template_state=active&limit=50',actor=staff)['items']
    assert len(t.get('listGrantableTemplates','/staff/coupon-templates?template_state=all&limit=50')['items'])==22
    a=[v for v in rows if v['coupon_name']=='原店八七五折'];assert len(a)==1 and len(rows)==22;term=a[0]['terms'];assert a[0]['row_version']=='1' and a[0]['coupon_enabled']
    assert term['coupon_type']=='percentage_discount' and Decimal(term['discount_rate'])==Decimal('.875') and term['minimum_spend']=='30.00' and term['max_discount_amount']=='7.50' and term['validity_days']==18
    assert set(term['applicable_scope']['business_types'])=={'wash','product'} and term['applicable_scope']['service_item_ids']==[STORE] and term['applicable_scope']['sku_ids']==[sku]
    sqlterms=json.loads(sql('SELECT terms_json FROM coupon_template WHERE coupon_template_id='+a[0]['coupon_template_id']));assert sqlterms['terms']==term
    t.get('getStorePerformance','/owner/performance',actor=staff,failure=(403,'ACTION_FORBIDDEN'))
    run('own');run('store');assert before==economic()
    assert t.get('getOwnPerformance','/staff/performance/me',actor=staff)['consumption_paid']=='10.00'
    assert t.get('getOwnPerformance','/staff/performance/me',actor=other)['consumption_paid']=='13.20' and t.get('getStorePerformance','/owner/performance')['consumption_paid']=='23.20'
    print('PASS actual owner percentage template: one 0.875 rate, min 30 cap 7.50, legitimate service and SKU restriction, pagination 20+1 and invalid inputs produced no duplicate. Staff 20+1 original attribution rows, real phone/type/date and owner employee filter, 10.00/13.20/23.20 independent receipts; no financial, stock or grant mutations by viewing.')
if __name__=='__main__':main(scenario,client_probe=None)
