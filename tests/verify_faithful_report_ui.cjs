'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,nap}){
 const phase=process.env.UI_APT_PHASE,paid=process.env.UI_PAID,unpaid=process.env.UI_DUE,waived=process.env.UI_WAIVED,target=process.env.UI_RECEIVER
 const actor=phase==='store'?'owner':phase==='received'||phase==='removed-live'?'join-2':'join'
 const vis=q=>'Array.from(document.querySelectorAll('+JSON.stringify(q)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const fill=async(q,val)=>{const t=vis(q)+'[0]';await wait(t);await ev(t+'.value='+JSON.stringify(val)+';'+t+".dispatchEvent(new Event('input',{bubbles:true}))")}
 const has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const frames=async(n,focus)=>{for(const w of [320,375,430])await snap(n,w,focus)}
 const mut=()=>traffic.filter(r=>['POST','PATCH','PUT'].includes(r[0])&&!r[1].includes('/auth/'))
 await ev("sessionStorage.actor='local-"+actor+"'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('我的')
 if(phase==='store'){
  await click('老板管理');await click('经营统计');await wait(has('净消费'));await wait(has('¥23.40'));await frames('ST98')
  A.ok(!await ev(present('员工管理')));await click('筛选条件');await fill('.fd-report-filters input[aria-label="或输入历史员工编号"]','9x3');const bad=traffic.length;await click('查询');await wait(has('请核对员工编号'));A.equal(traffic.slice(bad).length,0);
  await fill('.fd-report-filters input[aria-label="或输入历史员工编号"]','9007199254740993');A.equal(await ev(vis('.fd-report-filters input[aria-label="或输入历史员工编号"]')+'[0].value'),'9007199254740993');await click('查询');await wait(vis('.fd-performance .np-feedback')+'[0]');A.ok(traffic.some(r=>r[1].endsWith('/owner/performance')&&r[2]===404));
  await fill('.fd-report-filters input[aria-label="或输入历史员工编号"]',target);await click('查询');await wait(has('¥23.40'));A.equal(mut().length,0)
  await click('返回老板管理上一级');await wait(present('员工管理'));return
 }
 A.ok(!await ev(present('老板管理')));await click('我的业绩');await wait(has('净消费'))
 if(phase==='departed'){await wait(has('¥0.00'));A.ok(!await ev(has('¥23.40')))}else await wait(has('¥23.40'))
 if(phase==='removed-live'){
  const sync=process.env.UI_REPORT_SYNC;await wait(present('查看本店订单'));fs.writeFileSync(path.join(sync,'at-report'),'ready')
  for(let i=0;i<450&&!fs.existsSync(path.join(sync,'removed'));i++)await nap(80)
  A.ok(fs.existsSync(path.join(sync,'removed')));const before=traffic.length
  await click('查看本店订单');await wait(present('返回顾客端'));await wait('!('+vis('.staff-nav')+'.length)')
  A.equal(await ev(vis('.fd-counter-order,.fd-performance')+'.length'),0)
  A.ok(traffic.slice(before).some(r=>r[0]==='GET'&&r[1].endsWith('/staff/orders')&&r[2]===401))
  await frames('ST85-after-employment-removal');await click('返回顾客端');await wait(present('微信一键登录'));await click('微信一键登录');await click('我的');await wait(present('我的宠物'));A.equal(await ev('Boolean('+present('进入门店工作台')+')'),false)
  return
 }
 if(phase==='move'){
  await frames('ST85');const start=traffic.length
  await ev("window.holdReceipt='/staff/orders'");await click('查看本店订单');await wait('window.waitingReceipt===true')
  await click('返回我的业绩');await wait(has('按原单归属统计'));await ev("window.holdReceipt=''");await wait('!window.waitingReceipt');await wait(present('本人归属订单'));A.equal(await ev(vis('.fd-counter-order')+'.length'),0)

  await click('查看本店订单');await wait(present('返回我的业绩'));await wait(has('订单与收银'));await wait(vis('.fd-counter-order')+'.length>=3')
  A.ok(traffic.slice(start).some(r=>r[0]==='GET'&&r[1].includes('/staff/orders')&&r[2]===200));A.ok(!traffic.slice(start).some(r=>r[1].includes('/owner/performance')))
  await click('返回我的业绩');await wait(present('本人归属订单'));await wait(has('净消费'));await wait(has('23.40'));A.equal(await ev(vis('.fd-counter-order')+'.length'),0);A.equal(mut().length,0)
 }
 await click('本人归属订单');await wait(has('已限定本人'));await click('已结算')
 if(phase==='departed'){await wait(has('没有此状态'));A.ok(!await ev(present('查看本人原单 '+paid)));return}
 await wait(present('查看本人原单 '+paid))
 if(phase==='received'){A.ok(!await ev(present('查看本人原单 '+unpaid)));A.equal(mut().length,0);return}
 await click('待结算');await wait(present('查看本人原单 '+unpaid));A.ok(!await ev(present('查看本人原单 '+paid)));await frames('ST86-due')
 await click('免单');await wait(present('查看本人原单 '+waived));A.ok(!await ev(present('查看本人原单 '+unpaid)));await frames('ST86-waived')
 await click('已结算');await wait(present('查看本人原单 '+paid));await frames('ST86')
 await click('查看本人原单 '+paid);await wait(has('商品原单 '+paid));await click('更正业绩归属');await wait(has('只能把当前归属自己的订单'));A.ok(!await ev(present('打开原单收款／免单')))
 await click('保存归属');await wait(has('请核对员工编号'));A.equal(mut().length,0)
 await fill('.fd-attribution input[aria-label="目标员工编号"]',target);await fill('.fd-attribution textarea','核对原业绩归属');await click('取消');A.equal(mut().length,0)
 await click('更正业绩归属');await fill('.fd-attribution input[aria-label="目标员工编号"]',target);await fill('.fd-attribution textarea','核对原业绩归属');await frames('ST87','.fd-attribution')
 await click('保存归属');await wait(has('本次更正已记录'));await wait('!'+present('更正业绩归属'));await frames('ST87-readonly','.fd-attribution')
 await click('返回归属原单');await click('返回本人归属订单');await wait(has('当前已核对的记录中没有此状态'));A.ok(!await ev(present('查看本人原单 '+paid)));
 const writes=mut();A.equal(writes.length,1);A.ok(writes[0][1].endsWith('/staff/orders/'+paid+'/performance-attribution')&&writes[0][2]===200)
}
