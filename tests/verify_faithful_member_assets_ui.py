"""Separate counterparty and employee views: actual offline recharge support gate, wallet ledger and coupon lifecycle."""
import os,subprocess
from verify_k2 import main,ROOT
from verify_m3_1_b import Shop,STORE
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);emp,eid=t.staff('join')
 name=t.get('getLocalCustomer','/staff/customers/'+STORE,actor=emp)['customer_name']
 tpl=t.write('createCouponTemplate','/owner/coupon-templates','r30-gift-template',{'coupon_name':'春日护理券','terms':{'coupon_type':'direct_discount','discount_amount':'5.00','validity_days':14,'applicable_scope':{'business_types':['other']}}},want=201)
 def web(phase,**kw):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'member-assets','UI_APT_PHASE':phase,'UI_CUSTOMER_NAME':name,**kw},check=True,timeout=130)
 def verify_wallet(gifts):
  a=t.get('getStaffWallet','/staff/customers/'+STORE+'/wallet',actor=emp);b=t.get('getOwnWallet','/customer/stores/'+STORE+'/wallet',actor=t.customer)
  assert a['principal_balance']==b['principal_balance']=='18.05' and a['bonus_balance']==b['bonus_balance']=='2.15' and a['available_balance']==b['available_balance']=='20.20' and a['available_coupon_count']==b['available_coupon_count']==gifts
 web('recharge');verify_wallet(0);rid=sql('SELECT r.recharge_id FROM wallet_recharge r JOIN wallet_account a USING(store_id,wallet_account_id) WHERE a.store_id=910001 AND a.customer_id=910001');assert rid.isdigit()
 assert sql('SELECT CONCAT_WS(\'|\',COUNT(*),MIN(recharge_paid_amount),MIN(recharge_bonus_amount)) FROM wallet_recharge r JOIN wallet_account a USING(store_id,wallet_account_id) WHERE a.store_id=910001 AND a.customer_id=910001')=='1|18.05|2.15'
 assert sql('SELECT COUNT(*) FROM wallet_ledger WHERE fact_id='+rid+' AND principal_delta=18.05 AND bonus_delta=2.15')=='1'
 before=[sql('SELECT COUNT(*) FROM '+tbl) for tbl in ('wallet_recharge','wallet_ledger','consumption_order','payment_record')]
 web('records',UI_RECHARGE=rid);web('grant');verify_wallet(2)
 def owned():return {x['coupon_instance_id']:x for x in t.get('listOwnCoupons','/customer/stores/'+STORE+'/coupons',actor=t.customer)['items'] if x['coupon_template_id']==tpl['coupon_template_id']}
 coupons=owned();assert len(coupons)==2 and all(c['coupon_status']=='available' and c['coupon_source_type']=='manual_grant' and 'coupon_note' not in c for c in coupons.values())
 first,second=sorted(coupons);web('remove',UI_COUPON=first);verify_wallet(1)
 result=owned();assert set(result)=={first,second} and result[first]['coupon_status']=='removed' and result[second]['coupon_status']=='available'
 assert sql('SELECT CONCAT_WS(\'|\',COUNT(*),SUM(removed_at IS NOT NULL)) FROM coupon_instance WHERE customer_id=910001 AND coupon_template_id='+tpl['coupon_template_id'])=='2|1'
 assert [sql('SELECT COUNT(*) FROM '+tbl) for tbl in ('wallet_recharge','wallet_ledger','consumption_order','payment_record')]==before
 print('PASS recorded exactly one offline ¥18.05 + ¥2.15 recharge and one ledger entry, customer and staff read ¥20.20. Granted two ordinary coupons, removed exactly one unused original; both instances retained, one still usable, no new wallet movement or order. Default refund read control not opened.')
if __name__=='__main__':main(scenario,client_probe=None,server_env={'NEWPET_WALLET_LOCAL_RECHARGE_ENABLED':'true'})
