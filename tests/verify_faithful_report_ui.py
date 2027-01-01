"""Current actor's report, original order, actual attribution, separate authorized aggregates and unchanged money."""
import os,subprocess,tempfile,time
from pathlib import Path
from verify_k2 import main,ROOT
from verify_m3_1_b import Shop,order_id,STORE
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');t=Shop(base,sql)
 seller,sid=t.staff('join');receiver,rid=t.staff('join-2')
 product=t.write('createStoreProduct','/staff/products','r25-travel-brush',{'product_name':'门店随行梳','product_category_id':t.category,'sale_price':'10.00','product_enabled':True},want=201)
 sku=product['sku_id'];lot=t.write('startStockIntake','/staff/stock-intakes','r25-stock',{'stock_intake_method':'manual'},want=201)
 t.write('postStockIntake','/staff/stock-intakes/'+lot['stock_intake_id']+'/post','r25-stock-post',{'stock_intake_row_version':lot['stock_intake_row_version'],'items':[{'sku_id':sku,'stock_intake_quantity':10}]})
 paid=t.counter('r25-paid',sku,amount='23.40',actor=seller)
 due=t.counter('r25-due',sku,amount='10.00',actor=seller)
 waived=t.counter('r25-waived',sku,amount='0.00',actor=seller)
 t.payment(paid,'r25-actual',actor=t.owner);t.waive(waived,'r25-explicit',actor=seller)
 oid=order_id(paid);orig=t.staff_order(oid);assert orig['order_performance_staff_id']==sid
 def accounts():
  return [sql('SELECT CONCAT_WS(\'|\',total_payment_amount,payment_confirmed_by_staff_id) FROM payment_record WHERE order_id='+oid),t.funds(oid),sql('SELECT CONCAT_WS(\'|\',on_hand_inventory_qty,reserved_inventory_qty) FROM product_sku WHERE sku_id='+sku)]
 before=accounts();assert before[0]=='23.40|910001' and before[1]==(1,1)
 def total(who):return t.get('getOwnPerformance','/staff/performance/me',actor=who)
 assert total(seller)['consumption_paid']=='23.40' and total(receiver)['consumption_paid']=='0.00'
 def web(phase,**extra):
  run=subprocess.Popen if phase=='removed-live' else subprocess.run
  return run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'report-real','UI_APT_PHASE':phase,'UI_PAID':oid,'UI_DUE':order_id(due),'UI_WAIVED':order_id(waived),'UI_RECEIVER':rid,**extra},**({} if phase=='removed-live' else {'check':True,'timeout':125}))
 web('move')
 assert t.staff_order(oid)['order_performance_staff_id']==rid and accounts()==before
 assert sql('SELECT order_performance_staff_id FROM consumption_order WHERE order_id='+oid)==rid
 assert sql('SELECT COUNT(*) FROM audit_log WHERE object_id='+oid+" AND audit_reason='核对原业绩归属'")=='1'
 assert total(seller)['consumption_paid']=='0.00' and total(receiver)['consumption_paid']=='23.40'
 web('departed');web('received');web('store')
 # A shortcut is not permission to read all stores. A real owner of an unrelated store
 # sees no Store A order in their directory and receives the ordinary object-not-found shape.
 first=t.login('customer','founder')
 second=t.write('registerOwnerStore','/owner/store','report-other-store',{'store_name':'隔离第二门店','store_address':'合成地址'},actor=first,want=201)
 outside=t.login('staff','founder')
 assert second['store_id']!=STORE and t.get('listStaffOrders','/staff/orders',actor=outside)['items']==[]
 a=t.staff_order(oid,actor=outside,failure=(404,'NOT_FOUND'));b=t.staff_order('98765432198765',actor=outside,failure=(404,'NOT_FOUND'))
 assert {k:v for k,v in a.items() if k!='request_id'}=={k:v for k,v in b.items() if k!='request_id'}
 t.get('getStorePerformance','/owner/performance',actor=seller,failure=(403,'ACTION_FORBIDDEN'))
 assert accounts()==before
 # Park the actual current recipient on ST85, then remove the real employment.
 # A request that was valid BEFORE departure must not authorize a new read.
 member=t.get('getSessionContext','/auth/session',actor=receiver)
 with tempfile.TemporaryDirectory(prefix='newpet-report-employment-') as temp:
  d=Path(temp);b=web('removed-live',UI_REPORT_SYNC=temp)
  try:
   stop=time.monotonic()+100
   while not (d/'at-report').exists() and b.poll() is None and time.monotonic()<stop:time.sleep(.08)
   assert (d/'at-report').exists()
   t.write('removeStaff','/owner/staff/'+rid+'/remove','r60-report-removed',{'row_version':member['staff_context']['row_version']})
   assert sql('SELECT staff_status FROM staff WHERE staff_id='+rid)=='removed'
   for op,route in [('getOwnPerformance','/staff/performance/me'),('listStaffOrders','/staff/orders'),('getStaffOrder','/staff/orders/'+oid)]:
    t.get(op,route,actor=receiver,failure=(401,'SESSION_REVOKED'))
   (d/'removed').touch();assert b.wait(timeout=125)==0
  finally:
   if b.poll() is None:b.terminate();b.wait(timeout=8)
 regular=t.get('getSessionContext','/auth/session',actor=t.login('customer','join-2'))
 assert regular['platform_user_id']==member['platform_user_id'] and regular['staff_context'] is None and accounts()==before and t.staff_order(oid)['order_performance_staff_id']==rid
 print('PASS real ST85 employment removal: three old employee reads denied immediately, open report shortcut returns 401 and renders no store data; original customer identity, original cash and historical business attribution are retained.')
 print('PASS own original/paid/due/waived separately, employee transfer moved ¥23.40 attribution only; both fresh personal totals and store totals verified. Original payer, payment split, inventory and missing regular-employee access to store statistics independently checked.')
if __name__=='__main__':main(scenario,client_probe=None)
