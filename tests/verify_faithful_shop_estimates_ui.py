"""CU30–34: display-only exact-fen estimates with two live offers; frozen price of an original order never rewritten."""
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN
import os,subprocess

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql)
    def item(name,key,price):
        return t.write('createStoreProduct','/staff/products','r51-'+key,{'product_category_id':t.category,'product_name':name,'sale_price':price,'product_enabled':True,'is_recommended':True},want=201)
    a=item('试用小梳','comb','0.10');b=item('试用指套','ring','0.20');ai=a['sku_id'];bi=b['sku_id']
    lot=t.write('startStockIntake','/staff/stock-intakes','r51-both',{'stock_intake_method':'manual'},want=201)
    t.write('postStockIntake','/staff/stock-intakes/'+lot['stock_intake_id']+'/post','r51-post',{'stock_intake_row_version':lot['stock_intake_row_version'],'items':[{'sku_id':s,'stock_intake_quantity':8} for s in (ai,bi)]})
    def cart():return t.get('getCart',OWN+'/cart',actor=t.customer)
    def make(key):
        c=cart();return t.write('replaceCart',OWN+'/cart','r51-'+key,{'items':[{'sku_id':ai,'cart_quantity':3},{'sku_id':bi,'cart_quantity':2}],**({'row_version':c['row_version']} if c['row_version'] else {})},actor=t.customer,method='PUT')
    def web(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'shop-estimates','UI_APT_PHASE':phase,'UI_SKU_A':ai,'UI_SKU_B':bi},check=True,timeout=160)
    initial=make('cart');web('usable')
    assert cart()['items']==[] and sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")=='1'
    oid=sql("SELECT order_id FROM consumption_order WHERE order_type='product'");own=t.customer_order(oid);st=t.staff_order(oid)
    for o in (own,st):
        assert {(q['sku_id'],q['requested_quantity'],q['item_original_unit_price']) for q in o['items']}=={(ai,3,'0.10'),(bi,2,'0.20')}
        assert o['order']['customer_visible_status']=='pending' and o['order']['paid_amount']=='0.00' and o['order']['final_receivable_amount'] is None
    assert sql("SELECT COUNT(*) FROM consumption_order_item WHERE order_id="+oid+" AND item_snapshot->>'$.cart_note'='请按核对页所列两种商品办理'")=='1'
    t.stock(ai,(8,0,8));t.stock(bi,(8,0,8));assert sql('SELECT COUNT(*) FROM payment_record')=='0'
    held=make('later');r=t.view_sku(bi);t.write('adjustInventory','/staff/products/'+bi+'/inventory-adjustments','r51-actual-zero',{'row_version':r['row_version'],'on_hand_inventory_qty':0,'audit_reason':'隔离盘点，现场已无库存'})
    web('unavailable')
    assert cart()==held and sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")=='1' and t.customer_order(oid)==own
    t.stock(ai,(8,0,8));t.stock(bi,(0,0,0));assert sql('SELECT COUNT(*) FROM payment_record')=='0'
    print('PASS exact cart preview only: live 0.10 × 3 and 0.20 × 2 show reference 0.70, changing 3→4→3 changes estimate without persistence. Final edited note saved once with exactly two lines, no confirmed receivable, reservation or payment. Actual stockout before review yields pending quote; cannot create a second order or alter the original.')
if __name__=='__main__':main(scenario,client_probe=None)
