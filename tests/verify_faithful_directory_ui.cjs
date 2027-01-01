'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const mode=process.env.UI_APT_PHASE,vis=q=>'Array.from(document.querySelectorAll('+JSON.stringify(q)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const field=t=>vis('.fd-directory input[aria-label='+JSON.stringify(t)+']')+'[0]'
 const fill=async(t,val)=>{const el=field(t);await wait(el);await ev(el+'.value='+JSON.stringify(val)+';'+el+".dispatchEvent(new Event('input',{bubbles:true}))")}
 const frames=async k=>{for(const w of [320,375,430])await snap(k,w)}
 const changes=()=>traffic.filter(x=>x[0]==='POST'&&x[1].includes('/staff/customers'))
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('客户')
 const query='姓名、电话、微信或宠物名';await wait(present('查询本店顾客'))
 if(mode==='find'){
  await fill(query,'团团');await click('查询本店顾客');await wait(present('查看本店顾客：南窗顾客'));await wait(present('查看本店顾客：北窗顾客'));await frames('ST14')
  await click('按宠物');await click('查看本店宠物：团团 · 南窗顾客');await wait(has('中华田园'));A.ok(!await ev(has('金毛')));await frames('ST16')
  await click('查看关联顾客 · 南窗顾客');await wait(has('¥58.00'));await wait(has('尚未绑定顾客微信'));await frames('ST15')
  A.ok(!await ev(has('13700001871')));await click('查看本店联系方式');await wait(has('13700001871'));await click('收起联系方式')
  await click('寄养入住');await wait(present('查同次到店预约'));A.ok(!await ev(present('为所选宠物办理现场寄养')));await click('返回客户上一级');await wait(present('会员开单'))
  await click('会员开单');await wait(vis('.quick-service .fd-q-customer-locked')+'.some(e=>e.innerText.includes("顾客 · 南窗顾客"))')
  await wait(vis('.quick-service .fd-q-pet-grid button')+'.some(e=>e.innerText.includes("团团"))');A.ok(!await ev(has('北窗顾客')))
  await click('更换顾客');await wait('Array.from(document.querySelectorAll(".quick-service picker")).some(e=>e.getClientRects().length&&e.innerText.includes("南窗顾客"))')
  await click('保留此顾客');await wait(vis('.quick-service .fd-q-customer-locked')+'.some(e=>e.innerText.includes("南窗顾客"))');
  A.equal(changes().length,0);A.ok(!traffic.some(x=>x[0]==='POST'&&(x[1].includes('/quick-orders')||x[1].endsWith('/staff/service-orders'))))
 }else if(mode==='create'){
  await click('新增顾客');await wait(field('顾客称呼'));await click('保存顾客');await wait(has('至少提供一种本店联系方式'));A.equal(changes().length,0)
  await fill('顾客称呼','窗边小店新客');await fill('微信号','qa_store_verified_contact');await wait('!'+has('至少提供一种本店联系方式。'));await frames('ST17');await click('保存顾客');await wait(present('查看本店联系方式'))
  await wait(has('窗边小店新客'));await wait(has('尚未绑定顾客微信'));await wait(has('暂无本店宠物'));await frames('ST18')
  A.equal(changes().filter(r=>r[1].endsWith('/staff/customers')&&r[2]===201).length,1)
  await click('新增宠物');await fill('宠物昵称','团团');await click('保存宠物');await wait(has('请填写宠物昵称与品种'));A.ok(!changes().some(r=>r[1].endsWith('/pets')))
  await fill('品种（不明确可填不详）','中华田园');await wait('!'+has('请填写宠物昵称与品种'));await click('保存宠物');await wait(present('新增宠物'))
  await click('新增宠物');await fill('宠物昵称','团团');await wait(has('本店已有同名宠物'));await frames('ST19-duplicate')
  await click('返回客户上一级');A.equal(changes().filter(r=>r[1].endsWith('/pets')).length,1)
  await click('新增宠物');A.equal(await ev(field('宠物昵称')+'.value'),'');await fill('宠物昵称','白雪');await fill('品种（不明确可填不详）','金毛');await frames('ST19');await click('保存宠物');await wait(present('新增宠物'))
  const pets=vis('.fd-directory .fd-menurow[aria-label^="查看宠物资料"]');await wait(pets+'.length===2');A.equal(changes().filter(r=>r[1].endsWith('/pets')&&r[2]===201).length,2)
 }else{
  const id=process.env.UI_DIR_ID;await fill(query,'窗边小店新客');await click('查询本店顾客');await click('查看本店顾客：窗边小店新客');await wait(has('白雪'));await wait(has('团团'));await wait(has('¥0.00'))
  await click('返回客户上一级');await wait(present('查询本店顾客'))
  await ev("window.holdReceipt='/staff/customers'");await fill(query,'北窗');await click('查询本店顾客');await wait('window.waitingReceipt===true')
  await fill(query,'完全不同的关键词');await ev("window.holdReceipt=''");await wait(present('查询本店顾客'));A.ok(!await ev(present('查看本店顾客：北窗顾客')))
  await click('查询本店顾客');await wait(has('本店没有与本次查询匹配的顾客'));await frames('ST14-empty');A.equal(changes().length,0)
 }
}
