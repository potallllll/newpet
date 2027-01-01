'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const staff=process.env.UI_INBOX_ROLE==='staff',name=staff?'owner':'customer',id=process.env.UI_INBOX_ID
 const mobile=async(s)=>{for(const w of [320,375,430])await snap(s,w)}
 const body=()=>ev('document.body.innerText'),vis=sel=>'[...document.querySelectorAll('+JSON.stringify(sel)+')].filter(e=>e.getClientRects().length && e.getBoundingClientRect().width>0)'
 await ev("sessionStorage.actor="+JSON.stringify('local-'+name));await click('微信一键登录')
 if(staff){
  await click('我的');await click('进入门店工作台');await click('我的');await click('站内消息')
  await wait(vis('.fd-message-row')+'.length>0');await mobile('ST08')
  const ix=traffic.length;A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].includes('/messages/')&&x[1].endsWith('/read')).length,0)
  const el=vis('.fd-message-row')+'.find(e=>e.textContent.includes("预约"))';await wait(el);await ev(el+'.click()')
  await wait(vis('#staff-appointment')+'[0]');await wait('document.querySelector("#staff-appointment").innerText.includes("K1")')
  for(let t=0;t<70&&!traffic.some(x=>x[1].endsWith('/messages/'+id+'/read'));t++)await nap(60)
  const opened=traffic.slice(ix).findIndex(x=>x[0]==='GET'&&x[1].endsWith('/staff/appointments/'+process.env.UI_APPOINTMENT)&&x[2]===200),marked=traffic.slice(ix).findIndex(x=>x[0]==='POST'&&x[1].endsWith('/messages/'+id+'/read')&&x[2]===200)
  A.ok(opened>=0&&marked>opened,'validated original appointment must be opened before marking read')
 }else{
  await click('我的');await click('我的钱包');await wait(vis('.fd-wallet-balance .fd-money')+'[0]');A.ok((await body()).includes(process.env.UI_WALLET_AMOUNT));await mobile('CU44')
  await click('查看余额明细');await wait(vis('.fd-wallet-record')+'.length>0')
  A.ok((await body()).includes('+¥81.50')&&(await body()).includes('+¥76.50')&&(await body()).includes('+¥5.00'));await mobile('CU45')
  await click('返回上一级');await click('我的优惠券');await wait(present('可使用'));await mobile('CU46')
  await click('返回上一级');await wait(vis('.fd-wallet-balance')+'[0]');await click('返回上一级');await click('消息')
  await wait(vis('.fd-message-row')+'.some(e=>e.textContent.includes("充值完成"))');await mobile('CU12')
  A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].includes('/messages/')&&x[1].endsWith('/read')).length,0)
  const msg=vis('.fd-message-row')+'.find(e=>e.textContent.includes("充值完成"))';await ev(msg+'.click()')
  await wait(vis('.fd-message-detail')+'.some(e=>e.textContent.includes("已读"))');A.ok((await body()).includes('81.50'));await mobile('CU13')
  await click('返回上一级');await wait(vis('.fd-message-row')+'.some(e=>e.textContent.includes("充值完成")&&e.textContent.includes("已读"))')
 }
 A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/messages/'+id+'/read')&&x[2]===200).length,1)
 A.equal(traffic.filter(x=>x[0]!=='GET'&&/\/(recharges|payments|checkout)$/.test(x[1])).length,0)
 if(output)fs.writeFileSync(path.join(output,'wallet-inbox-'+name+'.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,shots,traffic},null,2))
}
