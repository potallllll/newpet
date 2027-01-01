'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap,visit}){
 const live=async(actor)=>{await ev("localStorage.clear();sessionStorage.clear();sessionStorage.actor="+JSON.stringify('local-'+actor));await visit('/pages/index/index');await wait(present('微信一键登录'));await click('微信一键登录')}
 const visible=sel=>'[...document.querySelectorAll('+JSON.stringify(sel)+')].find(e=>e.getClientRects().length&&e.getBoundingClientRect().height>0)'
 const selClick=async sel=>{const selector=visible(sel);await wait(selector);await ev(selector+'.click()');await nap(130)}
 const textAt=async sel=>await ev(visible(sel)+'.innerText')
 const widths=[320,375,430],capture=async id=>{for(const width of widths)await snap(id,width)}
 await live('customer');await wait(visible('.fd-service-card'));A.ok((await textAt('.fd-service-card')).includes('K1 豆豆'));await capture('CU01')
 const count=await ev('document.querySelectorAll(".fd-service-card").length');A.ok(count>0&&count<=3)
 await selClick('.fd-card-actions .fd-card-button');await wait(visible('#own-service'));await capture('CU-service-detail');await selClick('.fd-navtitle .fd-back')
 await click('预约');await wait(visible('.fd-pet-tile'));const change=async(sel,value)=>{const key=visible(sel);await wait(key);await ev(key+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))');await nap(150)}
 // Native widgets don't exist in the DOM bridge. Dispatch their documented change shapes, not calls to Vue methods.
 await change('checkbox-group.fd-pets',['910001']);await wait(visible('.fd-picked'));await change('.fd-book-service picker.np-picker',0)
 const next=new Date(Date.now()+3*86400000).toISOString().slice(0,10);await change('picker[mode=date]',next);await change('picker[mode=time]','10:30');await capture('CU14');await snap('CU14-bottom',375,'#newpet-booking-form button.np-primary')
 await click('我的');await wait(visible('.fd-wallet-summary'));await capture('CU35')
 await click('我的宠物');await wait(present('查看宠物档案：K1 豆豆'));await capture('CU-pets');await selClick('.fd-back')
 await click('我的订单');await wait(visible('.fd-navtitle'));await capture('CU-orders')
 await live('join');await wait(visible('.np-inbox'));await click('我的');await click('进入门店工作台');await wait(visible('.fd-work-head'));await wait(visible('.fd-group-title'));A.ok((await textAt('.fd-work-head')).includes('店员'));await capture('ST01')
 await click('我的');await wait(visible('.fd-menurow'));A.equal(await ev('Boolean('+present('老板管理')+')'),false);await capture('ST05')
 await live('owner');await wait(visible('.np-inbox'));await click('我的');await click('进入门店工作台');await wait(visible('.fd-work-head'));await click('我的');await selClick('.fd-menurow:last-child .np-i-brief');await wait(visible('.fd-owner-list'));await capture('ST88')
 const writes=traffic.filter(x=>x[0]==='POST'&&/\/(appointments|viewed|staff-invitations)$/.test(x[1]));A.deepEqual(writes,[])
 if(output)fs.writeFileSync(path.join(output,'faithful-layout-receipt.json'),JSON.stringify({native_wechat:false,source:'real Vue via Chromium; real isolated HTTP; native widget event bridge; no real phone claim',shots,traffic},null,2))
 console.log('PASS faithful three-width responsive views; real backend records and role separation; not native handset/WeChat proof.')
}
