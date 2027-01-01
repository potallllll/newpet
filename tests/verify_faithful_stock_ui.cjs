'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const phase=process.env.UI_APT_PHASE,sku=process.env.UI_STOCK_SKU
 const v=s=>'Array.from(document.querySelectorAll('+JSON.stringify(s)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const fill=async(q,val)=>{await wait(q);await ev(q+'.value='+JSON.stringify(val)+';'+q+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(90)}
 const pick=async(q,val)=>{await wait(q);await ev(q+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(val)+'},bubbles:true}))');await nap(120)}
 const q=aria=>v('.fd-stock-pages [aria-label='+JSON.stringify(aria)+']')+'[0]'
 const H=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const shots3=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const writes=i=>traffic.slice(i).filter(x=>['POST','PUT','PATCH','DELETE'].includes(x[0]))
 const read=async url=>ev('(async()=>{const token=JSON.parse(localStorage.getItem("newpet:staff:token"));const r=await fetch('+JSON.stringify('/api/v1'+url)+',{headers:{Authorization:"Bearer "+token,"X-Miniapp-Client":"staff"}});if(!r.ok)throw Error("authorized read "+r.status);return (await r.json()).data})()')
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('业务');await click('商品处理')
 if(['confirm-request','pay-product','physical-return','anonymous-counter'].includes(phase)){
  await click('商品需求 · 待处理与待付款');await wait(present('柜台开单'));const from=traffic.length,oid=process.env.UI_PRODUCT_ORDER
  const hit=async el=>{await wait(el);await ev(el+'.click()');await nap(220)}
  if(phase==='anonymous-counter'){
   await click('柜台开单');await fill(v('input[aria-label="搜索本店上架商品"]')+'[0]','猫用随身杯');await wait(H('1 种'));await pick(v('.fd-counter picker')+'[0]',1)
   await fill(v('input[aria-label="购买数量（正整数）"]')+'[0]','1');await fill(v('input[aria-label="核对最终应收（元）"]')+'[0]','28.80');await shots3('ST67')
   await click('确认柜台开单');await wait(present('打开原单收款／免单'));A.equal(writes(from).filter(t=>t[1].endsWith('/staff/product-orders')&&t[2]===201).length,1)
  }else{
   if(phase!=='confirm-request')await hit(v('.fd-product-tabs button')+'.find(e=>e.innerText.startsWith('+JSON.stringify(phase==='physical-return'?'历史记录':'待付款')+'))')
   const row=v('.fd-product-queue-row')+'.find(e=>Array.from(e.querySelectorAll("text")).some(t=>t.textContent==="原单 '+oid+'"))'
   await hit(row+'.querySelector("button")');await wait(v('.fd-product-origin')+'[0]')
   if(phase==='confirm-request'){
    await click('核对并确认需求');await wait(H('最近读取可售 6 件'));await fill(v('.fd-confirm-products input[placeholder="核对最终应收（元）"]')+'[0]','57.60')
    A.ok(!await ev(present('增加确认数量：猫用随身杯')));await click('减少确认数量：猫用随身杯');await wait(H('¥28.80'));await click('增加确认数量：猫用随身杯');await wait(H('¥57.60'));A.equal(writes(from).length,0)
    await click('确认并预占');await wait(H('明确选择一位本店有效归属员工'));A.equal(writes(from).length,0)
    await shots3('ST66-attribution-required');await pick(v('.fd-confirm-products picker')+'[0]',1);await wait('!'+H('明确选择一位本店有效归属员工'));await wait(H('¥57.60'));await shots3('ST66');await click('确认并预占');await wait(present('打开原单收款／免单'))
    A.equal(writes(from).filter(t=>t[1].endsWith('/product-orders/'+oid+'/confirm')&&t[2]===200).length,1)
   }else if(phase==='pay-product'){
    await click('打开原单收款／免单');await wait(present('登记实收'));await click('登记实收');await pick(v('.fd-cash-entry picker:not([mode])')+'[0]',0)
    await click('登记已收款 ¥57.60');await wait(H('已结算'));await click('返回原单上一级');await wait(present('登记此商品实际退货'))
    A.equal(writes(from).filter(t=>t[1].endsWith('/payments')&&t[2]>=200&&t[2]<300).length,1)
   }else{
    await click('登记此商品实际退货');const ret=v('input[aria-label="本次实际退回数量"]')+'[0]',sale=v('input[aria-label="其中可再售数量，可填 0"]')+'[0]'
    await fill(ret,'2');await fill(sale,'3');await click('登记已收到退货');await wait(v('.fd-product-pages .np-feedback')+'[0]');A.equal(writes(from).length,0)
    await shots3('ST69-invalid-resale');await fill(sale,'1');await wait('!'+H('可再售数量不能超过'));await shots3('ST69');await click('登记已收到退货');await wait(H('实退 2'));A.equal(writes(from).filter(t=>t[1].endsWith('/returns')&&t[2]===201).length,1);A.ok(!writes(from).some(t=>t[1].includes('refund')))
   }
  }
  if(output)fs.writeFileSync(path.join(output,'product-'+phase+'.json'),JSON.stringify({scope:'actual disposable product/stock order, not external payment, no contact values exported',shots,traffic},null,2));return
 }
 await click('商品管理 · 分类、入库与库存纠错');await wait(present('商品分类'));let start=traffic.length
 if(phase==='category'){
  await click('商品分类');await wait(H('护理用品'));await shots3('ST71-categories');await click('新增分类');await click('保存分类');await wait(H('请填写分类名称'));A.equal(writes(start).length,0)
  await fill(q('分类名称'),'当日入库核对');await fill(q('排序整数'),'6');await click('保存分类');await wait(H('当日入库核对'));A.equal(writes(start).filter(t=>t[1].endsWith('/product-categories')&&t[2]===201).length,1)
 }else if(phase==='product'){
  await click('新增商品');await fill(q('商品名称（必填）'),'猫用随身杯');await fill(q('单一规格，如 500g（选填）'),'120mL');await fill(q('售价（元，必填）'),'28.80')
  await pick(v('.fd-stock-pages picker[range-key=product_category_name]')+'[0]',Number(process.env.UI_CAT_INDEX));await shots3('ST71-edit');await click('保存商品');await wait(present('查看商品资料：猫用随身杯'));await click('查看商品资料：猫用随身杯');await wait(H('当日入库核对'));await shots3('ST71')
  A.equal(writes(start).filter(t=>t[1].endsWith('/staff/products')&&t[2]===201).length,1)
 }else if(phase==='intake'){
  await click('商品入库');await wait(q('筛选待入库的商品名称或规格'));await fill(q('筛选待入库的商品名称或规格'),'猫用随身杯');await wait(H('选择已有商品（1 项）'));await pick(v('.fd-stock-intake picker')+'[0]',0)
  await fill(q('本次增加数量（正整数）'),'0');await click('核对实际到货');await wait(H('大于 0'));let after=traffic.length
  await fill(q('本次增加数量（正整数）'),'0');await wait(H('入库数量须为大于 0'));await fill(q('本次增加数量（正整数）'),'6');await wait('!'+H('入库数量须为大于 0'));A.equal(writes(after).length,0);await shots3('ST72');await click('核对实际到货');await wait(H('未填写'));await click('返回库存上一级');A.equal(writes(after).length,0)
  await click('核对实际到货');await wait(v('.fd-stock-review')+'[0]');await shots3('ST73')
  const lot=(await ev('document.querySelector(".fd-stock-review .fd-section-name").innerText')).match(/\d+/)[0]
  const draft=await read('/staff/stock-intakes/'+lot);A.equal(draft.stock_intake_status,'editing');A.deepEqual(draft.items,[])
  const orig=(await read('/staff/products')).items.find(p=>p.sku_id===sku);A.equal(orig.on_hand_inventory_qty,0)
  await click('确认入库 · 1 行');await wait(H('已入库 · 只读记录'));await shots3('ST73-posted')
  A.equal(writes(after).filter(t=>t[1].endsWith('/stock-intakes/'+lot+'/post')&&t[2]===200).length,1)
  A.ok(!await ev(present('确认入库 · 1 行')))
 }else{
  await wait(present('查看商品资料：猫用随身杯'));await shots3('ST70');await click('查看商品资料：猫用随身杯');await click('修改库存')
  await fill(q('正确的当前总库存'),'1');await wait(H('小于预占 2 件'));await shots3('ST74-reserved');await click('保存库存纠错')
  await wait(v('.fd-stock-pages .np-feedback')+'[0]');const a=(await read('/staff/products')).items.find(p=>p.sku_id===sku);A.deepEqual([a.on_hand_inventory_qty,a.reserved_inventory_qty,a.available_inventory_qty],[6,2,4])
  await fill(q('正确的当前总库存'),'5');await fill(q('纠错说明（选填）'),'按现场盘点核对总库存');await wait(H('上次保存未成功'));A.equal(writes(start).filter(t=>t[1].endsWith('/inventory-adjustments')&&t[2]===422).length,1);await shots3('ST74');await click('保存库存纠错');await wait(H('总库存 5、预占 2、可用 3'))
  A.deepEqual(writes(start).filter(t=>t[1].endsWith('/inventory-adjustments')).map(t=>t[2]),[422,200])
 }
 if(output)fs.writeFileSync(path.join(output,'stock-'+phase+'.json'),JSON.stringify({scope:'real current store, ordinary employee, local stock movement; no shared customer/employee credential exported',shots,traffic},null,2))
}
