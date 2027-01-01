'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const phase=process.env.UI_APT_PHASE||'',dog=process.env.UI_PET_DOG_SVC,cat=process.env.UI_PET_CAT_SVC,oid=process.env.UI_PET_SHARED_ORDER
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const prof=v('.fd-entire-pet'),list=v('.fd-pet-history-row'),box=v('.fd-pet-history')+'[0]'
 const pick=async(a)=>{await wait(a);await ev(a+'.click()')}
 const has=(s,t)=>s+'.some(e=>e.innerText.includes('+JSON.stringify(t)+'))'
 const mobile=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const ack=()=>traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/viewed'))
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('我的');await click('我的宠物');await wait(prof+'.length===3')
 const enter=async label=>{await pick(prof+'.find(e=>e.innerText.includes('+JSON.stringify(label)+'))');await click('服务记录');await wait(box);await wait(present('继续读取记录'))}
 const row=txt=>list+'.find(e=>e.innerText.includes('+JSON.stringify(txt)+'))'
 if(phase==='stale'){
  await enter('狗');await click('继续读取记录');await wait(has(list,'基础洗护'))
  await ev("window.holdReceipt="+JSON.stringify('/service-records/'+dog));const starting=traffic.length
  await pick(row('基础洗护'));await wait('window.waitingReceipt===true')
  await click('返回上一级');await wait(present('编辑个人档案'));await click('返回上一级');await enter('测试短毛')
  await ev("window.holdReceipt=''");await wait('!window.waitingReceipt');await click('继续读取记录');await wait(has(list,'深度洗护'))
  A.equal(await ev(has(list,'基础洗护')),false);A.equal(await ev('Boolean('+v('#own-service')+'[0])'),false);A.equal(ack().length,0)
  A.ok(traffic.slice(starting).some(t=>t[0]==='GET'&&t[1].endsWith('/service-records/'+dog)&&t[2]===200))
 }else if(phase==='recover'){
  await pick(prof+'.find(e=>e.innerText.includes("狗"))');await wait(present('服务记录'))
  await ev(`(()=>{const original=window.uni.request.bind(window.uni);let lose=true;window.uni.request=async req=>{const answer=await original(req);if(lose&&req.method==='GET'&&new URL(req.url).pathname.endsWith('/orders')&&answer.statusCode===200){lose=false;throw Error('one genuine per-pet list receipt lost')}return answer}})()`)
  await click('服务记录');await wait(present('重新读取记录'));await wait(box+'.innerText.includes("暂时不能核对")')
  A.ok(!await ev(box+'.innerText.includes("暂无服务记录")'));await mobile('CU42-retry')
  await click('重新读取记录');await wait(present('继续读取记录'));await click('继续读取记录');await wait(has(list,'基础洗护'));A.equal(ack().length,0)
 }else if(phase==='browse'){
  await enter('新芽');await wait(box+'.innerText.includes("当前已读原单无此宠物记录")');await click('继续读取记录');await wait(box+'.innerText.includes("这只宠物在本店暂无服务记录")')
  await mobile('CU42-empty');await click('返回上一级');await wait(present('编辑个人档案'));await click('返回上一级')
  await enter('测试短毛');await wait(has(list,'寄养'));await click('继续读取记录');await wait(list+'.length===2')
  A.ok(await ev(has(list,'深度洗护')));A.equal(await ev(has(list,'基础洗护')),false);await mobile('CU42');await pick(row('寄养'));await wait(v('#own-stay')+'.some(e=>e.innerText.includes("31.50"))')
  await click('返回此宠物服务记录');await wait(box);await wait(has(list,'寄养'));A.equal(ack().length,0)
 }else{
  const dogMode=phase==='dog',label=dogMode?'狗':'测试短毛',target=dogMode?'基础洗护':'深度洗护',wrong=dogMode?'深度洗护':'基础洗护'
  await enter(label);await click('继续读取记录');await wait(has(list,target));A.equal(await ev(has(list,wrong)),false);A.equal(ack().length,0)
  await pick(row(target));const summary=dogMode?'犬只已完成基础洗护':'猫咪已完成深度洗护'
  await wait(v('#own-service')+'.some(e=>e.innerText.includes('+JSON.stringify(summary)+')&&e.innerText.includes('+JSON.stringify(oid)+'))')
  await wait(present('查看服务原单'));await click('查看服务原单');await wait(v('#own-bill')+'.some(e=>e.innerText.includes('+JSON.stringify(oid)+'))')
  await click('返回上一级');await wait(box);await wait(has(list,target));A.equal(await ev(has(list,wrong)),false)
  if(dogMode){
   await pick(row(target));await wait(present('查看本次服务的宠物档案'));await click('查看本次服务的宠物档案')
   await wait(present('编辑个人档案'));await click('本次服务照片');await wait('document.body.innerText.includes("这里只显示本次服务") && document.body.innerText.includes("本次服务未记录照片")')
   await click('收起本次服务照片');A.ok(!traffic.some(t=>/\/media\/[^/]+\/download$/.test(t[1])))
  }
  const a=ack();A.equal(a.length,1);A.ok(a[0][1].endsWith('/'+(dogMode?dog:cat)+'/viewed')&&a[0][2]===200)
 }
}
