'use strict'
const A=require('node:assert/strict')
module.exports=async function(h){const{ev,wait,click,present,snap,traffic}=h,{v,H,fill,change}=require('./fidelity-pointer-fields.cjs')(h),phase=process.env.UI_APT_PHASE
 const frames=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const pick=(scope,label)=>v(scope+' picker')+'.find(e=>e.innerText.startsWith('+JSON.stringify(label)+'))',today=process.env.UI_TODAY,prev=process.env.UI_YESTERDAY
 await ev("sessionStorage.actor='local-"+(phase==='own'?'join':'owner')+"'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('我的')
 if(phase==='template'){
  await click('老板管理');await click('优惠券管理');await wait(present('新增券模板'));const list=v('button[aria-label^="查看模板："]')
  await wait(list+'.length===20');await click('更多模板');await wait(list+'.length===21');await click('刷新模板');await wait(list+'.length===20')
  const stateAll=v('picker')+'.find(e=>e.innerText.startsWith("显示："))';await change(stateAll,2);await wait(H('此状态下没有模板'));await change(stateAll,1);await wait(list+'.length===20');await frames('ST99-filter')
  await click('新增券模板');await fill('券名称','原店八七五折');await change(pick('.fd-template-form','类型'),2);await fill('折扣比例，如 0.9 表示九折','1.00');await fill('领取后有效天数','18');await click('全部消费');await click('保存模板');await wait(H('折扣比例须大于 0'))
  await fill('折扣比例，如 0.9 表示九折','0.8750');await fill('最高减免金额（选填）','7.50');await fill('使用门槛金额','30.00',v('.fd-template-form input[placeholder="使用门槛金额（选填）"]')+'[0]')
  await change(v('.fd-template-form checkbox-group')+'[0]',['wash','product']);await fill('限定服务项目 ID（选填，以逗号分隔）','910001');await fill('限定商品 SKU ID（选填，以逗号分隔）',process.env.UI_STOCK_SKU)
  await frames('ST100-percent-limited');await click('保存模板');await wait(H('新增模板已确认'));if(!await ev(present('查看模板：原店八七五折')))await click('更多模板');await wait(present('查看模板：原店八七五折'));A.equal(traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/owner/coupon-templates')).length,1);return
 }
 if(phase==='own')await click('我的业绩');else{await click('老板管理');await click('经营统计')}
 const s='.fd-report-filters',amount=phase==='own'?'¥10.00':'¥23.20';await wait(H(amount));await click('筛选条件')
 const period=pick(s,'期间'),start=pick(s,'开始'),end=pick(s,'结束')
 await change(period,1);await click('查询');await wait(H('净消费'));A.ok(!await ev(H(amount)));await change(period,3);await change(start,today);await change(end,prev);const before=traffic.length
 await click('查询');await wait(H('请核对起止日期'));A.equal(traffic.length,before)
 await click('不限开始日期');await click('不限结束日期');await change(start,today);await change(end,today)
 if(phase==='own'){
  await change(pick(s,'订单类型'),4);await fill('本店顾客联系手机号（筛选订单）',process.env.UI_TEST_CUSTOMER_PHONE);await click('查询');await wait(H(amount));await click('本人归属订单');const rows=v('.fd-perf-record')
  await wait(rows+'.length===1');await wait(present('查看本人原单 '+process.env.UI_PRODUCT_ORDER));await click('返回业绩概览');if(!await ev(v(s+' input[aria-label^=本店顾客]')+'.length'))await click('筛选条件')
  await fill('本店顾客联系手机号（筛选订单）','');await click('查询');await wait(H(amount));await click('本人归属订单');await wait(rows+'.length===20');await click('查看更多');await wait(rows+'.length===21');await frames('ST86-paged');await click('返回业绩概览');await click('收起')
 }else{
  const roster=pick(s,'归属员工'),labels=await ev(roster+'.getAttribute("range")');const options=String(labels).split(',');const index=options.findIndex(x=>x.includes('#'+process.env.UI_TARGET_STAFF));A.ok(index>0,'real employee range')
  await change(roster,index);await click('查询');await wait(H('¥13.20'));A.ok(!await ev(H('¥23.20')));await frames('ST98-employee-filter')
  await change(roster,0);await click('查询');await wait(H('¥23.20'));await click('收起')
 }
 A.equal(traffic.filter(t=>t[0]!=='GET'&&(t[1].includes('/performance')||t[1].includes('/payments'))).length,0)
}
