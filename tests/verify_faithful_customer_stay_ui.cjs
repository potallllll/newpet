'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const phase=process.env.UI_APT_PHASE,aid=process.env.UI_STAY_A,has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const visible=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const frames=async (id,q)=>{for(const w of [320,375,430])await snap(id,w,q)}
 const requests=()=>traffic.filter(r=>r[0]==='POST'&&r[1].includes('/boardings/')&&r[1].endsWith('/product-requests'))
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录')
 if(phase==='active'){
 const card=visible('.fd-current .fd-service-card')+'.find(e=>e.innerText.includes("芝麻")&&e.innerText.includes("寄养"))';await wait(card);await ev(card+'.querySelector(".fd-card-button").click()')
 await wait(has('午后在垫子上休息'));await wait(has('¥40.00'));A.ok(!await ev(has('仅店内保管交接')));await frames('CU24')
 await click('查看同单宠物：雪球');await wait(has('散步二十分钟'));await wait(has('¥65.50'));A.ok(!await ev(has('午后在垫子上休息')));await frames('CU25')
 await click('查看同单宠物：芝麻');await wait(has('¥40.00'));await click('提交加餐购买需求');await wait(present('多选一份：鲜肉小罐'))
 await click('多选一份：鲜肉小罐');await click('返回寄养详情');await wait(has('午后在垫子上休息'));A.equal(requests().length,0)
 await click('提交加餐购买需求');await wait(present('多选一份：鲜肉小罐'));await click('多选一份：鲜肉小罐');await click('多选一份：鲜肉小罐');await click('少选一份：鲜肉小罐');await click('多选一份：鲜肉小罐')
 await frames('CU27');A.equal(requests().length,0);await click('提交加餐购买需求');await wait(has('已提交，待门店确认'));A.equal(requests().length,1);A.equal(requests()[0][1],'/api/v1/customer/stores/910001/boardings/'+aid+'/product-requests');A.equal(requests()[0][2],201)
 }else{
 await click('我的');await click('我的寄养记录');await click('查看寄养：芝麻');await wait(has('午后在垫子上休息'));await wait(has('待结算'));await wait(has('¥40.00'));A.ok(!await ev(present('提交加餐购买需求')));await frames('CU24-left')
 await click('查看同单宠物：雪球');await wait(has('散步二十分钟'));await wait(present('提交加餐购买需求'));await wait(has('¥65.50'));await frames('CU25-still-in')
 await click('返回我的寄养记录');await wait(present('查看寄养：芝麻'));await click('返回我的');await wait(present('我的宠物'));A.equal(requests().length,0)
 }
}
