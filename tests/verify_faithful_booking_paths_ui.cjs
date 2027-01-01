'use strict'
const A=require('node:assert/strict')
module.exports=async function(h){const{ev,wait,click,present,snap,traffic,nap}=h,{v,H,fill,change}=require('./fidelity-pointer-fields.cjs')(h),phase=process.env.UI_APT_PHASE,id=process.env.UI_APT_ID
 const emp=phase.startsWith('staff'),pet=process.env.UI_EXTRA_PET,book=process.env.UI_BOOK_DAY,end=process.env.UI_END_DAY,alt=process.env.UI_NEW_DAY,altEnd=process.env.UI_NEW_END
 const frames=async n=>{if(emp)await ev('(()=>{if(document.getElementById("qa-booking-phone-mask"))return;const s=document.createElement("style");s.id="qa-booking-phone-mask";s.textContent=".fd-phone-action{color:transparent!important}";document.head.append(s)})()');for(const w of [320,375,430])await snap(n+(process.env.UI_EVIDENCE_CASE?'-'+process.env.UI_EVIDENCE_CASE:''),w)}
 const lose=async(expr)=>ev('(()=>{const old=window.uni.request;window.uni.request=async x=>{const r=await old(x);if('+expr+'){window.uni.request=old;throw Error("lost already-real response in isolated fixture")};return r}})()')
 const day=(el,i,d,t)=>Promise.resolve().then(()=>change(v(el+' picker[mode=date]')+'['+i+']',d)).then(()=>change(v(el+' picker[mode=time]')+'['+i+']',t))
 const rows=v(emp?'.fd-schedule .fd-appt-row':'.fd-appt-list .fd-appt-row')
 await ev("sessionStorage.actor='local-"+(emp?'join':'customer')+"'");await click('微信一键登录')
 if(phase==='create'){
  await click('预约');await click('寄养');await change(v('checkbox-group.fd-pets')+'[0]',['910001',pet]);await day('#newpet-booking-form',0,book,'10:20');await day('#newpet-booking-form',1,end,'12:20')
  await lose('x.method==="POST"&&new URL(x.url).pathname.endsWith("/appointments")&&r.statusCode===201');await click('提交给门店确认');await wait(present('查看本店预约核对'));await frames('CU14-booking-unconfirmed')
  await click('查看本店预约核对');await wait(present('按原申请重试'));await lose('x.method==="GET"&&/\\/appointments\\/\\d+$/.test(new URL(x.url).pathname)&&r.statusCode===200')
  await click('按原申请重试');await wait(present('重新查看这笔预约'));await frames('CU14-detail-pending');await click('重新查看这笔预约');await wait(present('查看预约详情'));await click('查看预约详情');await wait(H('果冻'));await click('查看最新状态')
  A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/appointments')&&x[2]===201).length,2);return
 }
 if(emp){
  await click('我的');await click('进入门店工作台');await click('业务');await click('预约管理')
  const pk=v('.fd-schedule picker');await change(pk+'[1]',3);await change(pk+'[2]',book);await click('清除日期');await click('刷新预约')
  if(phase==='staff-propose'||phase==='staff-withdraw')await change(pk+'[0]',1)
  await nap(380);if(!await ev(rows+'.length')){await change(pk+'[0]',1);await nap(300)}
  await wait(rows+'.length===1');await click('打开本次实际寄养预约',rows+'[0]');await wait('document.querySelector("#staff-appointment .fd-visit-id")?.textContent==='+JSON.stringify(id))
 }else{
  await click('预约');await click('我的预约');if(phase==='list'){await wait(rows+'.length===20');await click('更多预约');await wait(rows+'.length===22');await frames('CU15-paged');return}
  await wait(rows+'.length===1');await click('打开本人实际寄养预约',rows+'[0]');await wait(v('#own-appointment')+'[0]')
 }
 if(phase.endsWith('-propose')){
  await click(emp?'建议新时间':'修改预约');const form=(emp?'#staff-appointment':'#own-appointment')+' .fd-reschedule-form'
  await day(form,0,alt,'10:20');await day(form,1,altEnd,'12:20')
  if(!emp){const chk=v(form+' checkbox-group');await change(chk+'[0]',['yes']);await change(chk+'[1]',[]);await click('提交修改');await wait(H('请选择宠物'));await change(chk+'[1]',[pet])}
  await frames(emp?'ST28-boarding-days':'CU17-boarding-pet');await click(emp?'发送改期建议':'提交修改');await wait(present(emp?'撤回建议':'撤回申请'))
 }else if(phase==='staff-reject'){
  await click('添加说明（选填）');await fill('说明（选填）','本次门店无法接待，已核实');await click('拒绝预约');await wait(H('本次门店无法接待，已核实'));A.equal(traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/appointments/'+id+'/reject')&&t[2]===200).length,1)
 }else{
  const label=phase==='customer-withdraw'?'撤回申请':phase==='customer-decline'?'保留原预约':phase==='staff-withdraw'?'撤回建议':'拒绝改期';await click(label);await wait(present(emp?'建议新时间':'修改预约'))
 }
}
