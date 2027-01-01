'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const has=s=>'document.body.innerText.includes('+JSON.stringify(s)+')',frames=async (name,q)=>{for(const w of [320,375,430])await snap(name,w,q)}
 const ch=async(el,value)=>{await wait(el);await ev(el+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))')}
 const type=async(el,val)=>{await wait(el);await ev(el+'.value='+JSON.stringify(val)+';'+el+'.dispatchEvent(new Event("input",{bubbles:true}))')}
 const make=()=>traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/staff/service-orders'))
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('快捷入口');await click('会员开单')
 await wait(present('查询顾客'));const query=v('.quick-service input[aria-label=搜索本店顾客]')+'[0]'
 await ev("window.holdReceipt='/staff/customers'");await type(query,'K1');await click('查询顾客');await wait('window.waitingReceipt===true')
 await type(query,'完全不同的查询');await ev("window.holdReceipt=''");await wait(present('查询顾客'));await ch(v('.quick-service picker[range-key=customer_name]')+'[0]',0);A.ok(!await ev(present('加入本单：K1 豆豆')))
 await type(query,'K1');await click('查询顾客')
 await ch(v('.quick-service picker[range-key=customer_name]')+'[0]',0);await wait(present('加入本单：K1 豆豆'))
 await click('更换顾客');await wait(present('查询顾客'));await click('保留此顾客');await wait(present('加入本单：小鸽'));await click('加入本单：小鸽');await ch(v('.fd-q-attest checkbox-group')+'[0]',['arrived']);await click('加入本单：K1 豆豆')
 const line=n=>v('.fd-q-lines')+'.find(e=>e.querySelector(".fd-q-line-head")?.innerText.includes('+JSON.stringify(n)+'))'
 const field=(l,q)=>l+'.querySelector('+JSON.stringify(q)+')'
 for(const [name,idx,price] of [['K1 豆豆',0,'42.25'],['小鸽',1,'65.50']]){const l=line(name);await ch(field(l,'picker[range-key=service_item_name]'),idx);await type(field(l,'input[aria-label="本次开单价（元）"]'),price)}
 await click('继续填写检查');await wait(has('请先核对本单所选宠物已实际到店'));A.equal(make().length,0)
 await ch(v('.fd-q-attest checkbox-group')+'[0]',['arrived']);await frames('ST32');await click('继续填写检查');await wait(present('开单并开始服务'));await click('返回选择宠物及项目');A.equal(make().length,0)
 await click('继续填写检查');await click('开单并开始服务');await wait(has('请完成每只宠物的服务前检查'));A.equal(make().length,0)
 for(const pet of ['K1 豆豆','小鸽']){
  const l=line(pet),qs=l+'.querySelectorAll(".fd-q-check picker")';await wait(qs+'.length===6')
  for(let i=0;i<6;i++)await ch(qs+'['+i+']',pet==='K1 豆豆'&&i===2?1:0)
 }
 await click('开单并开始服务');await wait(has('异常或无法检查时须填写说明'));A.equal(make().length,0)
 const dog=line('K1 豆豆');await type(field(dog,'input[placeholder="检查情况（必填）"]'),'与主人核对眼周现状')
 const decision=dog+'.querySelector(".fd-q-inspection > picker")';await ch(decision,0)
 await frames('ST32-checks');await frames('ST32-verified-before-start','.fd-q-final')
 // The store's actual match reply is held after it succeeds. A staff member may still
 // correct an inspection note during that read. Never send the now-obsolete order body.
 await ev("window.holdReceipt='/staff/appointments/match'");await click('开单并开始服务');await wait('window.waitingReceipt===true')
 await type(field(dog,'input[placeholder="检查情况（必填）"]'),'与主人现场复核眼周现状');await ev("window.holdReceipt=''")
 await wait(has('开单资料已变化'));A.equal(make().length,0)
 await click('开单并开始服务');await wait('!('+present('开单并开始服务')+')')
 A.equal(make().length,1);A.equal(make()[0][2],201);A.ok(traffic.some(t=>t[0]==='POST'&&t[1].endsWith('/staff/appointments/match')&&t[2]===200))
 A.equal(traffic.filter(t=>t[0]==='POST'&&/\/(payments|waive)$/.test(t[1])).length,0)
}
