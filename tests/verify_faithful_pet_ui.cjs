'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const mobile=async id=>{for(const w of [320,375,430])await snap(id,w)}
 const ed='#newpet-personal-pet-editor',selector=k=>'document.querySelector('+JSON.stringify(ed+' '+k)+')'
 const set=async(k,val)=>{const el=selector(k);await wait(el);await ev(el+'.value='+JSON.stringify(val)+';'+el+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(80)}
 await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('我的');await click('我的宠物');await wait(present('查看宠物档案：K1 豆豆'));await mobile('CU36')
 if(process.env.UI_PET_PHASE==='edit'){
  const prior='[...document.querySelectorAll("button.fd-entire-pet")].find(e=>e.getClientRects().length&&e.textContent.includes("K1 豆豆"))'
  await wait(prior);await ev(prior+'.click()');await wait(present('编辑个人档案'));await mobile('CU38')
  await click('编辑个人档案');await wait(present('保存宠物'));await set('input[aria-label=宠物昵称]','K1 豆豆 · 复核');await set('input[aria-label=宠物性别]','公')
  const birthday=selector('picker[aria-label=选择宠物出生日期]');await ev(birthday+'.dispatchEvent(new CustomEvent("change",{detail:{value:"2022-06-15"},bubbles:true}))');await click('保存宠物')
  await wait('document.body.innerText.includes("K1 豆豆 · 复核") && !document.querySelector("#newpet-personal-pet-editor")');A.ok((await ev('document.body.innerText')).includes('2022-06-15'));await mobile('CU38-verified-age');A.ok(/\d+ 岁/.test(await ev('document.querySelector(".fd-pet-panels:not(.fd-off) .fd-facts").innerText')));await click('服务记录');await wait('document.body.innerText.includes("这只宠物在本店暂无服务记录")');await click('返回上一级');await wait(present('编辑个人档案'));await click('返回上一级');await click('返回上一级');await click('我的订单');await wait(present('查看本店订单'))
  A.equal(traffic.filter(r=>['PATCH','POST'].includes(r[0])&&/\/customer\/pets\/\d+$/.test(r[1])&&r[2]===200).length,1)
  A.equal(traffic.filter(r=>r[0]==='POST'&&r[1].endsWith('/customer/pets')).length,0)
  if(output)fs.writeFileSync(path.join(output,'pet-edit-receipt.json'),JSON.stringify({native_wechat:false,shots,traffic},null,2));return
 }
 await click('查看宠物档案：K1 豆豆');await click('编辑个人档案');await wait(present('保存宠物'));A.ok((await ev(selector('input[aria-label=宠物昵称]')+'.value')).includes('豆豆'));await mobile('CU39')
 await click('返回并放弃本次填写');await wait(present('编辑个人档案'));await click('返回上一级');await click('新增宠物');await wait(present('保存宠物'))
 // A previous edit target here would redirect the next explicit Add to PATCH another pet.
 A.equal(await ev(selector('input[aria-label=宠物昵称]')+'.value'),'', 'explicitly closing an edit then choosing Add must start an empty CREATE, not edit the old pet')
 await mobile('CU37')
 await set('input[aria-label=宠物昵称]','森豆');await set('input[placeholder="品种（选填）"]','短毛')
 await ev(selector('picker')+'.dispatchEvent(new CustomEvent("change",{detail:{value:1},bubbles:true}))')
 await click('保存宠物');await wait('document.body.innerText.includes("森豆") && !document.querySelector("#newpet-personal-pet-editor")')
 A.equal(traffic.filter(r=>r[0]==='POST'&&r[1].endsWith('/customer/pets')&&r[2]===201).length,1)
 A.equal(traffic.filter(r=>['PATCH','POST'].includes(r[0])&&/\/customer\/pets\/\d+$/.test(r[1])).length,0)
 if(output)fs.writeFileSync(path.join(output,'profile-journey.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,shots,traffic},null,2))
}
