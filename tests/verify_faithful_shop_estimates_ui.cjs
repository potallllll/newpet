'use strict'
const A=require('node:assert/strict')
module.exports=async function(h){const{ev,wait,click,present,snap,traffic}=h,{v,H,fill}=require('./fidelity-pointer-fields.cjs')(h),phase=process.env.UI_APT_PHASE,ai=process.env.UI_SKU_A
 const frames=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const amount=(q,a)=>v(q)+'.some(e=>e.textContent.trim()==='+JSON.stringify(a)+')',sent=()=>traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/product-requests'))
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('查看本店商品')
 if(phase==='usable'){
  await fill('搜索本店商品','找不到的物品');await click('搜索／刷新');await wait(H('没有匹配'));await click('清空');await wait(v('.fd-merch')+'.length===2');await frames('CU30-search')
  const prod=v('.fd-merch')+'.find(e=>e.innerText.includes("试用小梳"))';await click('打开真实小梳详情',prod+'.querySelector("button")');await click('增加本次购买数量');await click('减少本次购买数量');await wait(v('input[aria-label="数量（正整数）"]')+'[0].value==="1"')
  await frames('CU31-offer');const label=present('加入购物车');A.ok(await ev('Math.abs(innerHeight-'+label+'.getBoundingClientRect().bottom)<42'));await click('返回上一层')
 }
 const cart=v('.fd-shop-nav button')+'.find(e=>e.innerText.startsWith("购物车"))';await click('进入本店购物车',cart);await wait(v('.fd-cart-line')+'.length===2');const total='.fd-cart-total .fd-price'
 if(phase==='unavailable'){
  await wait(amount(total,'待核对'));await frames('CU32-unavailable');await click('核对购物车需求');await wait(amount('.fd-review-summary .fd-price','待核对'));await click('提交购买需求');await wait(H('购物车含暂不可用商品'));A.equal(sent().length,0);return
 }
 await wait(amount(total,'¥0.70'));await click('增加购物车数量：'+ai);await wait(amount(total,'¥0.80'));await click('减少购物车数量：'+ai);await wait(amount(total,'¥0.70'))
 const comb=v('.fd-cart-line')+'.find(e=>e.innerText.includes("试用小梳"))',input=comb+'.querySelector("input")'
 await fill('购物车小梳数量','0',input);await wait(amount(total,'待核对'));await click('核对购物车需求');await wait(H('请先核对商品和购买数量'));await fill('购物车小梳数量','3',input);await wait('!'+H('请先核对商品和购买数量'));await wait(amount(total,'¥0.70'));await frames('CU32-two-offers')
 await click('核对购物车需求');await wait(amount('.fd-review-summary .fd-price','¥0.70'));await wait(amount('.fd-review-sku .fd-line-price','¥0.30'));await wait(amount('.fd-review-sku .fd-line-price','¥0.40'));await wait(H('NewPet K1 测试门店'))
 await fill('核对购物车备注（选填）','请按核对页所列两种商品办理');A.equal(sent().length,0);await frames('CU33-two-reference');await click('提交购买需求');await wait(present('刷新原单'));A.deepEqual(sent().map(t=>t[2]),[201]);await frames('CU34-two-snapshot')
}
