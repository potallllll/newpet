'use strict'
const A=require('node:assert/strict')
module.exports=async function(h){const{ev,wait,click,present,snap,traffic,nap}=h,{v,H,fill,change}=require('./fidelity-pointer-fields.cjs')(h),phase=process.env.UI_APT_PHASE
 const frames=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const w=()=>traffic.filter(t=>t[0]!=='GET'),day=process.env.UI_DAY,i=Number(process.env.UI_WEEK)-1
 await ev("sessionStorage.actor='local-"+(phase==='temporary'?'join':'owner')+"'");await click('微信一键登录');await click('我的');await click('进入门店工作台')
 if(phase==='temporary'){
  await click('快捷入口');await click('临时开单');await fill('搜索本店顾客','先确认没有旧档案');await click('查询顾客');await fill('临时顾客称呼','薄荷临时顾客');await fill('手机号','13800008961');await fill('微信号','fixture-r48-mint')
  await click('新增临时顾客');await wait(H('顾客 · 薄荷临时顾客'));await click('新增宠物');await fill('宠物昵称','云团');const kind=v('.quick-service picker')+'.find(e=>e.innerText.includes("宠物类型"))';await change(kind,1);await fill('品种（不明确可填不详）','短毛');await click('保存宠物')
  if(await ev(present('加入本单：云团')))await click('加入本单：云团');await wait(present('移出本单：云团'));const line=v('.fd-q-lines')+'[0]'
  await change(line+'.querySelector("picker[range-key=service_item_name]")',0);await fill('本次开单价（元）','28.35');await change(v('.fd-q-attest checkbox-group')+'[0]',['arrived']);await frames('ST32-temporary')
  await click('继续填写检查');const checks=line+'.querySelectorAll(".fd-q-check picker")';await wait(checks+'.length===6');for(let n=0;n<6;n++)await change(checks+'['+n+']',0)
  await ev('(()=>{const orig=window.uni.request;window.uni.request=async info=>{const r=await orig(info);if(info.method==="POST"&&new URL(info.url).pathname.endsWith("/staff/service-orders")&&r.statusCode===201){window.uni.request=orig;throw Error("lost real accepted original")};return r}})()')
  await click('开单并开始服务');await wait(present('核实上次开单'));await frames('ST32-uncertain-order');await click('核实上次开单');await wait('!('+present('核实上次开单')+')');A.equal(w().filter(t=>t[1].endsWith('/staff/service-orders')&&t[2]===201).length,2);return
 }
 await click('我的');await click('老板管理')
 if(phase==='hours'){
  await click('营业与预约设置');await click('调整营业与临休');await wait(present('添加营业时段'))
  const weekday=['周一','周二','周三','周四','周五','周六','周日'][i],scope='.fd-owner-hours',buttons=v(scope+' button')
  const rm=buttons+'.find(b=>b.innerText==="移除"&&b.parentElement.innerText.includes('+JSON.stringify(weekday)+')&&b.parentElement.innerText.includes("10:00"))'
  await click('移除所核对工作日原时段',rm);await wait('!('+rm+')');const t=v(scope+' picker[mode=time]'),d=v(scope+' picker[mode=date]'),k=v(scope+' picker:not([mode])')+'[0]'
  await change(k,i);await change(t+'[0]','14:00');await change(t+'[1]','18:00');await click('添加营业时段');await wait(buttons+'.some(b=>b.innerText==="移除"&&b.parentElement.innerText.includes('+JSON.stringify(weekday)+')&&b.parentElement.innerText.includes("14:00"))')
  await change(d+'[0]',day);await change(d+'[1]',day);await change(t+'[2]','15:00');await change(t+'[3]','16:00');await click('添加临休')
  const closure=buttons+'.find(b=>b.innerText==="移除"&&b.parentElement.innerText.includes('+JSON.stringify(day)+')&&b.parentElement.innerText.includes("15:00"))';await wait(closure);await frames('ST91-weekly-closure');await click('只移除本次临休',closure);await wait('!('+closure+')');A.equal(w().filter(t=>t[1].endsWith('/owner/business-settings')&&t[2]===200).length,4)
 }else{
  await click('服务项目');const origin=v('.fd-owner-item')+'[0]';await wait(origin);await click('先编辑真实的原服务项目',origin+'.querySelector("button")');await fill('项目名称','未保存的项目');await click('取消编辑');await wait(present('新增服务项目'));await click('新增服务项目')
  const any=v('picker')+'.find(e=>e.innerText.includes("类别")||e.innerText.includes("分类")||e.innerText.trim()==="洗护")'
  await change(any,2);await fill('项目名称','本店现场梳理');await fill('参考价','18.00');await fill('服务说明（选填）','本店确认后办理，仅作店内项目');await frames('ST94-store-only');await click('保存项目');await wait(H('本店现场梳理'));A.equal(w().filter(t=>t[1].endsWith('/owner/service-items')&&t[2]===201).length,1)
 }
}
