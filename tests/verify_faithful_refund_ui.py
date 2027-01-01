"""Explicit developer + loopback-only refund adapter; no external payment rails and no change to production gates."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import main,ROOT
from verify_m3_1_b import Shop,STORE,order_id
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);emp,eid=t.staff('join')
 zone=timezone(timedelta(hours=8));now=datetime.now(zone);prior=(now-timedelta(minutes=6)).isoformat(timespec='seconds');stamp=now-timedelta(minutes=1)
 person=t.get('getLocalCustomer','/staff/customers/'+STORE,actor=emp)['customer_name']
 sku=t.create_sku('refund-brush',9)['sku_id'];request=t.product_request('r31-owned',sku,2);confirmed=t.confirm(request,'r31-confirm',2,staff=eid,actor=emp)
 oid=order_id(confirmed);sid=confirmed['settlements'][0]['settlement_id']
 t.payment(confirmed,'r31-actual-sale',when=prior,split=[{'payment_method':'cash','payment_amount':'12.00'},{'payment_method':'wechat','payment_amount':'8.00'}])
 def wallet():return t.get('getStaffWallet','/staff/customers/'+STORE+'/wallet',actor=emp)
 rec=t.write('recordRecharge','/staff/customers/'+STORE+'/recharges','r31-original-recharge',{'row_version':wallet()['row_version'],'recharge_paid_amount':'100.00','recharge_bonus_amount':'10.00','wallet_note':'隔离原充值赠额','payment_method':'cash','occurred_at':prior},actor=emp,want=201);rid=rec['recharge_id']
 def web(which):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],env={**os.environ,'UI_DESIGN_SCENARIO':'refund-closed-real' if which=='default-closed' else 'refund-local-real','UI_APT_PHASE':which,'UI_ORIG':oid,'UI_RECHARGE':rid,'UI_CUSTOMER_NAME':person,'UI_DAY':stamp.strftime('%Y-%m-%d'),'UI_MINUTE':stamp.strftime('%H:%M')},cwd=ROOT,check=True,timeout=160)
 def original():return t.customer_order(oid)['order']
 def stock():return sql('SELECT CONCAT_WS(\'|\',on_hand_inventory_qty,reserved_inventory_qty) FROM product_sku WHERE sku_id='+sku)
 before=stock();assert before=='7|0';web('default-closed')
 web('close');assert sql('SELECT COUNT(*) FROM refund_record WHERE order_id='+oid)=='0' and sql("SELECT COUNT(*) FROM refund_request WHERE request_state='closed' AND order_id="+oid)=='1' and original()['refund_amount']=='0.00'
 web('confirm');assert sql('SELECT CONCAT_WS(\'|\',COUNT(*),MIN(refund_requested_amount),MIN(refund_recorded_by_staff_id)) FROM refund_record WHERE order_id='+oid)=='1|8.00|'+eid
 allocations=sql('SELECT CONCAT_WS(\'|\',a.refund_method,a.refund_method_amount) FROM refund_allocation a JOIN refund_record r USING(store_id,refund_record_id) WHERE r.order_id='+oid+' ORDER BY a.refund_method')
 assert allocations.splitlines()==['cash|6.00','wechat|2.00'];assert original()['paid_amount']=='20.00' and original()['refund_amount']=='8.00' and original()['payment_status']=='partially_refunded'
 assert stock()==before and t.funds(oid)==(1,2) and wallet()['available_balance']=='110.00'
 web('recharge');assert sql('SELECT CONCAT_WS(\'|\',COUNT(*),MIN(returned_principal),MIN(recalled_bonus),MIN(refund_mode)) FROM wallet_recharge_refund WHERE recharge_id='+rid)=='1|20.00|2.00|standard'
 a=wallet();b=t.get('getOwnWallet','/customer/stores/'+STORE+'/wallet',actor=t.customer)
 assert (a['principal_balance'],a['bonus_balance'],a['available_balance'])==(b['principal_balance'],b['bonus_balance'],b['available_balance'])==('80.00','8.00','88.00')
 assert stock()==before and original()['refund_amount']=='8.00' and t.funds(oid)==(1,2)
 print('PASS isolated existing refund gate only: original payment ¥20 kept, one discarded nonfinancial draft, one explicit refund ¥8 recorded as cash ¥6/WeChat offline ¥2; no stock return. Separate original recharge ¥100+10, refund principal ¥20 recalled ¥2 bonus and ¥88 remained in both wallet reads. No payment provider contacted.')
if __name__=='__main__':main(scenario,client_probe=None,server_env={'NEWPET_WALLET_LOCAL_RECHARGE_ENABLED':'true','NEWPET_WALLET_LOCAL_REFUNDS_ENABLED':'true','NEWPET_WALLET_LOCAL_REFUND_READS_ENABLED':'true'})
