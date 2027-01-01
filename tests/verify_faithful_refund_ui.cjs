'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const phase=process.env.UI_APT_PHASE,oid=process.env.UI_ORIG
 const has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')',vis=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const field=t=>vis('.fd-refund-work input[aria-label='+JSON.stringify(t)+']')+'[0]'
 const fill=async(el,s)=>{await wait(el);await ev(el+'.value='+JSON.stringify(s)+';'+el+".dispatchEvent(new Event('input',{bubbles:true}))")}
 const frames=async(id,q)=>{for(const w of [320,375,430])await snap(id,w,q)}
 const setPicker=async(q,s)=>{const e=vis(q)+'[0]';await wait(e);await ev(e+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(s)+'},bubbles:true}))')}
 const stamp=async()=>{await fill(field('实际退款原因（店内核对用）'),'核对原渠道实际退款');await setPicker('.fd-refund-confirm picker[mode=date]',process.env.UI_DAY);await setPicker('.fd-refund-confirm picker[mode=time]',process.env.UI_MINUTE);await fill(field('实际发生秒数（0–59，留空为 00）'),'8')}
 const mutations=()=>traffic.filter(r=>['POST','PUT'].includes(r[0])&&(r[1].includes('/refund-requests')||r[1].endsWith('/refunds')))
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'))
 await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.title+' · '+opt.content;for(const [label,confirm] of [['返回核对',false],['核实后明确登记',true]]){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
 if(phase==='recharge'){
  await click('客户');await click('查看本店顾客：'+process.env.UI_CUSTOMER_NAME);await click('顾客钱包与充值记录');await click('充值记录');await click('查看原充值 '+process.env.UI_RECHARGE)
  await click('核对这笔原充值的退款');await wait(has('原实收本金'));A.ok(!await ev(present('查看原充值 '+process.env.UI_RECHARGE)));await wait(has('¥100.00'))
  const p=field('本次退还本金（元）');await fill(p,'100.01');await click('核对并登记本笔充值退款');await wait(has('超过本笔可退本金'));A.equal(mutations().length,0)
  await fill(p,'20');await stamp();await frames('ST23');await click('核对并登记本笔充值退款');await click('返回核对');A.equal(mutations().length,0)
  await click('核对并登记本笔充值退款');await click('核实后明确登记');await wait(has('已核实充值退款回执'));await wait(has('收回赠送 ¥2.00'));await frames('ST23-receipt','.fd-refund-result');A.equal(mutations().filter(r=>r[1].endsWith('/refunds')&&r[2]===201).length,1)
  await click('关闭核对页');await wait(has('原充值详情'));await click('返回钱包上一级');await click('返回钱包上一级');await wait(present('登记充值'));await wait('document.querySelector(".fd-wallet-overview .fd-wallet-sum")?.innerText==="¥88.00"');await click('返回');await wait('document.querySelector(".fd-directory-profile .fd-money")?.innerText==="¥88.00"');return
 }
 await click('业务');await click('商品处理');await click('商品需求 · 待处理与待付款');const h=vis('.fd-product-tabs button')+'.find(e=>e.innerText.startsWith("历史记录"))';await wait(h);await ev(h+'.click()')
 const target=vis('.fd-product-queue-row')+'.find(e=>Array.from(e.querySelectorAll("text")).some(t=>t.textContent==="原单 '+oid+'")).querySelector("button")';await wait(target);await ev(target+'.click()');await click('打开原单收款／免单');await wait(present('返回原单上一级'))
 if(phase==='default-closed'){A.ok(!await ev(present('核对本批原路退款')));A.equal(traffic.filter(r=>r[1].includes('/refund-summary')||r[1].includes('/refund-requests')).length,0);return}
 await click('核对本批原路退款');await wait(has('本批合计还可退'));await wait(has('¥20.00'));A.ok(!await ev(present('核对业绩归属')))
 const amount=label=>vis('.fd-actual-channel')+'.find(e=>e.querySelector(".fd-menu-name").textContent==='+JSON.stringify(label)+').querySelector("input")'
 await click('填入各原渠道可退金额');A.equal(await ev(amount('现金')+'.value'),'12.00');A.equal(await ev(amount('微信')+'.value'),'8.00')
 await fill(amount('现金'),'12.01');await click('创建退款草稿');await wait(has('退款超过本批本渠道余额'));A.equal(mutations().length,0)
 await fill(amount('现金'),'5');await fill(amount('微信'),'1');await frames('ST62');await click('创建退款草稿');await wait(present('继续核对本次退款'));await wait(has('¥6.00'));await frames('ST64')
 if(phase==='close'){
  await click('关闭草稿，不退款');await click('返回核对');A.equal(mutations().length,1);await click('关闭草稿，不退款');await click('核实后明确登记');await wait(present('创建退款草稿'));A.equal(mutations().filter(r=>r[1].endsWith('/close')&&r[2]===200).length,1);return
 }
 await click('修改草稿分配');await fill(amount('现金'),'6');await fill(amount('微信'),'2');await click('保存草稿修改');await wait(present('继续核对本次退款'));await wait(has('¥8.00'))
 await click('继续核对本次退款');await wait(present('核对原渠道并确认草稿'));await click('核对原渠道并确认草稿');await wait(has('实际退款原因'));A.ok(!mutations().some(r=>r[1].endsWith('/confirm')))
 await click('返回退款草稿');await wait(present('继续核对本次退款'));await click('继续核对本次退款');await stamp();await frames('ST63')
 await click('核对原渠道并确认草稿');await wait(has('钱包退回原账户'));await click('返回核对');A.ok(!mutations().some(r=>r[1].endsWith('/confirm')))
 await click('核对原渠道并确认草稿');await click('核实后明确登记');await wait(has('已核实消费退款回执'));await wait(has('¥8.00'));await frames('ST63-receipt','.fd-refund-result')
 A.equal(mutations().filter(r=>r[1].endsWith('/confirm')&&r[2]===201).length,1);await click('关闭核对页');await wait(present('核对本批原路退款'));await wait('document.querySelector(".fd-cash-hero .fd-flag")?.innerText==="部分退款"')
}
