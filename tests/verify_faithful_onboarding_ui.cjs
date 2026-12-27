// Two isolated preverified test identities. No customer credentials in artifacts; all server writes explicit.
'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const joining=process.env.UI_ENTRY_MODE==='join', name=joining?'customer':'join'
 const capture=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const set=async(label,value)=>{const el='[...document.querySelectorAll("input")].find(e=>e.getClientRects().length&&e.getAttribute("aria-label")==='+JSON.stringify(label)+')';await wait(el);await ev(el+'.value='+JSON.stringify(value)+';'+el+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(100)}
 await ev("sessionStorage.actor="+JSON.stringify('local-'+name));await click('微信一键登录');await click('我的');await click('加入或开设门店')
 await wait(present('受邀加入'));await wait(present('查看邀请'));A.equal(await ev('Boolean('+present('创建门店')+')'),false)
 if(joining){
  await capture('ST11-input')
  // Forged/nonexistent code is not a read entitlement, must not create membership or enable acceptance.
  const invalid='x'.repeat(43);await set('填写入职邀请码',invalid);await click('查看邀请');await wait('document.querySelector(".fd-entry [role=alert]")')
  A.equal(await ev('Boolean('+present('确认加入')+')'),false);await capture('ST11-unavailable')
  // Never capture the unmasked test code or full phone, even though the account is synthetic.
  await set('填写入职邀请码',process.env.UI_TEST_INVITE);await click('查看邀请');await wait(present('确认加入'));await wait('document.querySelector(".fd-invite-review")')
  const review=await ev('document.querySelector(".fd-invite-review").innerText')
  A.ok(review.includes('NewPet K1')&&review.includes('截止时间')&&review.includes('****'));A.equal(/\b1\d{10}\b/.test(review),false)
  A.equal(await ev('[...document.querySelectorAll("input[aria-label=填写入职邀请码]")].some(e=>e.getClientRects().length>0)'),false)
  await capture('ST11');A.equal(traffic.filter(r=>r[1].endsWith('/staff-invitations/accept')).length,0)
  await set('填写本人称呼','云端入职复验');await click('确认加入')
 }else{
  await click('开设门店');await wait(present('创建门店'))
  await set('门店名称','云端核验宠物店');await set('门店地址','隔离测试地址');await capture('ST12')
  A.equal(traffic.filter(r=>r[1].endsWith('/owner/store')).length,0);await click('创建门店')
 }
 await wait('document.querySelector(".fd-entry-status")');A.ok((await ev('document.body.innerText')).includes('已有有效门店身份'))
 await capture(joining?'ST11-joined':'ST12-created')
 await click('返回顾客端');await click('我的');await wait(present('进入门店工作台'));await click('进入门店工作台');await wait(present('我的'));await click('我的')
 A.equal(await ev('Boolean('+present('老板管理')+')'),!joining)
 const goal=joining?'/staff-invitations/accept':'/owner/store'
 A.equal(traffic.filter(r=>r[0]==='POST'&&r[1].endsWith(goal)&&r[2]>=200&&r[2]<300).length,1)
 if(output)fs.writeFileSync(path.join(output,'onboarding-'+name+'.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,shots,traffic},null,2))
}
