'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),P=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,visit,nap}){
 const B=process.env.UI_OTHER_STORE,name=process.env.UI_OTHER_NAME,sid=process.env.UI_STORE_B_SERVICE,bill=process.env.UI_STORE_B_ORDER,phase=process.env.UI_APT_PHASE
 const chooser='[...document.querySelectorAll(".fd-store-chooser")].find(e=>e.getClientRects().length&&e.getBoundingClientRect().width)',has=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const title=()=>ev('document.querySelector(".np-store-name")?.textContent'),m=async(n,q)=>{for(const w of [320,375,430])await snap(n,w,q)}
 const vis=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await wait(vis('.fd-service-card')+'.some(e=>e.innerText.includes("洗护中"))')
 if(phase==='change'){
  await click('预约');const pets=vis('checkbox-group.fd-pets')+'[0]';await wait(pets);await ev(pets+'.dispatchEvent(new CustomEvent("change",{detail:{value:["910001"]},bubbles:true}))');await wait(vis('.fd-pet-tile.fd-picked')+'.length===1')
  await click('添加特殊要求（选填）');const note=vis('textarea[aria-label="本次特殊要求（选填）"]')+'[0]';await wait(note);await ev(note+".value='只属于甲店的未提交草稿';"+note+".dispatchEvent(new Event('input',{bubbles:true}))")
 }
 if(phase==='change'){
  await click('切换门店');await wait(chooser);await wait(present('选择门店：'+name));await m('CU03')
  await click('返回原页面');await wait('!('+chooser+')');A.equal(await ev(vis('.fd-pet-tile.fd-picked')+'.length'),1);A.ok(await ev(vis('textarea[aria-label="本次特殊要求（选填）"]')+'[0].value.includes("只属于甲店")'))
  await click('切换门店');await wait(present('选择门店：'+name));const threshold=traffic.length
  await ev('window.holdReceipt='+JSON.stringify('/stores/'+B+'/appointment-services'));await click('选择门店：'+name);await wait('window.waitingReceipt===true')
  A.ok(!await ev(present('选择门店：'+name)));A.equal(await ev(vis('.fd-service-card')+'.length'),0)
  await ev("window.holdReceipt=''");await wait('!('+chooser+')');A.equal(traffic.slice(threshold).filter(t=>t[0]==='GET'&&t[1].endsWith('/stores/'+B+'/appointment-services')).length,1)
 }
 else{
  // Existing picker path also remains usable. Its public option index comes from real store data, not an assumed ID/order.
  const idx=await ev('(async()=>{const r=await fetch("/api/v1/stores",{headers:{"X-Miniapp-Client":"customer"}});if(!r.ok)throw Error("stores");return (await r.json()).data.items.findIndex(s=>s.store_id==='+JSON.stringify(B)+')})()')
  A.ok(idx>=0);const picker=vis('picker[range-key=store_name]')+'[0]';await wait(picker);await ev(picker+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+idx+'},bubbles:true}))')
 }
 const url='/pages/index/index?store_id='+B+'&service_record_id='+sid
 const pre=traffic.length
 if(phase==='change'){
  await wait(has('本店暂无可预约的洗护或美容项目'));A.equal(await ev(vis('.fd-pet-tile.fd-picked')+'.length'),0);A.ok(!await ev(has('只属于甲店的未提交草稿')))
  await m('CU04');await click('其他预约类型');await wait(present('寄养'));await click('寄养');await wait(vis('picker[mode=date]')+'.length>=2');await click('首页');await click('预约');await wait(has('本店暂无可预约的洗护或美容项目'));await click('切换门店');await click('选择门店：NewPet K1 测试门店');await wait('!('+chooser+')')
  await visit(url);await wait(vis('#own-service')+'.some(e=>e.innerText.includes('+JSON.stringify(bill)+')&&e.innerText.includes('+JSON.stringify(name)+'))')
  await click('返回首页');await click('预约');await wait(has('本店暂无可预约的洗护或美容项目'));await m('CU05')
  A.ok(traffic.slice(pre).some(t=>t[0]==='GET'&&t[1].endsWith('/'+B+'/service-records/'+sid)&&t[2]===200))
 }else{
  await wait(has(name));const dir=process.env.UI_STORE_SYNC;A.equal(await ev("JSON.parse(localStorage.getItem('newpet:customer:last-store:910001'))"),B);fs.writeFileSync(P.join(dir,'selected'),B)
  for(let i=0;i<200&&!fs.existsSync(P.join(dir,'inactive'));i++)await nap(100);A.equal(fs.readFileSync(P.join(dir,'inactive'),'utf8'),B)
  await visit('/pages/index/index');await wait(has('最近选择的门店已不可用'));await wait(present('选择门店：NewPet K1 测试门店'));A.ok(!await ev(present('选择门店：'+name)));await m('CU06')
  await click('选择门店：NewPet K1 测试门店');await wait('!('+chooser+')');await wait(vis('.fd-service-card')+'.some(e=>e.innerText.includes("洗护中"))')
  const before=traffic.length;await visit(url);await wait(has('目标门店不可用'));await wait(present('选择门店：NewPet K1 测试门店'))
  A.equal(await ev(vis('.fd-current .fd-service-card')+'.length'),0);await m('CU06-explicit')
  A.ok(!traffic.slice(before).some(t=>t[1].includes('/service-records/')),'no implicit target lookup in a fallback store')
  await click('选择门店：NewPet K1 测试门店');await wait('!('+chooser+')');await wait(vis('.fd-service-card')+'.some(e=>e.innerText.includes("洗护中"))');A.equal(await title(),'NewPet K1 测试门店')
 }
 A.ok(!traffic.some(t=>t[0]!=='GET'&&/\/(appointments|orders|product-requests|viewed)$/.test(t[1])))
}
