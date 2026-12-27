'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const mode=process.env.UI_APT_PHASE
 const vis=q=>'Array.from(document.querySelectorAll('+JSON.stringify(q)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const has=t=>'document.body.innerText.includes('+JSON.stringify(t)+')'
 const fill=async(q,value)=>{const t=vis(q)+'[0]';await wait(t);await ev(t+'.value='+JSON.stringify(value)+';'+t+".dispatchEvent(new Event('input',{bubbles:true}))")}
 const input=t=>'.fd-template-form [aria-label='+JSON.stringify(t)+']'
 const frames=async id=>{for(const w of [320,375,430])await snap(id,w)}
 const writes=()=>traffic.filter(x=>['POST','PUT'].includes(x[0])&&x[1].includes('/owner/coupon-templates'))
 const read=async()=>ev("(async()=>{const token=JSON.parse(localStorage.getItem('newpet:staff:token'));const r=await fetch('/api/v1/staff/coupon-templates?template_state=all',{headers:{'X-Miniapp-Client':'staff',Authorization:'Bearer '+token}});if(!r.ok)throw Error('private template read failed');return (await r.json()).data.items.map(t=>[t.coupon_name,t.terms.discount_amount,t.row_version])})()")
 await ev("sessionStorage.actor='local-"+(mode==='customer'?'customer':'owner')+"'");await click('微信一键登录');await click('我的')
 if(mode==='customer'){await click('我的优惠券');await wait(has('旅行洗护满减'));await wait(has('5.00'));A.ok(!await ev(has('员工内部试用')));A.ok(!await ev(present('停用')));A.equal(writes().length,0);return}
 await click('进入门店工作台');await click('我的');await click('老板管理');await click('优惠券管理');await wait(present('新增券模板'))
 if(mode==='create'){
  await click('新增券模板');await click('保存模板');await wait(has('请填写券名称'));A.equal(writes().length,0)
  await fill(input('券名称'),'旅行洗护满减');await fill(input('减免金额（元）'),'5.00');await fill('.fd-template-form input[placeholder="使用门槛金额（必填）"]','80.00');await fill(input('领取后有效天数'),'14')
  const box=vis('.fd-template-form checkbox-group')+'[0]';await wait(box);await ev(box+".dispatchEvent(new CustomEvent('change',{detail:{value:['wash']},bubbles:true}))")
  await fill(input('店内备注（选填，顾客不可见）'),'员工内部试用说明');await frames('ST100-new')
  // Deliberately corrupt the delivery AFTER the real server committed. No fabricated successful write.
  await ev("(()=>{const real=window.uni.request.bind(window.uni);let perturb=true;window.uni.request=async r=>{const v=await real(r);if(perturb&&r.method==='POST'&&new URL(r.url).pathname.endsWith('/owner/coupon-templates')&&v.statusCode===201){perturb=false;return {...v,data:{...v.data,data:{...v.data.data,terms:{...v.data.data.terms,discount_amount:'50.00'}}}}}return v}})()")
  await click('保存模板');await wait(present('核实上次新增模板'));await wait(has('提交结果尚未确认'));await wait(has('本次申请 · 旅行洗护满减'));await wait(has('减 ¥5.00'));A.ok(!await ev(has('50.00')));A.equal(writes().length,1);A.ok(!await ev(present('保存模板')))
  const independent=await read();A.deepEqual(independent.filter(row=>row[0]==='旅行洗护满减'),[['旅行洗护满减','5.00','1']]);await frames('ST100-unconfirmed')
  await click('核实上次新增模板');await wait(present('查看模板：旅行洗护满减'));A.equal(writes().length,2);A.deepEqual(await read(),independent)
 }else{
  await wait(present('查看模板：旅行洗护满减'));await frames('ST99');await click('查看模板：旅行洗护满减');await wait(present('编辑'));await frames('ST100');await click('编辑')
  await fill(input('减免金额（元）'),'8.00');await click('取消编辑');await wait(present('编辑'));A.equal(writes().length,0)
  await click('编辑');await fill(input('减免金额（元）'),'8.00');await click('保存模板');await wait(present('停用'));await wait(has('¥8.00'))
  await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.content;for(const [label,confirm] of [['继续核对',false],['确认更改状态',true]]){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
  await click('停用');await click('继续核对');A.equal(writes().length,1);await click('停用');await click('确认更改状态');await wait(present('恢复'));await frames('ST100-disabled')
  await click('返回老板管理上一级');await wait(present('查看模板：旅行洗护满减'));await frames('ST99-disabled');await click('返回老板管理上一级');await wait(present('员工管理'));A.equal(writes().length,2)
 }
}
