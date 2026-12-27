'use strict'
const A=require('node:assert/strict')
module.exports=async function(h){
 const {ev,wait,click,present,snap,traffic}=h,{v,H,field,fill,change,dialogs}=require('./fidelity-pointer-fields.cjs')(h),phase=process.env.UI_APT_PHASE,id=process.env.UI_PRODUCT_ORDER
 const frames=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const b=(scope,label)=>v(scope+' button')+'.find(e=>e.textContent.trim()==='+JSON.stringify(label)+')'
 const rows=v('.fd-stock-record'),del=()=>traffic.filter(t=>t[0]==='DELETE'),w=()=>traffic.filter(t=>t[0]!=='GET')
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await click('业务');await click('商品处理')
 if(phase==='catalogue'){
  await click('商品管理 · 分类、入库与库存纠错');await click('商品分类')
  const group=name=>v('.fd-stock-pages .stock-record')+'.find(e=>e.innerText.includes('+JSON.stringify(name)+'))'
  const btn=(name,action)=>group(name)+'.querySelectorAll("button")['+(action==='编辑'?0:1)+']'
  await click('编辑短期展架分类',btn('短期展架','编辑'));await fill('分类名称','不保存的分类');await click('收起');await wait(group('短期展架'))
  await click('编辑短期展架分类',btn('短期展架','编辑'));await fill('分类名称','试用展架');await fill('排序整数','11');await click('保存分类');await wait(group('试用展架'));await frames('ST71-revised-group')
  await click('商品');await click('搜索与筛选');await fill('搜索商品名称或条码','训练');const picker=(prefix)=>v('.fd-stock-pages picker')+'.find(e=>e.innerText.startsWith('+JSON.stringify(prefix)+'))'
  await change(picker('状态'),2);await change(picker('分类'),0);await click('查询／刷新');await wait(rows+'.length===1');await click('查看商品资料：训练饼')
  await click('删除误建商品');await wait(H('有库存或预占的商品不能删除'));A.equal(del().length,0)
  await click('编辑／上下架');await fill('商品名称（必填）','不保存的改名');await click('收起');await click('编辑／上下架');await fill('商品名称（必填）','烘焙训练饼');await fill('商品介绍（选填）','本店独立描述')
  // At >=375 the plain Vue/Chromium host has no intrinsic WeChat switch box. Do not dispatch to a zero-size node:
  // operate the original CSS's laid-out narrow control, retain all three visual frames, and leave actual native widgets to device QA.
  await h.viewport(320);const inputs=v('.fd-stock-pages .stock-form switch');await change(inputs+'[0]',false);await change(inputs+'[1]',true);await change(inputs+'[2]',true);await frames('ST70-edit-stocked');await click('保存商品');await wait(H('商品已保存'))
  if(await ev(present('返回库存上一级')))await click('返回库存上一级');if(!await ev(field('搜索商品名称或条码')))await click('搜索与筛选')
  await fill('搜索商品名称或条码','');await change(picker('状态'),2);await click('查询／刷新');await wait(present('查看商品资料：误建饼干条目'));await click('查看商品资料：误建饼干条目');await dialogs()
  await click('删除误建商品');await click('返回不修改');A.equal(del().length,0);await click('删除误建商品');await click('删除商品');await wait(H('商品已删除'));A.equal(del().filter(t=>t[2]===204).length,1)
  if(await ev(present('返回库存上一级')))await click('返回库存上一级');await click('商品分类');await click('删除试用展架分类',btn('试用展架','删除'));await click('返回不修改');A.equal(del().length,1)
  await click('删除试用展架分类',btn('试用展架','删除'));await click('删除分类');await wait(H('分类已删除'));A.equal(del().filter(t=>t[2]===204).length,2)
  await click('入库记录');const lot=v('.fd-stock-pages button')+'.find(e=>e.innerText.includes("单号 '+process.env.UI_STOCK_LOT+'"))';await wait(lot);await click('查看这一笔已经过账的入库单',lot);await wait(H('进货单价 ¥3.25'));await frames('ST73-original-posted-intake');await click('返回入库记录');await click('再次查看原入库单',lot);await click('查看最新库存');await wait(present('商品分类'));await click('返回业务')
 }else if(phase==='intake'){
  await click('商品管理 · 分类、入库与库存纠错');await click('商品入库');await wait(present('＋ 到货的是新商品'));await click('＋ 到货的是新商品');await fill('商品名称（必填）','不入库的草稿');await click('移除此行')
  A.ok(!await ev(present('核对实际到货')));await click('＋ 到货的是新商品');await fill('商品名称（必填）','便携清洁巾');await fill('售价（元，必填）','8.50');await fill('本次增加数量（正整数）','2');await fill('进货单价（元，选填）','3.60');await frames('ST72-new-line')
  await click('核对实际到货');await wait(H('¥3.60'));await frames('ST73-new-product');A.equal(w().filter(t=>t[1].endsWith('/post')).length,0);await click('确认入库 · 1 行');await wait(H('已入库 · 只读记录'))
  A.equal(w().filter(t=>t[1].endsWith('/post')&&t[2]===200).length,1)
 }else{
  await click('商品需求 · 待处理与待付款');await click('商品需求');await click('按顾客筛选');const phone=process.env.UI_TEST_CUSTOMER_PHONE
  await fill('完整手机号（不支持微信号）',phone);await click('查找本店顾客');const cust=v('.fd-product-pages button')+'.find(e=>e.innerText.startsWith("选择 K1 测试顾客"))';await click('选择本店核对后的顾客',cust)
  await click('搜索原单或商品');await fill('筛选原单号',id);await fill('筛选原单商品名','训练饼');const tab=v('.fd-product-tabs button')+'.find(e=>e.innerText.startsWith("待付款"))';await click('只看本顾客待付款',tab)
  const row=v('.fd-product-queue-row')+'.find(e=>[...e.querySelectorAll("text")].some(t=>t.textContent==="原单 '+id+'"))';await wait(row);await click('打开所核对的原商品订单',row+'.querySelector("button")');await click('刷新原单');await wait(present('改单／移除商品'))
  if(phase==='edit'){
   await click('改单／移除商品');await fill('确认数量，0 表示移除','2');await click('收起表单');await click('改单／移除商品');await fill('确认数量，0 表示移除','2')
   await fill('最终应收','20.00',v('input[placeholder^="更改最终应收"]')+'[0]');await fill('操作说明（选填）','按本次实际保留两袋');await frames('ST66-edit-unpaid');await click('保存原单修改');await wait(present('改单／移除商品'));A.equal(w().filter(t=>t[1].endsWith('/product-orders/'+id+'/items')&&t[2]===200).length,1)
  }else{
   await click('取消原单');await fill('取消说明（选填）','顾客明确取消未付需求');await click('返回核对');A.equal(w().filter(t=>t[1].endsWith('/product-orders/'+id+'/cancel')).length,0)
   await click('取消原单');await fill('取消说明（选填）','顾客明确取消未付需求');await frames('ST66-cancel-unpaid');await click('确认取消原单');await wait(H('已取消'));A.equal(w().filter(t=>t[1].endsWith('/product-orders/'+id+'/cancel')&&t[2]===200).length,1)
  }
 }
}
