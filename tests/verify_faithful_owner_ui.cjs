'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const mode=process.env.UI_APT_PHASE,day=process.env.UI_OWNER_DAY
 const v=s=>'Array.from(document.querySelectorAll('+JSON.stringify(s)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const mobile=async(name,at)=>{for(const w of [320,375,430])await snap(name,w,at)}
 const pick=async(q,val)=>{await wait(q);await ev(q+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(val)+'},bubbles:true}))');await nap(110)}
 const fill=async(q,val)=>{await wait(q);await ev(q+'.value='+JSON.stringify(val)+';'+q+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(65)}
 const hit=async q=>{await wait(q);await ev(q+'.click()');await nap(230)}
 const writes=(start)=>traffic.slice(start).filter(x=>['POST','PUT','PATCH','DELETE'].includes(x[0]))
 await ev('sessionStorage.actor='+JSON.stringify(mode==='regular'?'local-join':'local-owner'));await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('我的')
 if(mode==='regular'){A.ok(!await ev(present('老板管理')));A.ok(!await ev(present('创建邀请码')));A.ok(!await ev(present('邀请员工')));await mobile('ST05-regular');return}
 await click('老板管理');await wait(present('员工管理'));let start=traffic.length
 if(mode==='read-invite'){
  await mobile('ST88');await click('门店资料');await wait('document.body.innerText.includes("NewPet K1 测试门店")');await mobile('ST89');await click('返回老板管理上一级')
  await click('创建邀请码');await wait('document.body.innerText.includes("正式通道未开放")')
  A.ok(!await ev(present('确认生成入职邀请')));A.ok(!await ev(present('复制入职邀请码')));A.ok(!await ev(present('微信分享入职邀请')));await mobile('ST101-gate')
  await click('返回老板管理上一级');await click('员工管理');await wait(present('验收店员'));await mobile('ST95');await click('邀请员工')
  await wait(present('确认生成入职邀请'));await mobile('ST97');A.equal(writes(start).length,0)
  await click('确认生成入职邀请');await wait(present('微信分享入职邀请'));A.deepEqual(writes(start).map(x=>[x[1],x[2]]),[['/api/v1/owner/staff-invitations',201]])
  // The emulator only verifies the copy control receives an actual nonempty invite. Never export it.
  await ev('window.uni.setClipboardData=arg=>{window.copiedFixtureInvite=typeof arg.data==="string" && arg.data.length>10}')
  await click('复制入职邀请码');A.equal(await ev('window.copiedFixtureInvite'),true);await mobile('ST97-created')
 }else if(['disable','restore','remove'].includes(mode)){
  await click('员工管理');await wait(present('验收店员'));await click('验收店员');await wait(v('.fd-team-record .fd-section-name')+'[0]');await mobile(mode==='restore'?'ST96-disabled':'ST96')
  if(mode==='remove'){
   await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.content;for(const [caption,confirm] of [['保留任职',false],['确认移出该员工',true]]){const b=document.createElement('button');b.textContent=caption;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
   await click('移出');await click('保留任职');A.equal(writes(start).length,0);await click('移出');await click('确认移出该员工');await wait(present('邀请员工'));A.ok(!await ev(present('验收店员')))
  }else{await click(mode==='disable'?'停用':'恢复');await wait(present(mode==='disable'?'恢复':'停用'))}
  A.equal(writes(start).filter(x=>x[1].endsWith('/'+mode)&&x[2]===200).length,1)
 }else if(mode==='hours'){
  await click('营业与预约设置');await wait(present('调整营业与临休'));await mobile('ST91');await click('调整营业与临休');await wait(present('添加临休'));await mobile('ST91-editor')
  const d=v('.fd-owner-hours picker[mode=date]'),t=v('.fd-owner-hours picker[mode=time]')
  await pick(d+'[0]',day);await pick(d+'[1]',day);await pick(t+'[2]','10:00');await pick(t+'[3]','12:00')
  await click('添加临休');await wait('document.querySelector(".fd-owner-hours").innerText.includes('+JSON.stringify(day+' 12:00')+')')
  await click('返回老板管理上一级');await click('查看营业日历');await pick(v('.fd-owner-calendar picker[mode=date]')+'[0]',day);await wait('document.querySelector(".fd-owner-calendar").innerText.includes('+JSON.stringify(day+' 10:00')+')');await mobile('ST92')
  A.equal(writes(start).filter(x=>x[0]==='PUT'&&x[1].endsWith('/business-settings')&&x[2]===200).length,1)
 }else{
  await click('服务项目');await wait(present('新增服务项目'))
  if(mode==='item-create'){const careRow=v('.fd-owner-item')+'.find(e=>e.innerText.includes("店内护理验收"))';await wait(careRow+'?.innerText.includes("仅门店开单")');A.ok(!(await ev(careRow+'.innerText')).includes('可预约'));await mobile('ST93');await click('新增服务项目');await fill(v('input[aria-label="项目名称"]')+'[0]','护毛验收');await fill(v('input[aria-label="参考价"]')+'[0]','83.50');await click('保存项目');await wait(v('.fd-owner-item')+'.some(e=>e.innerText.includes("护毛验收"))')}
  else{
   const r=v('.fd-owner-item')+'.find(e=>e.innerText.includes("护毛验收"))';await wait(r)
   await hit(r+'.querySelector("button")')
   if(mode==='item-edit'){await wait(present('保存项目'));await mobile('ST94');await fill(v('input[aria-label="参考价"]')+'[0]','90.00');await click('保存项目');await wait(r+'?.innerText.includes("90.00")')}
   else{const label=mode==='item-disable'?'停用':'恢复';await click(label);await wait(r+'?.innerText.includes('+JSON.stringify(mode==='item-disable'?'已停用':'可预约')+')')}
  }
  A.equal(writes(start).filter(x=>x[1].includes('/owner/service-items')&&x[2]>=200&&x[2]<300).length,1)
 }
 if(output)fs.writeFileSync(path.join(output,'owner-'+mode+'.json'),JSON.stringify({scope:'source Vue + real staff and customer identities; first-party disposable DB; no secrets or full staff numbers exported',shots,traffic},null,2))
}
