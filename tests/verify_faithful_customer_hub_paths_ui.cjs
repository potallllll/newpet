'use strict'
const A=require('node:assert/strict')
module.exports=async function(h){const {ev,wait,click,present,snap,traffic,visit}=h,{v,H}=require('./fidelity-pointer-fields.cjs')(h)
 const frames=async k=>{for(const w of [320,375,430])await snap(k,w)},sid=process.env.UI_STAY,oid=process.env.UI_STAY_ORDER
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await wait(present('查看营业时间'));await click('查看营业时间');await wait(present('收起营业时间'));await click('收起营业时间');await click('刷新')
 const homeBell=v('.np-inbox')+'[0]';await click('打开首页消息',homeBell);await wait(present('查看或刷新消息'));await click('返回上一级');await click('首页')
 const prod=v('.np-merch-row')+'.find(e=>e.innerText.includes("可选鸡肉罐"))';await wait(prod);await click('通过首页本店推荐进入指定商品',prod);await wait(H('可选鸡肉罐'));await wait(present('加入购物车'));await click('返回上一层');await click('返回门店')
 await click('我的');await click('我的钱包');await click('刷新余额');await wait(H('¥0.00'));await click('返回上一级');await click('我的订单');await click('查看本店订单')
 const orders=v('.fd-own-orders .fd-own-order-row');await wait(orders+'.length===20');await click('更多订单');await wait(orders+'.length===22')
 const origin=orders+'.find(e=>e.innerText.includes("K1 豆豆"))';await wait(origin);await click('从本店订单清单核对指定寄养原单',origin);await wait(v('#own-bill')+'[0]');await click('刷新原单');await frames('CU29-readonly-refresh')
 await click('返回上一级');if(!await ev(present('我的寄养记录')))await click('返回上一级');await click('我的寄养记录');await click('查看本店寄养记录')
 const pet=v('button.fd-browse-stay-row,button.fd-own-stay-row')+'[0]',fallback=v('button')+'.find(b=>b.innerText.includes("K1 豆豆")&&b.innerText.includes("实际入住"))';await wait(fallback);await click('从本店寄养清单回读K1豆豆原在住',fallback);await wait(present('查看寄养原单及各批收款'));await click('查看寄养原单及各批收款')
 await wait(v('#own-bill')+'[0]');A.ok(await ev('document.querySelector("#own-bill").innerText.includes("本店原单 · '+oid+'")'))
 A.ok(traffic.some(t=>t[0]==='GET'&&t[1].endsWith('/boardings/'+sid)&&t[2]===200));A.equal(traffic.filter(t=>t[0]!=='GET'&&!t[1].includes('/auth/')).length,0)
}
