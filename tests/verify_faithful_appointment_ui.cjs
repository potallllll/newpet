'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const step=process.env.UI_APT_PHASE,staff=step==='confirm'||step.startsWith('staff-'),id=process.env.UI_APT_ID
 const visible=s=>'[...document.querySelectorAll('+JSON.stringify(s)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const selectEl=async expr=>{await wait(expr);await ev(expr+'.click()');await nap(170)}
 const event=async(expr,v)=>{await wait(expr);await ev(expr+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(v)+'},bubbles:true}))');await nap(70)}
 const screenshot=async(s)=>{
  // Redact this invited fixture customer's phone *in exported evidence only*; the real
  // business UI still permits the authorized worker to see the actual contact.
  if(staff)await ev('(()=>{const x=document.createElement("style");x.id="qa-redact-phone";x.textContent=".fd-phone-action{color:transparent!important;position:relative!important}.fd-phone-action:before{content:\\\"测试联系电话 · 截图已遮盖\\\";position:absolute;inset:0;display:flex;align-items:center;color:#645347;background:white}";document.head.appendChild(x)})()')
  try{for(const w of [320,375,430])await snap(s,w)}finally{if(staff)await ev('document.getElementById("qa-redact-phone")?.remove()')}
 }
 await ev("sessionStorage.actor="+JSON.stringify(staff?'local-owner':'local-customer'));await click('微信一键登录')
 if(staff){
  await click('我的');await click('进入门店工作台');await click('业务');await click('预约管理')
  const rows=visible('.fd-schedule .fd-appt-row')
  if(step==='staff-propose')await event(visible('.fd-schedule picker')+'[0]',1)
  if(step==='staff-accept'){await nap(160);if(!await ev(rows+'.length'))await event(visible('.fd-schedule picker')+'[0]',1)}
  await wait(rows+'.length===1');if(step==='confirm')await screenshot('ST26')
  await selectEl(rows+'[0]');await wait(visible('#staff-appointment')+'[0]');A.equal(await ev('document.querySelector("#staff-appointment .fd-visit-id").textContent'),id)
 }else{
  await click('预约');await click('我的预约');const rows=visible('.fd-appt-list .fd-appt-row');await wait(rows+'.length===1')
  if(step==='customer-propose')await screenshot('CU15');await selectEl(rows+'[0]');await wait(visible('#own-appointment')+'[0]')
 }
 const boundary=traffic.length
 if(step==='confirm'){await screenshot('ST27-pending');await click('确认预约');await wait(present('建议新时间'));await screenshot('ST27')}
 if(step.endsWith('-propose')){
  if(!staff)await screenshot('CU16')
  await click(staff?'建议新时间':'修改预约');const root=staff?'#staff-appointment':'#own-appointment'
  await event(visible(root+' .fd-reschedule-form picker[mode=date]')+'[0]',process.env.UI_APT_DAY)
  await event(visible(root+' .fd-reschedule-form picker[mode=time]')+'[0]',process.env.UI_APT_TIME)
  if(staff){const note=visible(root+' textarea[aria-label="改期原因（选填）"]')+'[0]';await ev(note+".value='经当面核对建议次日到店';"+note+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(70)}
  await screenshot(staff?'ST28':'CU17');await click(staff?'发送改期建议':'提交修改');await wait(present(staff?'撤回建议':'撤回申请'))
 }
 if(step.endsWith('-accept')){await click(staff?'同意改期':'接受新时间');await wait(present(staff?'建议新时间':'修改预约'))}
 if(step==='customer-cancel'){
  // Host adapter uses an actual browser dialog with explicit buttons. Do not auto-accept.
  await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.style.cssText='max-width:80%;border:1px solid #dacbb9;border-radius:14px;padding:20px;color:#34291f';d.setAttribute('aria-label','测试适配的微信确认框');const title=document.createElement('h3');title.textContent=opt.title;const body=document.createElement('p');body.textContent=opt.content;d.append(title,body);for(const [label,confirm] of [[opt.cancelText||'取消',false],[opt.confirmText||'确定',true]]){const b=document.createElement('button');b.textContent=label;b.style.cssText='min-width:88px;min-height:44px;margin:4px';b.onclick=()=>{d.close();d.remove();resolve({confirm,cancel:!confirm})};d.appendChild(b)}document.body.appendChild(d);d.showModal()})`)
  // First look / back never opens the host dialog and never submits. The secondary native dialog is retained.
  const domDialog='document.querySelector("dialog[open]")'
  const nativeClick=async(label)=>{const q='[...document.querySelectorAll("dialog[open] button")].find(b=>b.textContent==='+JSON.stringify(label)+')';await selectEl(q)}
  await click('取消预约');await wait(present('再想想'));A.ok(!await ev(domDialog));await screenshot('CU18');await click('再想想');A.equal(traffic.slice(boundary).filter(x=>x[0]==='POST').length,0)
  await click('取消预约');await click('确认取消');await wait(domDialog);await screenshot('CU18-dialog-adapter');await nativeClick('再想想');A.equal(traffic.slice(boundary).filter(x=>x[0]==='POST').length,0)
  await click('确认取消');await wait(domDialog);await nativeClick('确认取消');await wait('document.querySelector("#own-appointment")?.innerText.includes("已取消")')

 }
 A.equal(traffic.slice(boundary).filter(x=>x[0]==='POST'&&x[1].includes('/appointments/'+id+'/')&&x[2]>=200&&x[2]<300).length,1,step+' should cause one intended write')
 if(output)fs.writeFileSync(path.join(output,'appointment-'+step+'.json'),JSON.stringify({scope:'source Vue + real local API; not WeChat. Staff phone redacted only in evidence; modal is host adapter.',shots,traffic},null,2))
}
