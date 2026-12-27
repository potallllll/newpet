"""Real owned loopback evidence for existing controls; not a WeChat device or a deployed store."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    orig=t.write('createBoardingOrder','/staff/boarding-orders','sidecar-original',{'customer_id':STORE,'items':[{'pet_id':STORE,'item_original_unit_price':'40.00','check_in_at':(now-timedelta(hours=6)).isoformat(),'expected_checkout_at':(now+timedelta(days=2)).isoformat(),'boarding_admission_check_status':'no_obvious_issue','boarding_admission_decision':'accepted'}]},want=201)
    stay=orig['boarding_ids'][0];other=t.create_sku('not-food',9)
    food=t.write('createStoreProduct','/staff/products','sidecar-food',{'product_name':'可选鸡肉罐','sale_price':'6.80','product_category_id':t.category,'boarding_feed_enabled':True,'product_enabled':True,'is_recommended':True},want=201)
    f=food['sku_id'];x=other['sku_id'];lot=t.write('startStockIntake','/staff/stock-intakes','sidecar-intake',{'stock_intake_method':'manual'},want=201)
    t.write('postStockIntake','/staff/stock-intakes/'+lot['stock_intake_id']+'/post','sidecar-post',{'stock_intake_row_version':lot['stock_intake_row_version'],'items':[{'sku_id':f,'stock_intake_quantity':12}]})
    def getcart():return t.get('getCart',OWN+'/cart',actor=t.customer)
    def setcart(q,goods,key):
        c=getcart();return t.write('replaceCart',OWN+'/cart',key,{'items':[{'sku_id':k,'cart_quantity':q} for k in goods],**({'row_version':c['row_version']} if c['row_version'] else {})},actor=t.customer,method='PUT')
    def products():return sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")
    def web(phase):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=155,env={**os.environ,'UI_DESIGN_SCENARIO':'existing-customer-hub-paths','UI_APT_PHASE':phase,'UI_STAY':stay,'UI_STAY_ORDER':orig['order']['order_id']})
    for i in range(21):t.product_request('sidecar-history-'+str(i),x)
    assert products()=='21'
    before=(sql("SELECT COUNT(*) FROM consumption_order"),sql('SELECT COUNT(*) FROM payment_record'),t.stock(f),t.stock(x),sql('SELECT COUNT(*) FROM boarding_care_event'))
    web('readonly')
    assert before==(sql("SELECT COUNT(*) FROM consumption_order"),sql('SELECT COUNT(*) FROM payment_record'),t.stock(f),t.stock(x),sql('SELECT COUNT(*) FROM boarding_care_event'))
    assert t.get('getOwnBoarding',OWN+'/boardings/'+stay,actor=t.customer)['actual_checkout_at'] is None
    print('PASS true original controls: original home inbox/hours, refresh, exact recommended product, current wallet refresh, 20+2 personal order list and original refresh, explicit boarding list and its billing entry, all source Vue plus real tenant-scoped API, order/stay/inventory/payment untouched. No actual device access.')
if __name__=='__main__':main(scenario,client_probe=None)
