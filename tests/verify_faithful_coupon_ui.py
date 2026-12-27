"""Owner template receipt, immutable grant, ordinary employee policy and separately authenticated customer copy."""
import os,subprocess
from verify_k2 import main,ROOT
from verify_m3_1_b import Shop
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);employee,_=t.staff('join')
 def web(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'coupon-real','UI_APT_PHASE':phase},check=True,timeout=145)
 def templates():return t.get('listGrantableTemplates','/staff/coupon-templates?template_state=all')['items']
 def exact():
  a=[v for v in templates() if v['coupon_name']=='旅行洗护满减'];assert len(a)==1;return a[0]
 web('create');a=exact();tid=a['coupon_template_id']
 assert a['row_version']=='1' and a['terms']['discount_amount']=='5.00' and a['terms']['applicable_scope']=={'business_types':['wash']}
 def db():return sql("""SELECT CONCAT_WS('|',COUNT(*),MIN(JSON_UNQUOTE(JSON_EXTRACT(terms_json,'$.terms.discount_amount'))),MIN(row_version)) FROM coupon_template WHERE store_id=910001 AND coupon_name='旅行洗护满减'""")
 assert db()=='1|5.00|1'
 assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='coupon.template.create' AND object_id="+tid)=='1'
 grant=t.write('grantCustomerCoupons','/staff/customers/910001/coupons/grants','r26-owned-grant',{'items':[{'coupon_template_id':tid,'coupon_grant_quantity':1}],'audit_reason':None},actor=employee,want=201)
 iid,=grant['coupon_instance_ids'];snapshot=sql('SELECT HEX(CAST(terms_snapshot AS CHAR)) FROM coupon_instance WHERE coupon_instance_id='+iid)
 def own():
  rows=t.get('listOwnCoupons','/customer/stores/910001/coupons',actor=t.customer)['items'];return next(x for x in rows if x['coupon_instance_id']==iid)
 before=own();assert before['terms']['discount_amount']=='5.00' and 'coupon_note' not in before
 web('edit-disable');b=exact();assert b['coupon_enabled'] is False and db()=='1|8.00|3'
 assert own()==before and sql('SELECT HEX(CAST(terms_snapshot AS CHAR)) FROM coupon_instance WHERE coupon_instance_id='+iid)==snapshot
 t.write('updateCouponTemplate','/owner/coupon-templates/'+tid,'r26-staff-denied',{'row_version':b['row_version'],'coupon_name':b['coupon_name'],'terms':b['terms'],'coupon_enabled':True,'coupon_note':None},actor=employee,method='PUT',failure=(403,'ACTION_FORBIDDEN'))
 assert not any(r['coupon_template_id']==tid for r in t.get('listGrantableTemplates','/staff/coupon-templates',actor=employee)['items'])
 web('customer');assert sql('SELECT COUNT(*) FROM coupon_instance WHERE coupon_template_id='+tid)=='1' and db()=='1|8.00|3' and t.sql('SELECT COUNT(*) FROM payment_record')=='0'
 print('PASS template mismatch after real commit: DB exactly one original ¥5.00, no automatic replay; explicit same operation recovered. Changed template ¥8.00 then disabled, original issued customer ¥5.00 terms and SQL snapshot unchanged, no payment, employee cannot maintain template.')
if __name__=='__main__':main(scenario,client_probe=None)
