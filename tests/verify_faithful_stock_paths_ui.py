"""Actual edits, fallback, stock protections, originated order amendment and cancellation; all loopback."""
import os,subprocess
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN,MISSING

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);employee,eid=t.staff()
    category=t.write('createStoreProductCategory','/staff/product-categories','r44-group',{'product_category_name':'短期展架','product_category_sort_order':7},want=201)
    def make(tag,name):
        return t.write('createStoreProduct','/staff/products','r44-'+tag,{'product_category_id':category['product_category_id'],'product_name':name,'sale_price':'10.00','product_enabled':True,'is_recommended':False},want=201)
    a=make('food','训练饼');b=make('typo','误建饼干条目')
    lot=t.write('startStockIntake','/staff/stock-intakes','r44-stock',{'stock_intake_method':'manual'},want=201)
    t.write('postStockIntake','/staff/stock-intakes/'+lot['stock_intake_id']+'/post','r44-original-stock',{'stock_intake_row_version':lot['stock_intake_row_version'],'items':[{'sku_id':a['sku_id'],'stock_intake_quantity':6,'purchase_unit_price':'3.25'}]})
    req=t.product_request('r44-request',a['sku_id'],3);order=t.confirm(req,'r44-confirm',3,staff=eid,actor=employee);oid=order['order']['order_id']
    exp=order['order_hold_expires_at'];expires_sql=sql('SELECT IFNULL(CAST(order_hold_expires_at AS CHAR),CHAR(45)) FROM consumption_order WHERE order_id='+oid)
    contact=t.get('getLocalCustomer','/staff/customers/'+STORE,actor=employee)['customer_contact_mobile']
    def run(phase):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=180,env={**os.environ,'UI_DESIGN_SCENARIO':'stock-paths','UI_APT_PHASE':phase,'UI_STOCK_SKU':a['sku_id'],'UI_STOCK_UNUSED':b['sku_id'],'UI_PRODUCT_ORDER':oid,'UI_STOCK_GROUP':category['product_category_id'],'UI_STOCK_LOT':lot['stock_intake_id'],'UI_TEST_CUSTOMER_PHONE':contact})
    t.stock(a['sku_id'],(6,3,3));run('catalogue')
    updated=t.view_sku(a['sku_id']);assert updated['product_name']=='烘焙训练饼' and updated['product_description']=='本店独立描述' and updated['product_enabled'] is False and updated['is_recommended'] is True and updated['boarding_feed_enabled'] is True
    assert updated['product_category_id']==t.category and not any(r['product_id']==b['product_id'] for r in t.get('listStaffProducts','/staff/products?limit=50')['items'])
    assert sql("SELECT COUNT(*) FROM product_sku WHERE store_id=910001 AND sku_id="+b['sku_id'])=='0'
    assert sql("SELECT COUNT(*) FROM product_sku WHERE store_id=910001 AND sku_id="+a['sku_id']+" AND product_category_id="+t.category)=='1'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE store_id=910001 AND action_key='product.category_move' AND object_id="+a['sku_id'])=='1'
    assert not any(r['product_category_id']==category['product_category_id'] for r in t.get('listStoreProductCategories','/staff/product-categories')['items'])
    t.get('getPublicProduct','/stores/'+STORE+'/products/'+a['product_id'],actor=t.public,failure=MISSING)
    assert t.customer_order(oid)['items'][0]['item_name']=='训练饼' and t.staff_order(oid)['items'][0]['item_name']=='训练饼'
    t.stock(a['sku_id'],(6,3,3))
    def balances(row,qty,amount,state):
        assert row['order']['customer_visible_status']==state and row['order']['paid_amount']=='0.00' and row['order']['final_receivable_amount']==amount
        assert row['items'][0]['requested_quantity']==3 and row['items'][0]['confirmed_quantity']==qty
    run('edit');t.stock(a['sku_id'],(6,2,4));balances(t.customer_order(oid),2,'20.00','pending_settlement');balances(t.staff_order(oid),2,'20.00','pending_settlement')
    new=t.staff_order(oid);assert int(new['order_amount_version'])==int(order['order_amount_version'])+1
    assert new['order_hold_expires_at']==exp and sql('SELECT IFNULL(CAST(order_hold_expires_at AS CHAR),CHAR(45)) FROM consumption_order WHERE order_id='+oid)==expires_sql
    run('cancel');t.stock(a['sku_id'],(6,0,6));assert t.staff_order(oid)['order']['customer_visible_status']==t.customer_order(oid)['order']['customer_visible_status']=='cancelled'
    assert sql('SELECT COUNT(*) FROM consumption_order')=='1' and sql('SELECT COUNT(*) FROM payment_record')=='0' and t.mov(a['sku_id'],'sale')==[] and t.mov(a['sku_id'],'return')==[]
    orig=t.get('getStockIntake','/staff/stock-intakes/'+lot['stock_intake_id'],actor=employee);assert orig['items']==[{'sku_id':a['sku_id'],'stock_intake_quantity':6,'purchase_unit_price':'3.25'}]
    run('intake')
    goods=t.get('listStaffProducts','/staff/products?limit=50',actor=employee)['items'];added=[p for p in goods if p['product_name']=='便携清洁巾'];assert len(added)==1
    ns=added[0]['sku_id'];t.stock(ns,(2,0,2));assert not any(p['product_name']=='不入库的草稿' for p in goods)
    inventory=sql("SELECT CONCAT_WS('|',COUNT(*),SUM(stock_intake_quantity),MIN(purchase_unit_price)) FROM stock_intake_item WHERE store_id=910001 AND sku_id="+ns);assert inventory=='1|2|3.60',inventory
    assert len(t.mov(ns,'intake'))==1 and sql("SELECT COUNT(*) FROM stock_intake WHERE intake_status='posted'")=='2'
    print('PASS real stock admin and order paths: selective edit/disable, retained original snapshot; only unused zero-stock item removed, reserved SKU protected. Removing temporary category moved all remaining items to the real fallback, no stock mutation. Two-party original qty 3→2, reserved 3→2→0 with explicit cancel, 6 physical throughout; no sale, payment, new order or return. Separate new-SKU intake kept its discarded line out of product records and posted exactly two units at 3.60 cost once.')
if __name__=='__main__':main(scenario,client_probe=None)
