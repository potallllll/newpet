// Runs only inside the owned Vue+Chromium+HTTP bridge. Real data writes are independently checked by SQL.
'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const rows=()=>traffic.filter(x=>x[0]==='POST'&&/\/customer\/stores\/[^/]+\/product-(?:orders|requests)$/.test(x[1]))
 const read=async route=>ev('(async()=>{const token=JSON.parse(localStorage.getItem("newpet:customer:token"));const r=await fetch('+JSON.stringify('/api/v1'+route)+',{headers:{"X-Miniapp-Client":"customer",Authorization:"Bearer "+token}});if(!r.ok)throw Error("private read failed: "+r.status);return (await r.json()).data})()')
 const shot=async id=>{for(const w of [320,375,430])await snap(id,w)}
 // First prove the anonymous public store still opens. Then hold a *real*
 // exchange response to reproduce the prior guest-store/authenticated-store hand-off.
 await click('查看本店商品');await wait(present('商品详情'));await click('返回门店')
 await ev("sessionStorage.actor='local-customer';window.holdReceipt='/auth/wechat/exchange'");await click('微信一键登录');await wait('window.waitingReceipt===true')
 const plain='Array.from(document.querySelectorAll(".fd-recommended button")).find(b=>b.getClientRects().length&&!b.classList.contains("np-merch-row"))'
 const merchRows='Array.from(document.querySelectorAll(".fd-recommended .np-merch-row")).filter(b=>b.getClientRects().length)'
 await wait(plain);A.ok(await ev(plain+'.disabled'),'store navigation must not be silently undone by the in-flight identity/store switch')
 A.match(await ev(plain+'.textContent'),/正在核对当前门店/);A.ok(await ev(merchRows+'.every(b=>b.disabled)'));await ev(plain+'.click()');A.ok(!await ev(present('返回门店')))
 await ev("window.holdReceipt=''");await click('查看本店商品',undefined,true);await wait(present('商品详情'));await shot('CU30')
 await click('商品详情');await wait(present('加入购物车'));await shot('CU31');const url='/customer/stores/910001'
 const before=(await read(url+'/orders?order_type=product')).items.length;await click('加入购物车');await wait('document.body.innerText.includes("加购已确认")')
 let c=await read(url+'/cart');A.equal(c.items.length,1);A.equal(c.items[0].cart_quantity,1)
 const cartBtn='[...document.querySelectorAll(".fd-shop-nav button")].find(b=>b.getClientRects().length&&b.textContent.includes("购物车"))';await wait(cartBtn);await ev(cartBtn+'.click()');await wait(present('核对购物车需求'));await shot('CU32')
 await click('核对购物车需求');await wait(present('提交购买需求'));await shot('CU33');A.equal((await read(url+'/orders?order_type=product')).items.length,before);A.equal(rows().length,0)
 await click('返回上一层');await wait(present('核对购物车需求'));A.equal(rows().length,0);await click('核对购物车需求');await click('提交购买需求')
 await wait('document.body.innerText.includes("门店确认") && !document.querySelector(".fd-review")');await nap(450)
 const list=(await read(url+'/orders?order_type=product')).items;A.equal(list.length,before+1);A.equal(list[0].customer_visible_status,'pending');A.equal(list[0].paid_amount,'0.00')
 const exact=await read(url+'/orders/'+list[0].order_id);A.ok(exact.items.some(i=>i.item_name==='体验用软毛梳'&&i.requested_quantity===1));A.equal(rows().length,1)
 await shot('CU34')
 if(output)fs.writeFileSync(path.join(output,'shop-review-receipt.json'),JSON.stringify({native_wechat:false,actual_server:true,shots,traffic},null,2))
 console.log('PASS actual shop catalogue/cart/review/submit across three widths; edit/back/reopen review sends zero business writes; explicit submit creates exactly one owned pending unpaid order.')
}
