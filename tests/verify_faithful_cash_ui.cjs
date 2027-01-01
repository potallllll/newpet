'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const phase=process.env.UI_APT_PHASE,id=process.env.UI_CASH_ORDER,customer=phase.startsWith('customer-')
 const v=s=>'Array.from(document.querySelectorAll('+JSON.stringify(s)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const hit=async x=>{await wait(x);await ev(x+'.click()');await nap(190)}
 const fill=async(x,val)=>{await wait(x);await ev(x+'.value='+JSON.stringify(val)+';'+x+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(80)}
 const pick=async(x,val)=>{await wait(x);await ev(x+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(val)+'},bubbles:true}))');await nap(90)}
 const shots3=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const bodyHas=x=>'document.body.innerText.includes('+JSON.stringify(x)+')'
 const writes=n=>traffic.slice(n).filter(r=>['POST','PUT','PATCH','DELETE'].includes(r[0]))
 await ev("sessionStorage.actor="+JSON.stringify(customer?'local-customer':'local-join'));await click('微信一键登录')
 if(customer){
  await click('我的');const i=traffic.length;await click('我的订单')
  const order=v('.fd-own-order-row')+'.find(r=>r.innerText.includes("K1 豆豆"))';await wait(order)
  await click('商品');await wait(bodyHas('本店暂无此类订单'));await click('服务');await wait(order)
  if(phase==='customer-unpaid')await shots3('CU28');await hit(order);await wait(v('#own-bill')+'[0]')
  A.ok((await ev('document.querySelector("#own-bill").innerText')).includes('本店原单 · '+id))
  if(phase==='customer-paid'){await wait(bodyHas('实收 ¥67.25'));await shots3('CU29-paid')}else{await wait(bodyHas('实收 ¥0.00'));await shots3('CU29')}
  A.equal(writes(i).length,0)
 }else{
  await click('我的');await click('进入门店工作台');await click('业务');await click('订单与收银')
  // Held bills belong to the current store: search the exact original, switch released/open, use the legacy row itself.
  async function checkHoldCard(active){
   const card=v('.fd-hold-row')+'.find(e=>e.textContent.includes('+JSON.stringify('订单 '+id)+'))'
   await wait(card);await wait(card+'.querySelector(".fd-menu-name")?.textContent.includes("K1 豆豆")')
   const facts=await ev('(()=>{const row='+card+';return {align:getComputedStyle(row).textAlign,title:row.querySelector(".fd-menu-name")?.textContent,detail:row.innerText,amount:row.querySelector(".fd-hold-amount")?.textContent,decoration:!!row.querySelector(".np-glyph.np-i-bath")&&!!row.querySelector(".np-i-right.fd-chevron")}})()')
   A.equal(facts.align,'left');A.ok(facts.decoration);A.ok(facts.title.includes('洗护'));A.ok(facts.detail.includes(active?'挂单中':'已解除挂单'));A.match(facts.amount,/应收 ¥67\.25/);A.ok(!facts.detail.includes('按门店原单核对'))
   for(const w of [320,375,430])await snap('ST55-held-card-'+(active?'open':'released'),w,'.fd-hold-row')
   return card
  }
  if(phase==='released-list'){
   const seen=traffic.length;await click('挂单');await wait(bodyHas('暂无记录'))
   await click('查询与筛选');const filter=v('.fd-records-surface picker')+'.find(e=>["未解除","已解除"].includes(e.textContent.trim()))'
   await pick(filter,1);await wait(v('.fd-hold-row')+'.length===1');await click('收起筛选');const card=await checkHoldCard(false)
   await click('从已解除历史卡打开原账',card);await wait(present('办理挂单'));await click('返回原单上一级');await wait(card);await wait(card+'.innerText.includes("已解除挂单")');A.equal(writes(seen).length,0)
   return
  }
  if(phase==='contact'){
   await click('挂单');await click('查询与筛选')
   const search=v('.fd-records-surface input[aria-label="手机号、微信、宠物昵称或订单号"]')+'[0]',filter=()=>v('.fd-records-surface picker')+'.find(e=>["未解除","已解除"].includes(e.textContent.trim()))'
   await fill(search,id);await pick(filter(),1);await wait(bodyHas('暂无记录'));await pick(filter(),0)
   const old=v('.fd-records-surface button')+'.find(e=>e.textContent.includes("订单 '+id+'")&&e.textContent.includes("应收"))'
   await wait(old);await click('查询');await wait(old);await shots3('ST55-held-search-open');await click('收起筛选');await checkHoldCard(true)
   // Delayed real order GET after returning to business directory cannot publish an obsolete inline bill.
   await ev('window.holdReceipt='+JSON.stringify('/staff/orders/'+id));await click('暂缓读取这条原挂单',old);await wait('window.waitingReceipt===true')
   await click('返回业务目录');await ev("window.holdReceipt=''");await wait('!window.waitingReceipt');A.equal(await ev(v('#staff-settlement')+'.length'),0)
   await click('订单与收银');await click('挂单');await wait(old);await click('打开精确原挂单行',old);await wait(present('核对挂单跟进'))
   await click('返回原单上一级');await wait(old);await click('从原挂单再次进入同一结算',old);await wait(present('核对挂单跟进'))
  }
  const row=v('.fd-counter-order')+'.find(b=>b.innerText.includes("原单 '+id+' ·"))';if(phase!=='contact')await wait(row)
  if(phase==='price'){A.equal(await ev(v('.staff-nav')+'.length'),0);A.equal(await ev(v('.fd-work-head')+'.length'),0);await click('已结清');await wait(bodyHas('本店暂无此状态原单'));await click('待结算');await wait(row);await shots3('ST55')}if(phase!=='contact')await hit(row);await wait(v('#staff-settlement .fd-navtitle')+'[0]');const i=traffic.length
  if(phase==='price'){
   await shots3('ST56');await click('查看本次服务');await wait(present('更正普通说明'));await click('返回服务上一级');await wait(present('调整应收'));A.equal(writes(i).length,0);await click('调整应收');const amt=v('input[aria-label="新的整单或本批应收"]')+'[0]',reason=v('textarea[placeholder="改应收／挂单原因（选填）"]')+'[0]'
   await fill(amt,'10.005');await click('核对调前和调后');await wait(bodyHas('最多两位小数'));A.equal(writes(i).length,0)
   await fill(amt,'63.25');await fill(reason,'隔离测试调整') ;await shots3('ST58');await click('核对调前和调后');await wait(present('确认调整应收'));await click('返回原单上一级');A.equal(writes(i).length,0)
   await fill(amt,'67.25');await click('核对调前和调后');await wait(bodyHas('¥67.25'));await shots3('ST59');await click('确认调整应收');await wait(present('登记实收'))
  }else if(phase==='zero-adjust'){
   await click('调整应收');await fill(v('input[aria-label="新的整单或本批应收"]')+'[0]','0');await click('核对调前和调后');await shots3('ST59-zero');await click('确认调整应收');await wait(present('核对免单'))
  }else if(phase==='waive'){
   await click('核对免单');const yes=v('#staff-settlement button')+'.find(b=>b.innerText.trim()==="确认免单")';await wait(yes);A.equal(await ev(yes+'.disabled'),true);A.equal(writes(i).length,0)
   await fill(v('textarea[aria-label="免单原因（必填）"]')+'[0]','隔离验收线下明确免单');await shots3('ST57-waive');await click('确认免单');await wait(bodyHas('已免单'))
  }else if(phase==='hold'){
   await click('办理挂单');await fill(v('textarea[placeholder="改应收／挂单原因（选填）"]')+'[0]','顾客线下稍后处理');await shots3('ST60');await click('确认挂单');await wait(present('核对挂单跟进'))
  }else if(phase==='contact'||phase==='release'){
   await click('核对挂单跟进')
   if(phase==='contact'){await click('登记人工联系');await wait(bodyHas('请填写联系时间或沟通备注'));A.equal(writes(i).length,0);await fill(v('input[aria-label="沟通备注（仅本店）"]')+'[0]','按门店原单核对');A.ok(!await ev('document.body.innerText.includes("请填写联系时间或沟通备注")'));await pick(v('.fd-hold-contact picker[mode=date]')+'[0]',process.env.UI_CASH_DAY);await pick(v('.fd-hold-contact picker[mode=time]')+'[0]',process.env.UI_CASH_TIME);await shots3('ST61');await click('登记人工联系');await wait(present('核对挂单跟进'))}
   else{await click('解除挂单');await wait(present('办理挂单'))}
  }else{
   await click('登记实收');const box=v('.fd-cash-entry input[aria-label="填写本单实收"]')+'[0]',channel=v('.fd-cash-entry picker:not([mode])')+'[0]'
   await click('登记已收款 ¥67.25');await wait(bodyHas('请选择实际收款渠道'));await pick(channel,0);await fill(box,'65.00');await click('登记已收款 ¥67.25');await wait(bodyHas('实收合计与应收不一致'));A.equal(writes(i).length,0)
   await fill(box,'67.25');await pick(v('.fd-cash-entry picker[mode=date]')+'[0]',process.env.UI_CASH_DAY);await pick(v('.fd-cash-entry picker[mode=time]')+'[0]',process.env.UI_CASH_TIME);await shots3('ST57');await click('登记已收款 ¥67.25');await wait(bodyHas('已结算'))
  }
  const kinds={price:'receivable',hold:'hold',contact:'hold-contact',release:'release-hold',pay:'payments','zero-adjust':'receivable',waive:'waive'}
  A.equal(writes(i).filter(z=>z[1].includes('/orders/'+id+'/settlements/')&&z[1].endsWith('/'+kinds[phase])&&z[2]>=200&&z[2]<300).length,1)
  if(phase!=='pay')A.equal(writes(i).filter(z=>z[1].endsWith('/payments')).length,0)
 }
 if(output)fs.writeFileSync(path.join(output,'cash-'+phase+'.json'),JSON.stringify({scope:'source Vue + isolated true Spring/MySQL/Redis; only real local ledger entries, no external payment',shots,traffic},null,2))
}
