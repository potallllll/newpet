"""Supplemental reachable source controls. Isolated real product, cart, history and original request recovery."""
import os,subprocess
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN,MISSING

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql)
    def stocked(tag,name,quantity,recommended):
        p=t.write('createStoreProduct','/staff/products','r43-'+tag,{'product_category_id':t.category,'product_name':name,'sale_price':'10.00','product_enabled':True,'is_recommended':recommended},want=201)
        draft=t.write('startStockIntake','/staff/stock-intakes','r43-intake-'+tag,{'stock_intake_method':'manual'},want=201)
        t.write('postStockIntake','/staff/stock-intakes/'+draft['stock_intake_id']+'/post','r43-post-'+tag,{'stock_intake_row_version':draft['stock_intake_row_version'],'items':[{'sku_id':p['sku_id'],'stock_intake_quantity':quantity}]})
        return p
    brush=stocked('brush','云软毛梳',18,True);tin=stocked('tin','便携食盒',12,False)
    cat=t.write('createStoreProductCategory','/staff/product-categories','r43-special-category',{'product_category_name':'独立护理','product_category_sort_order':3},want=201)
    balm=t.write('createStoreProduct','/staff/products','r43-balm',{'product_category_id':cat['product_category_id'],'product_name':'爪垫乳','sale_price':'23.50','product_enabled':True,'is_recommended':False},want=201)
    for i in range(21):t.product_request('r43-historical-'+str(i),tin['sku_id'])
    def call(phase,**extra):
        q=subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,
          'UI_DESIGN_SCENARIO':'commerce-paths','UI_APT_PHASE':phase,**extra},timeout=220)
        q.check_returncode()
    before=sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")
    call('shop')
    assert before=='21' and sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")=='22'
    own=t.get('listOwnOrders',OWN+'/orders?order_type=product',actor=t.customer)['items'];oid=own[0]['order_id']
    staff=t.staff_order(oid);their=t.customer_order(oid)
    assert staff['order']['order_id']==their['order']['order_id']==oid
    assert len(their['items'])==1 and their['items'][0]['sku_id']==brush['sku_id'] and their['items'][0]['requested_quantity']==3
    assert sql("SELECT item_snapshot->>'$.cart_note' FROM consumption_order_item WHERE order_id="+oid)=='请在本店核对三把'
    cart=t.get('getCart',OWN+'/cart',actor=t.customer);assert cart['items']==[] and cart['cart_note']=='仅保存空购物车草稿'
    outsider=t.login('customer','founder');t.customer_order(oid,actor=outsider,failure=MISSING)
    call('history',UI_ORDER_ID=oid)
    template=t.write('createCouponTemplate','/owner/coupon-templates','r43-template',{'coupon_name':'本店护理核验券','terms':{'coupon_type':'direct_discount','discount_amount':'2.50','validity_days':30,'applicable_scope':{'business_types':['other']}}},want=201)
    coupons=t.write('grantCustomerCoupons','/staff/customers/'+STORE+'/coupons/grants','r43-grants',{'items':[{'coupon_template_id':template['coupon_template_id'],'coupon_grant_quantity':21}],'audit_reason':None},want=201)['coupon_instance_ids']
    removed=min(coupons,key=int);t.write('removeUnusedCoupons','/staff/customers/'+STORE+'/coupons/removals','r43-remove',{'coupon_instance_ids':[removed],'audit_reason':None})
    before_assets=sql("SELECT CONCAT_WS('|',COUNT(*),SUM(removed_at IS NOT NULL)) FROM coupon_instance WHERE customer_id=910001")
    call('coupons',UI_REMOVED=removed)
    for op,route,actor in [('getOwnWallet',OWN+'/wallet',t.customer),('getStaffWallet','/staff/customers/'+STORE+'/wallet',t.owner)]:
        w=t.get(op,route,actor=actor);assert w['available_coupon_count']==20 and w['available_balance']=='0.00'
    assert before_assets=='21|1' and sql("SELECT CONCAT_WS('|',COUNT(*),SUM(removed_at IS NOT NULL)) FROM coupon_instance WHERE customer_id=910001")==before_assets
    assert sql("SELECT COUNT(*) FROM consumption_order WHERE order_type='product'")=='22' and sql('SELECT COUNT(*) FROM payment_record')=='0'
    t.stock(brush['sku_id'],(18,0,18));t.stock(tin['sku_id'],(12,0,12));t.stock(balm['sku_id'],(0,0,0))
    print('PASS real commerce paths: catalogue search/recommend/category/out-of-stock; actual add receipt lost then recovered once; quantity/note/save/removal; direct request lost then exact original replay (one 3x request). Read-only 22-order history cursor, filters, offline recovery and exact original. Own coupon list 20 current plus 1 historic with real second page/lost-read recovery; independent customer/staff/SQL, zero payment or inventory reservation.')
if __name__=='__main__':main(scenario,client_probe=None)
