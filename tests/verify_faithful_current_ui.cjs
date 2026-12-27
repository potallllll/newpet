'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const phase=process.env.UI_DESIGN_SCENARIO.slice(8),id=process.env.UI_CURRENT_ID,order=process.env.UI_CURRENT_ORDER
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const cards=v('.fd-current .fd-service-card'),s='/customer/stores/910001/service-records/'+id
 const shots=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const countAck=()=>traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/viewed')).length
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录')
 if(phase==='all'){
  await wait(present('查看全部当前服务'));await wait(cards+'.length===3')
  A.ok(await ev(cards+'.some(e=>e.innerText.includes("洗护中")&&e.innerText.includes("K1 豆豆"))'))
  await click('查看全部当前服务');await wait(cards+'.length===4');A.equal(await ev(cards+'.filter(e=>e.innerText.includes("请等待门店确认")).length'),3)
  await shots('CU02');await click('返回首页');await wait(cards+'.length===3');A.equal(countAck(),0)
 }else if(phase==='mixed'){
  await wait(present('查看本次服务结果'));await wait(cards+'.length===3')
  const facts=await ev(cards+'.map(e=>e.innerText)');A.ok(facts.some(x=>x.includes('云团')&&x.includes('洗护中')));A.ok(facts.some(x=>x.includes('棉花')&&x.includes('在住')));A.ok(facts.some(x=>x.includes('K1 豆豆')&&x.includes('洗护完毕')))
  await click('查看全部当前服务');await wait(cards+'.length===7');A.equal(await ev(cards+'.filter(e=>e.innerText.includes("请等待门店确认")).length'),3);A.equal(await ev(cards+'.filter(e=>e.innerText.includes("已确认")).length'),1)
  await shots('CU02-mixed');await click('返回首页');await wait(cards+'.length===3');A.equal(countAck(),0)
 }else if(phase==='result'){
  await wait(present('查看本次服务结果'));A.equal(countAck(),0)
  await click('稍后查看');await wait(present('查看本次服务结果'));A.equal(countAck(),0)
  await click('查看本次服务结果');await wait(v('#own-service')+'.some(e=>e.innerText.includes("毛发已梳理")&&e.innerText.includes("'+order+'"))')
  await shots('CU19');A.equal(countAck(),1);A.ok(traffic.some(t=>t[0]==='POST'&&t[1].endsWith(s+'/viewed')&&t[2]===200))
  await click('查看服务原单');await wait(present('查看服务'));await click('查看服务')
  await wait(v('#own-service')+'.some(e=>e.innerText.includes("毛发已梳理"))');A.equal(countAck(),1)
 }else{
  await wait(cards+'.length===3');A.equal(await ev('Boolean('+present('查看本次服务结果')+')'),false)
  await click('我的订单');await wait(v('.fd-own-order-row')+'.length===3')
  const entry=v('.fd-own-order-row')+'.find(e=>e.innerText.includes("K1 豆豆"))';await wait(entry);await ev(entry+'.click()');await wait(present('查看服务'));await click('查看服务')
  await wait(v('#own-service')+'.some(e=>e.innerText.includes("毛发已梳理")&&e.innerText.includes("'+order+'"))');A.equal(countAck(),0)
 }
 A.equal(traffic.filter(t=>t[0]==='POST'&&/\/(appointments|orders|payment-records)$/.test(t[1])).length,0)
}
