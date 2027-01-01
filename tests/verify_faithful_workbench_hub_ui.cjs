'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),P=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,nap}){
 const mode=process.env.UI_APT_PHASE,aid=process.env.UI_HUB_AID,mid=process.env.UI_HUB_MID
 const mobile=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const has=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 await ev("sessionStorage.actor='local-"+(mode==='notice'?'owner':'join')+"'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'));await wait(has('NewPet K1'))
 const before=traffic.length
 if(mode==='hubs'){
  await wait(has('K1 豆豆'));await wait(present('待结算'));await wait(has('煤球'));await mobile('ST01')
  await click('待结算');await wait(has('¥45.00'));await click('在住寄养');await wait(v('[role=button].fd-menurow')+'.filter(e=>e.innerText.includes("实际入住")).length===2');await mobile('ST01-expanded');await click('业务');await wait(present('预约管理'));await mobile('ST03')
  await click('预约管理');await wait(v('.fd-schedule .fd-appt-row')+'.length>0');await click('返回业务目录');await click('快捷入口');await wait(present('临时开单'));await mobile('ST04')
  await click('临时开单');await wait(v('.quick-service')+'.length>0');await click('返回快捷入口');await click('我的');await wait(present('返回顾客端'));A.equal(await ev('Boolean('+present('老板管理')+')'),false)
  A.equal(traffic.slice(before).filter(r=>r[0]!=='GET').length,0)
 }else if(mode==='profile'){
  await click('我的');await click('Fixture join · 店员');await wait(has('本人称呼'));await wait(has('NewPet K1'))
  await click('保存我的称呼');await wait(has('请填写1至64个字符的本人称呼'));A.ok(!traffic.slice(before).some(r=>r[1].endsWith('/staff/me/display-name')))
  const i=v('input[aria-label=修改本人称呼]')+'[0]';await wait(i);await ev(i+".value='河畔值班员';"+i+".dispatchEvent(new Event('input',{bubbles:true}))");await wait('!'+has('请填写1至64个字符的本人称呼'));await mobile('ST06');await click('保存我的称呼')
  await wait(v('.fd-staff-profile-facts')+'.some(e=>e.innerText.includes("河畔值班员")&&e.innerText.includes("店员")&&e.innerText.includes("在职"))');await mobile('ST06-saved')
  A.equal(traffic.slice(before).filter(r=>r[1].endsWith('/staff/me/display-name')&&r[2]===200).length,1)
 }else if(mode==='notice'){
  await click('我的');await click('站内消息');const n=v('.fd-message-row')+'.find(e=>e.innerText.includes("预约"))';await wait(n);const boundary=traffic.length;await ev(n+'.click()')
  await wait(v('#staff-appointment')+'.some(e=>e.innerText.includes("K1"))');await click('返回预约上一级')
  await wait(v('.fd-message-detail')+'.some(e=>e.innerText.includes("已读"))');await mobile('ST09')
  const read=traffic.slice(boundary).findIndex(r=>r[0]==='POST'&&r[1].endsWith('/messages/'+mid+'/read')&&r[2]===200)
  const original=traffic.slice(boundary).findIndex(r=>r[0]==='GET'&&r[1].endsWith('/staff/appointments/'+aid)&&r[2]===200);A.ok(original>=0&&read>original)
  await click('查看预约');await wait(v('#staff-appointment')+'.length>0');A.equal(traffic.filter(r=>r[0]==='POST'&&r[1].endsWith('/messages/'+mid+'/read')).length,1)
 }else if(mode==='security'){
  await ev("sessionStorage.setItem('hub-prior',JSON.parse(localStorage.getItem('newpet:staff:token')));true")
  await click('我的');await click('账号与安全');await wait(has('小程序身份'));await mobile('ST10');await click('退出登录')
  await wait(v('.fd-work-identity-wall')+'.length>0');A.equal(await ev("(async()=>{const r=await fetch('/api/v1/staff/workbench',{headers:{'X-Miniapp-Client':'staff',Authorization:'Bearer '+sessionStorage.getItem('hub-prior')}});return r.status})()"),401)
  A.equal(traffic.slice(before).filter(r=>r[0]==='DELETE'&&r[1].endsWith('/auth/session')&&r[2]===204).length,1)
 }else{
  const dir=process.env.UI_HUB_SIGNALS;fs.writeFileSync(P.join(dir,'valid'),'ordinary');for(let i=0;i<200&&!fs.existsSync(P.join(dir,'removed'));i++)await nap(125);A.ok(fs.existsSync(P.join(dir,'removed')))
  await click('刷新门店待办');await wait(v('.fd-work-identity-wall')+'.length>0');await wait(has('当前没有可用的工作台身份'));A.ok(!await ev(present('订单与收银')));A.equal(await ev(v('.fd-desktop')+'.length'),0);await mobile('ST13')
  A.ok(traffic.slice(before).some(r=>r[1].endsWith('/staff/workbench')&&r[2]===401));await click('返回顾客端');await wait(present('微信一键登录'));await click('微信一键登录');await click('我的');await wait(present('加入或开设门店'));A.ok(!await ev(present('进入门店工作台')))
 }
}
