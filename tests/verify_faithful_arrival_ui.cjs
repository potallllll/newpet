'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const phase=process.env.UI_APT_PHASE,id=process.env.UI_APT_ID,at=Date.parse(process.env.UI_APT_AT)
 const visible=s=>'Array.from(document.querySelectorAll('+JSON.stringify(s)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const images=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const writeCount=(from,suffix)=>traffic.slice(from).filter(x=>x[0]==='POST'&&x[1].endsWith('/appointments/'+id+'/'+suffix)&&x[2]>=200&&x[2]<300).length
 await ev("sessionStorage.actor='local-owner'");await click('微信一键登录');await click('我的');await click('进入门店工作台')
 // Only test evidence is redacted, not the staff product. No actual calls.
 await ev(`(()=>{const e=document.createElement('style');e.textContent='.fd-phone-action{color:transparent!important;position:relative}.fd-phone-action:before{position:absolute;inset:0;display:flex;align-items:center;color:#645347;background:white;content:"测试联系电话 · 截图已遮盖"}';document.head.appendChild(e)})()`)
 if(phase==='today-confirm'){await click('查看详情');await wait('document.querySelector("#staff-appointment .fd-visit-id")?.textContent==='+JSON.stringify(id)+'');await images('ST02');await click('确认预约');await wait(present('核实到店'));return}
 await click('业务');await click('预约管理');await click('今日时段')
 const rows=visible('.fd-schedule .fd-appt-row')
 // Locate by the recorded confirmed time and pet. If two appointment rows share
 // that time inspect the authorized detail IDs and return, never acting on an arbitrary row.
 await wait(rows+'.length>0');const n=await ev(rows+'.length');let found=false
 for(let i=0;i<n;i++){await ev(rows+'['+i+'].click()');await wait(visible('#staff-appointment')+'[0]');if(await ev('document.querySelector("#staff-appointment .fd-visit-id")?.textContent==='+JSON.stringify(id)+'')){found=true;break}await click('返回预约上一级');await wait(rows+'.length>0')}
 A.ok(found,'exact appointment');const boundary=traffic.length
 if(phase==='clock-only'){
  A.ok(Date.now()<at,'observed before real scheduled timestamp');A.ok(!await ev(present('标记未到店')));await images('ST30-before')
  const delay=at-Date.now();if(delay>0)await nap(delay+450);await wait(present('标记未到店'));await images('ST30-eligible')
  A.equal(traffic.slice(boundary).filter(x=>x[0]==='POST').length,0)
 }else if(phase==='no-show'||phase==='cancel'){
  const no=phase==='no-show',open=no?'标记未到店':'取消预约',submit=no?'确认标记未到店':'确认取消预约';await click(open);await click(no?'返回预约上一级':'再想想');A.equal(traffic.slice(boundary).filter(x=>x[0]==='POST').length,0)
  await click(open);const field=visible('textarea[aria-label="本次核实说明（选填）"]')+'[0]';await wait(field);await ev(field+".value='本次隔离联调已逐项核实';"+field+".dispatchEvent(new Event('input',{bubbles:true}))");await images(no?'ST30':'ST29')
  // Reproduce the platform's asynchronous confirm/cancel contract with actual human-clickable test controls.
  await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.title;for(const [caption,confirm] of [['继续核对',false],['确认登记',true]]){const b=document.createElement('button');b.textContent=caption;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
  await click(submit);await click('继续核对');A.equal(traffic.slice(boundary).filter(x=>x[0]==='POST').length,0)
  await click(submit);await click('确认登记');await wait('document.querySelector("#staff-appointment")?.innerText.includes("已取消")')
  A.equal(writeCount(boundary,no?'mark-no-show':'cancel'),1)
 }else{
  await click('核实到店');const q=visible('#staff-appointment .fd-review-submit')+'[0]';await wait(q);A.equal(await ev(q+'.disabled'),true);await images('ST31')
  await click('已逐宠核对，确实到店');A.equal(await ev(q+'.disabled'),false)
  if(phase==='arrival-back'){await click('返回预约上一级');A.equal(writeCount(boundary,'convert'),0);await click('核实到店');A.equal(await ev(q+'.disabled'),true)}
  else{await images('ST31-checked');await click('从原预约开单');await wait(visible('#staff-service')+'[0]');A.equal(writeCount(boundary,'convert'),1)}
 }
 if(output)fs.writeFileSync(path.join(output,'arrival-'+phase+'.json'),JSON.stringify({scope:'source Vue, real wall time and local API; original phone masked in evidence only; not WeChat native',shots,traffic},null,2))
}
