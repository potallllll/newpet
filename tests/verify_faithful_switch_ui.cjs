'use strict'
// Actual responses may be held (not replaced) to exercise a repeatable slow device/network.
// Tokens stay in this disposable browser, never returned to Node, logs or screenshots.
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic,visit}){
 const actor=process.env.UI_APT_PHASE;A.ok(['owner','join'].includes(actor))
 const mark=(aud,key)=>ev("sessionStorage["+JSON.stringify(key)+"]=localStorage.getItem('newpet:"+aud+":token');void 0")
 const previous=(aud,key)=>ev("(async()=>{const x=JSON.parse(sessionStorage["+JSON.stringify(key)+"]);if(!x)throw Error('missing fixture session');return (await fetch('/api/v1/auth/session',{headers:{'X-Miniapp-Client':'"+aud+"',Authorization:'Bearer '+x}})).status})()")
 const active=aud=>ev("(async()=>{const x=JSON.parse(localStorage.getItem('newpet:"+aud+":token'));const r=await fetch('/api/v1/auth/session',{headers:{'X-Miniapp-Client':'"+aud+"',Authorization:'Bearer '+x}});const d=await r.json();return r.ok?d.data?.platform_user_id:null})()")
 const cleared=aud=>ev("localStorage.getItem('newpet:"+aud+":token')===null")
 const switches=()=>traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/auth/session/switch'))
 const frames=async (s,focus=false)=>{for(const w of [320,375,430])await snap(s,w,focus?'.fd-identity-switch':undefined)}
 const control="Array.from(document.querySelectorAll('.fd-identity-switch button')).find(b=>b.getClientRects().length)"
 await ev("sessionStorage.actor='local-"+actor+"';window.holdReceipt='/customer/pets'");await click('微信一键登录');await click('我的')
 await wait('window.waitingReceipt===true');await wait(control)
 A.ok(await ev(control+'.disabled'),'While a genuine private receipt is pending the control must not look actionable')
 A.match(await ev(control+'.textContent'),/正在.*核/);await ev(control+'.click()');A.equal(switches().length,0)
 if(actor==='owner')await frames('CU35-identity-loading',true)
 const subject=await active('customer');A.ok(subject);await mark('customer','testOldCU')
 await ev("window.holdReceipt=''");await wait(present('进入门店工作台'))
 // No verified coordinate means no automatic store. Persist the actual logged-in viewer's
 // explicit selection using the public directory and the real visible chooser, not storage.
 await click('首页');await click('切换门店')
 const fixtureName=await ev("(async()=>{const r=await fetch('/api/v1/stores/910001');if(!r.ok)throw Error('fixture store missing');return (await r.json()).data?.store_name})()")
 A.ok(typeof fixtureName==='string'&&fixtureName.trim());await click('选择门店：'+fixtureName);await wait(present('查看本店商品'))
 await click('我的');await wait(present('进入门店工作台'))
 if(actor==='join')await frames('CU35-employee-ready')
 await ev("window.holdReceipt='/auth/session/switch'")
 // Dispatch two immediate physical-control events, before Vue can paint its next disabled state.
 await ev('(()=>{const b='+present('进入门店工作台')+';b.click();b.click()})()');await wait('window.waitingReceipt===true')
 A.ok(await ev(control+'.disabled'));A.match(await ev(control+'.textContent'),/正在切换/);A.equal(switches().length,1)
 if(actor==='owner')await frames('CU35-switching',true)
 await ev("window.holdReceipt=''");await wait(present('刷新门店待办'));await click('我的')
 A.equal(await previous('customer','testOldCU'),401);A.ok(await cleared('customer'));A.equal(await active('staff'),subject)
 A.equal(Boolean(await ev(present('老板管理'))),actor==='owner')
 await mark('staff','testOldST');await click('返回顾客端');await wait(present('查看本店商品'))
 A.equal(await previous('staff','testOldST'),401);A.ok(await cleared('staff'));A.equal(await active('customer'),subject);A.equal(switches().length,2)
 await visit('/pages/index/index');await wait(present('查看本店商品'));await click('我的');await wait(present('进入门店工作台'));A.equal(switches().length,2)
 await click('退出登录');await wait(present('微信一键登录'));A.ok(await cleared('staff'));A.ok(await cleared('customer'))
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('我的');await wait(present('加入或开设门店'))
 A.ok(!(await ev('Boolean('+present('进入门店工作台')+')')));A.ok(await cleared('staff'));A.notEqual(await active('customer'),subject)
 if(actor==='owner')await frames('CU35-customer-only')
 await visit('/pages/index/index?to=workbench');await wait('document.body.innerText.includes("没有有效门店任职")')
 A.equal(switches().length,2);A.deepEqual(switches().map(r=>r[2]),[200,200]);await ev('delete sessionStorage.testOldCU;delete sessionStorage.testOldST;void 0')
}
