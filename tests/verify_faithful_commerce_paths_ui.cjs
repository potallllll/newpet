'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic,send,nap}){
 const phase=process.env.UI_APT_PHASE,has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const visible=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const field=label=>visible('[aria-label="'+label+'"]')+'[0]'
 const fill=async(label,value)=>{const e=field(label);await click('编辑：'+label,e);await send('Input.dispatchKeyEvent',{type:'keyDown',key:'a',code:'KeyA',modifiers:2,windowsVirtualKeyCode:65});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'a',code:'KeyA',modifiers:2,windowsVirtualKeyCode:65})
  if(value)await send('Input.insertText',{text:value});else {await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Backspace',code:'Backspace',windowsVirtualKeyCode:8});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Backspace',code:'Backspace',windowsVirtualKeyCode:8})}
  await wait(e+'.value==='+JSON.stringify(value))}
 const shots=async(label)=>{for(const w of [320,375,430])await snap(label,w)}
 const read=async(path)=>ev('(async()=>{const token=JSON.parse(localStorage.getItem("newpet:customer:token"));const r=await fetch('+JSON.stringify('/api/v1/customer/stores/910001/'+path)+',{headers:{"X-Miniapp-Client":"customer",Authorization:"Bearer "+token}});if(!r.ok)throw Error(String(r.status));return (await r.json()).data})()')
 const dropNext=async(path,method)=>ev('(()=>{const previous=window.uni.request;window.uni.request=async o=>{const r=await previous(o);if(o.method==='+JSON.stringify(method)+'&&new URL(o.url).pathname.endsWith('+JSON.stringify(path)+')&&r.statusCode>=200&&r.statusCode<300){window.uni.request=previous;throw Error("lost genuine success receipt in isolated browser")};return r}})()')
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await wait(present('查看本店商品'))
 if(phase==='shop'){
  await click('查看本店商品');const row=(name)=>visible('.fd-shop-list .fd-merch')+'.find(e=>e.innerText.includes('+JSON.stringify(name)+'))'
  const open=async(name)=>{await wait(row(name));await click('查看商品：'+name,row(name)+'.querySelector("button")')}
  await wait(row('爪垫乳'));await click('只看本店推荐');await wait(visible('.fd-shop-list .fd-merch')+'.length===1');A.ok(await ev(row('云软毛梳')));await click('显示全部');await wait(row('爪垫乳'))
  await fill('搜索本店商品','不存在的本店商品');await click('搜索／刷新');await wait(has('没有匹配的在售商品'));await fill('搜索本店商品','便携');await click('搜索／刷新');await wait(row('便携食盒'));await wait(visible('.fd-shop-list .fd-merch')+'.length===1')
  await fill('搜索本店商品','');await click('搜索／刷新');await open('爪垫乳');await wait(has('暂时无货'));A.ok(!await ev(present('加入购物车')))
  await click('浏览同分类商品');await wait(row('爪垫乳'));A.equal(await ev(visible('.fd-shop-list .fd-merch')+'.length'),1);await click('取消「爪垫乳」同分类筛选')
  await open('云软毛梳');await wait(present('加入购物车'));await fill('数量（正整数）','0');await click('核对购买需求');await wait(has('请先核对商品和购买数量'));await fill('数量（正整数）','2')
  await dropNext('/cart','PUT');await click('加入购物车');await wait(present('核实上次加购'));let c=await read('cart');A.equal(c.items[0].cart_quantity,2);const initialVersion=c.row_version;await shots('CU31-uncertain-add')
  await click('核实上次加购');await wait('!('+present('核实上次加购')+')');c=await read('cart');A.equal(c.row_version,initialVersion);A.equal(c.items[0].cart_quantity,2)
  await click('购物车（1 种）');await wait(present('保存购物车'));await fill('购买数量','4');await fill('向门店补充说明（选填）','购物车尚未提单');await click('保存购物车');await wait(has('购物车已保存'))
  c=await read('cart');A.equal(c.items[0].cart_quantity,4);A.equal(c.cart_note,'购物车尚未提单');await click('移除');await wait(has('购物车暂时没有商品'));A.equal((await read('cart')).items.length,1)
  await fill('向门店补充说明（选填）','仅保存空购物车草稿');await click('保存购物车');await wait(has('购物车已保存'));A.deepEqual((await read('cart')).items,[])
  await click('商品列表');await open('云软毛梳');await fill('数量（正整数）','3');await fill('购买需求备注（选填）','请在本店核对三把');await click('核对购买需求');await wait(has('请求数量 3'));await shots('CU33-direct')
  await dropNext('/product-requests','POST');await click('直接提交购买需求');await wait(present('核实上次提交'));const newest=(await read('orders?order_type=product')).items[0];A.equal((await read('orders/'+newest.order_id)).items[0].requested_quantity,3)
  await click('核实上次提交');await wait(present('刷新原单'));await click('刷新原单');await wait(has('原申请 3'));A.equal((await read('orders?order_type=product')).items[0].order_id,newest.order_id)
  await click('商品列表');await click('我的商品订单');const target=visible('.fd-shop button')+'.find(e=>e.innerText.includes("原单 '+newest.order_id+' ·"))';await wait(target);await click('打开本人原商品订单',target);await wait(present('刷新原单'));await shots('CU34-recovered')
 }else if(phase==='history'){
  await click('我的');await click('我的订单');await click('查看本店消费历史');await ev("sessionStorage.offline='on'");await click('查看消费历史');await wait(present('重新读取首页'));await ev("sessionStorage.removeItem('offline')");await click('重新读取首页')
  const rows=visible('.history-row');await wait(rows+'.length===20');await click('加载更多消费历史');await wait(rows+'.length===22');await shots('CU28-history-pages');A.ok(!await ev(present('加载更多消费历史')))
  for(const label of ['护理','寄养','洗美']){await click(label,visible('.history-filters button')+'.find(e=>e.textContent==='+JSON.stringify(label)+')');await wait(has('本店暂无此类订单。'))}
  await click('商品',visible('.history-filters button')+'.find(e=>e.textContent==="商品")');await wait(rows+'.length===20');await click('刷新消费历史');await wait(rows+'.length===20');await click('收起消费历史');await click('查看消费历史');await wait(rows+'.length===20')
  const k='order:'+process.env.UI_ORDER_ID,btn='document.querySelector('+JSON.stringify('[data-history-detail="'+k+'"]')+')';await wait(btn);await click('消费历史：查看本次三把原单',btn);await wait(has('云软毛梳'));await wait(has('× 3'));await shots('CU29-history-origin')
 }else{
  await click('我的');await click('我的优惠券');const card=visible('.fd-coupon-sheet')+'[0]',rows=visible('.fd-coupon-sheet .coupon-line'),load=card+'.querySelector("button")'
  await wait(present('加载更多优惠券'));await click('刷新本店本人优惠券',load);await wait(present('加载更多优惠券'))
  await click('历史券');await ev("sessionStorage.offline='on'");await click('加载更多优惠券');await wait(present('重试读取优惠券'));await ev("sessionStorage.removeItem('offline')");await click('重试读取优惠券')
  await wait(rows+'.length===1');await wait(has('券号 '+process.env.UI_REMOVED));A.ok(!await ev(present('加载更多优惠券')));await shots('CU46-history-page')
  await click('可使用');await wait(rows+'.length===20');A.equal(await ev(rows+'.every(x=>x.querySelector(".fd-coupon-value")?.textContent==="¥2.50"&&x.querySelector(".fd-coupon-name")?.textContent==="本店护理核验券")'),true);A.ok(!await ev(has('券号 '+process.env.UI_REMOVED+'\n')));await shots('CU46-current-page')
 }
}
