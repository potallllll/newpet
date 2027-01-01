'use strict'
const A=require('node:assert/strict'),tools=require('./fidelity-pointer-fields.cjs')
module.exports=async function(h){const {ev,wait,click,present,snap,traffic,visit}=h,{v,H,change,fill}=tools(h),mode=process.env.UI_APT_PHASE
 const frames=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const submit=()=>traffic.filter(t=>t[0]==='POST'&&t[1].includes('/boardings/'+process.env.UI_STAY+'/')&&t[1].includes('product'))
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录')
 const card=v('.fd-current .fd-service-card')+'.find(e=>e.innerText.includes("K1 豆豆")&&e.innerText.includes("寄养"))';await wait(card);await click('打开K1豆豆实际寄养',card+'.querySelector(".fd-card-button")')
 await click('提交加餐购买需求');await click('其他选择方式与精确数量');const picker=v('.fd-snacks picker')+'[0]';await change(picker,1)
 await fill('购买数量（正整数）','4');await click('移除');A.equal(submit().length,0);await click('查看本店购物车作为加餐需求')
 if(mode==='mixed'){await wait(H('当前不可作为加餐提交'));A.ok(!await ev(present('提交加餐购买需求')));await frames('CU27-mixed-cart');A.equal(submit().length,0);return}
 await wait(H('仅成功后清空'));await fill('购买备注（选填）','仅本次入住额外三罐')
 await ev('(()=>{const orig=window.uni.request;window.uni.request=async obj=>{const r=await orig(obj);if(obj.method==="POST"&&new URL(obj.url).pathname.includes("/boardings/")&&r.statusCode===201){window.uni.request=orig;throw Error("lost real accepted receipt")};return r}})()')
 await click('提交加餐购买需求');await wait(present('核实上次加餐购买需求'));await frames('CU27-lost-real-success')
 await click('核实上次加餐购买需求');const open=v('.fd-snacks button')+'.find(e=>e.innerText.includes("查看原商品需求"))';await wait(open);await click('打开这笔已核实的加餐原需求',open);await wait(H('可选鸡肉罐'));await frames('CU29-snack-original')
 A.equal(submit().filter(x=>x[2]===201).length,2);A.equal(traffic.filter(t=>t[0]!=='GET'&&/\/(payment|care-events)/.test(t[1])).length,0)
}
