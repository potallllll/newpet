'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const phase=process.env.UI_APT_PHASE,person=process.env.UI_CUSTOMER_NAME
 const vis=s=>'[...document.querySelectorAll('+JSON.stringify(s)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const edit=async(q,x)=>{const e=vis(q)+'[0]';await wait(e);await ev(e+'.value='+JSON.stringify(x)+';'+e+".dispatchEvent(new Event('input',{bubbles:true}))")}
 const native=async(q,event,val)=>{const e=vis(q)+'[0]';await wait(e);await ev(e+'.dispatchEvent(new CustomEvent('+JSON.stringify(event)+',{detail:{value:'+JSON.stringify(val)+'},bubbles:true}))')}
 const photos=async(n,q)=>{for(const w of [320,375,430])await snap(n,w,q)}
 const writes=()=>traffic.filter(r=>r[0]==='POST'&&!r[1].includes('/auth/'))
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台')
 if(phase==='records'){
  await wait(present('刷新门店待办'));await ev("window.holdReceipt='/staff/workbench'");await click('刷新门店待办');await wait('window.waitingReceipt===true');await click('客户')
  const visibleRow=present('查看本店顾客：'+person).replace('&&!b.disabled','');await wait(visibleRow);A.ok(traffic.some(x=>x[0]==='GET'&&x[1].endsWith('/staff/customers')&&x[2]===200));await ev("window.holdReceipt=''")
 }else await click('客户')
 await click('查看本店顾客：'+person)
 await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.title+' · '+opt.content;for(const [label,confirm] of [['返回核对',false],['明确确认本次操作',true]]){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
 if(phase==='recharge'||phase==='records'){
  await click('顾客钱包与充值记录');await wait(present('登记充值'));await wait(has('本店可用'))
  if(phase==='records'){
   await photos('ST20');await click('充值记录');await wait(present('查看原充值 '+process.env.UI_RECHARGE));await photos('ST22')
   await click('查看原充值 '+process.env.UI_RECHARGE);await wait(has('只读'));await wait(has('18.05'));await wait(has('2.15'));A.ok(!await ev(present('核对这笔原充值的退款')));await photos('ST22-receipt');await click('返回钱包上一级');await wait(present('查看原充值 '+process.env.UI_RECHARGE));A.equal(writes().length,0);return
  }
  await click('登记充值');await wait(present('确认登记'));const form='.fd-recharge-entry '
  await edit(form+'input[aria-label="实收本金"]','18.05');await edit(form+'input[aria-label="赠送余额（选填）"]','2.15');await click('确认登记');await wait(has('赠送余额或优惠券时必须填写备注'));A.equal(writes().length,0)
  await edit(form+'input[aria-label="赠送余额或优惠券时须填写备注"]','隔离联调真实到账');await native(form+'picker:not([mode])','change',2);await wait('!'+has('赠送余额或优惠券时必须填写备注。'));await photos('ST21');await click('确认登记');await wait(has('钱包到账 ¥20.20'));await click('返回核对');A.equal(writes().length,0)
  await click('确认登记');await wait(has('钱包到账 ¥20.20'));await photos('ST21-dialog-adapter');await click('明确确认本次操作');await wait(has('已记账 · 原充值单'));await wait(has('18.05'));await photos('ST21-receipt')
  A.equal(writes().filter(x=>x[1].endsWith('/recharges')&&x[2]===201).length,1);return
 }
 await click('会员资产 · 优惠券');await wait(present('可使用'))
 if(phase==='grant'){
  await click('单独赠送优惠券');await wait(present('选择赠券模板'));await click('选择赠券模板');await click('选择 · 春日护理券')
  await native('.fd-member-coupons input[aria-label="赠送张数"]','input','0');await click('确认赠券');await wait(has('正整数'));A.equal(writes().length,0)
  await native('.fd-member-coupons input[aria-label="赠送张数"]','input','2');await edit('.fd-member-coupons input[aria-label="本次操作原因（选填）"]','本店独立赠送');await wait('!'+has('每种券的张数须为正整数。'));await wait(has('2 张'));await photos('ST25')
  await click('确认赠券');await click('返回核对');A.equal(writes().length,0);await click('确认赠券');await click('明确确认本次操作');await wait(has('赠券已确认'));await wait(has('2 张'));await photos('ST24')
  A.equal(writes().filter(x=>x[1].endsWith('/coupons/grants')&&x[2]===201).length,1);return
 }
 await click('减少未用券');await wait(has('仅选择该顾客未用券'));A.ok(!await ev(present('删除所选未用券（0 张）')))
 const sel=process.env.UI_COUPON;await native('.fd-member-coupons checkbox-group','change',[sel])
 await edit('.fd-member-coupons input[aria-label="本次操作原因（选填）"]','撤回其中一张未用券');await photos('ST25-remove');await click('删除所选未用券（1 张）');await click('返回核对');A.equal(writes().length,0)
 await click('删除所选未用券（1 张）');await click('明确确认本次操作');await wait(has('删除未用券已确认'));await click('历史券');await wait(has('已删除'));await photos('ST24-history')
 A.equal(writes().filter(x=>x[1].endsWith('/coupons/removals')&&x[2]===200).length,1)
}
