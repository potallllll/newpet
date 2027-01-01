"""Current employee curates one SKU, reviews delivery, posts one movement, then corrects stock without touching reserved qty or sales."""
import os,subprocess
from verify_k2 import ROOT,main,http_client
from verify_miniapp_design_ui import prepare
from unified_login import identity
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');prepare(base,sql)
 api=http_client(base,set());st=identity(api,'join','staff');cu=identity(api,'customer','customer')
 me=api('getSessionContext','GET','/auth/session',**st)['staff_context'];assert me['role_key']=='store_staff'
 def web(mode,**args):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=145,env={**os.environ,'UI_DESIGN_SCENARIO':'stock-real','UI_APT_PHASE':mode,**args})
 web('category')
 cats=api('listStoreProductCategories','GET','/staff/product-categories',**st)['items'];ci=next(i for i,c in enumerate(cats) if c['product_category_name']=='当日入库核对');cid=cats[ci]['product_category_id']
 assert sql("SELECT product_category_sort_order FROM product_category WHERE product_category_id="+cid)=='6'
 web('product',UI_CAT_INDEX=str(ci))
 def staff_item():
  items=api('listStaffProducts','GET','/staff/products?q=%E9%9A%8F%E8%BA%AB%E6%9D%AF',**st)['items'];matches=[x for x in items if x['product_name']=='猫用随身杯'];assert len(matches)==1;return matches[0]
 p=staff_item();sku=p['sku_id'];pid=p['product_id']
 assert p['product_category_id']==cid and p['sku_spec_values']=={'label':'120mL'} and p['sale_price']=='28.80'
 def stock(on,reserve):
  row=staff_item();visible=api('getPublicProduct','GET','/stores/910001/products/'+pid)
  assert (row['on_hand_inventory_qty'],row['reserved_inventory_qty'],row['available_inventory_qty'])==(on,reserve,on-reserve)
  assert visible['sku_id']==sku and visible['inventory_status']==('available' if on>reserve else 'out_of_stock') and not ({'on_hand_inventory_qty','reserved_inventory_qty','available_inventory_qty'}&visible.keys())
  assert sql("SELECT CONCAT_WS('|',on_hand_inventory_qty,reserved_inventory_qty,available_inventory_qty) FROM product_sku WHERE store_id=910001 AND sku_id="+sku)==f'{on}|{reserve}|{on-reserve}'
 stock(0,0);web('intake',UI_STOCK_SKU=sku);stock(6,0)
 lot=sql("SELECT stock_intake_id FROM stock_intake_item WHERE store_id=910001 AND sku_id="+sku)
 assert lot.isdigit()
 fact=api('getStockIntake','GET','/staff/stock-intakes/'+lot,**st)
 assert fact['stock_intake_status']=='posted' and fact['items']==[{'sku_id':sku,'stock_intake_quantity':6}]
 assert sql('SELECT CONCAT_WS(\'|\',stock_intake_quantity,purchase_unit_price IS NULL) FROM stock_intake_item WHERE stock_intake_id='+lot)=='6|1'
 assert sql("SELECT CONCAT_WS('|',on_hand_before,on_hand_delta,on_hand_after,reserved_delta) FROM inventory_movement WHERE fact_type='intake' AND sku_id="+sku+" AND fact_id="+lot)=='0|6|6|0'
 assert sql('SELECT stock_intake_confirmed_by_staff_id FROM stock_intake WHERE stock_intake_id='+lot)==me['staff_id']
 order=api('submitProductRequest','POST','/customer/stores/910001/product-requests',**cu,key='r24-own-request',body={'items':[{'sku_id':sku,'requested_quantity':2}]},want=201)
 oid=order['order']['order_id'];stock(6,0)
 web('confirm-request',UI_STOCK_SKU=sku,UI_PRODUCT_ORDER=oid);stock(6,2)
 assert api('getStaffOrder','GET','/staff/orders/'+oid,**st)['order_performance_staff_id']==me['staff_id']
 web('adjust',UI_STOCK_SKU=sku);stock(5,2)
 assert sql("SELECT CONCAT_WS('|',on_hand_before,on_hand_delta,on_hand_after,reserved_before,reserved_after) FROM inventory_movement WHERE fact_type='adjust' AND sku_id="+sku)=='6|-1|5|2|2'
 original=api('getOwnOrder','GET','/customer/stores/910001/orders/'+oid,**cu)
 assert original['order']['paid_amount']=='0.00' and original['items'][0]['confirmed_quantity']==2 and not sql('SELECT payment_record_id FROM payment_record WHERE order_id='+oid)
 web('pay-product',UI_PRODUCT_ORDER=oid);stock(3,0)
 b=api('getOwnOrder','GET','/customer/stores/910001/orders/'+oid,**cu);assert b['order']['paid_amount']=='57.60' and b['order']['payment_status']=='paid'
 assert sql("SELECT COUNT(*) FROM inventory_movement WHERE store_id=910001 AND sku_id="+sku+" AND fact_type='sale' AND on_hand_delta=-2 AND reserved_delta=-2")=='1'
 web('physical-return',UI_PRODUCT_ORDER=oid);stock(4,0)
 r=api('getOwnOrder','GET','/customer/stores/910001/orders/'+oid,**cu);assert r['order']['paid_amount']=='57.60' and r['order']['refund_amount']=='0.00'
 assert sql("SELECT CONCAT_WS('|',returned_qty,resale_qty) FROM product_return WHERE order_id="+oid)=='2|1'
 assert sql("SELECT COUNT(*) FROM inventory_movement WHERE sku_id="+sku+" AND fact_type='return' AND on_hand_delta=1 AND reserved_delta=0")=='1'
 users=sql('SELECT COUNT(*) FROM store_customer WHERE store_id=910001')
 web('anonymous-counter',UI_STOCK_SKU=sku);stock(4,1)
 assert sql('SELECT COUNT(*) FROM store_customer WHERE store_id=910001')==users
 unnamed=sql("SELECT order_id FROM consumption_order WHERE store_id=910001 AND order_type='product' AND customer_id IS NULL")
 assert unnamed.isdigit() and not sql('SELECT payment_record_id FROM payment_record WHERE order_id='+unnamed)
 own_ids={v['order_id'] for v in api('listOwnOrders','GET','/customer/stores/910001/orders?order_type=product',**cu)['items']};assert oid in own_ids and unnamed not in own_ids
 print('PASS customer request alone reserved nothing; explicit staff attribution/confirmation held two, then actual offline payment sold exactly two. Physical return 2, only 1 resalable unit returned, zero refund. Independent anonymous counter reserved 1 without payment or creating a fake customer.')
 print('PASS actual staff category + single SKU; independent product data starts at zero. Draft review neither writes inventory nor fills an unknown cost; one posted ×6 movement. Reserved 2, low candidate rejected, correction 6→5, still reserved 2/available 3 with no sale/payment/cancellation at that stage.')
if __name__=='__main__':main(scenario,client_probe=None)
