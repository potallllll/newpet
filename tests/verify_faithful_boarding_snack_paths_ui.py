"""Real owned loopback evidence for existing controls; not a WeChat device or a deployed store."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    orig=t.write('createBoardingOrder','/staff/boarding-orders','sidecar-original',{'customer_id':STORE,'items':[{'pet_id':STORE,'item_original_unit_price':'40.00','check_in_at':(now-timedelta(hours=6)).isoformat(),'expected_checkout_at':(now+timedelta(days=2)).isoformat(),'boarding_admission_check_status':'no_obvious_issue','boarding_admission_decision':'accepted'}]},want=201)
    stay=orig['boarding_ids'][0];other=t.create_sku('not-food',9)
    food=t.write('createStoreProduct','/staff/products','sidecar-food',{'product_name':'可选鸡肉罐','sale_price':'6.80','product_category_id':t.category,'boarding_feed_enabled':True,'product_enabled':True},want=201)
    f=food['sku_id'];x=other['sku_id'];lot=t.write('startStockIntake','/staff/stock-intakes','sidecar-intake',{'stock_intake_method':'manual'},want=201)
    t.write('postStockIntake','/staff/stock-intakes/'+lot['stock_intake_id']+'/post','sidecar-post',{'stock_intake_row_version':lot['stock_intake_row_version'],'items':[{'sku_id':f,'stock_intake_quantity':12}]})
    def getcart():return t.get('getCart',OWN+'/cart',actor=t.customer)
    def setcart(q,goods,key):
        c=getcart();return t.write('replaceCart',OWN+'/cart',key,{'items':[{'sku_id':k,'cart_quantity':q} for k in goods],**({'row_version':c['row_version']} if c['row_version'] else {})},actor=t.customer,method='PUT')
    def products():return sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")
    def web(phase):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=155,env={**os.environ,'UI_DESIGN_SCENARIO':'existing-snack-paths','UI_APT_PHASE':phase,'UI_STAY':stay,'UI_STAY_ORDER':orig['order']['order_id']})
    bad=setcart(2,[f,x],'sidecar-mixed');web('mixed');assert getcart()==bad and products()=='0'
    ok=setcart(3,[f],'sidecar-valid');web('cart');assert products()=='1' and not getcart()['items']
    a=sql("SELECT order_id FROM consumption_order WHERE order_type='product'");customer=t.customer_order(a);staff=t.staff_order(a)
    assert customer['order']['order_id']==staff['order']['order_id']==a and customer['order']['paid_amount']=='0.00' and customer['items'][0]['requested_quantity']==3
    assert sql("SELECT CONCAT_WS('|',boarding_id,customer_id) FROM boarding_product_order WHERE store_id=910001 AND order_id="+a)==stay+'|'+STORE
    assert sql("SELECT item_snapshot->>'$.cart_note' FROM consumption_order_item WHERE order_id="+a)=='仅本次入住额外三罐'
    assert sql('SELECT COUNT(*) FROM boarding_product_order')=='1' and sql('SELECT COUNT(*) FROM boarding_care_event')=='0' and sql('SELECT COUNT(*) FROM payment_record')=='0';t.stock(f,(12,0,12));t.stock(x,(9,0,9))
    print('PASS true original controls: mixed ineligible cart blocked without changing either line. Manual direct quantity/removal stayed local. Approved all-food cart of 3, lost real 201 then same original SKU/order/boarding id once; stored note, no food event/payment/stock movement. Actual isolated HTTP/SQL; not a native WeChat receipt.')
if __name__=='__main__':main(scenario,client_probe=None)
