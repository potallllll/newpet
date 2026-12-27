'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic,visit}){
 const phase=process.env.UI_APT_PHASE||'',cat=process.env.UI_BOOK_CAT,day=process.env.UI_BOOK_SLOT
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const mobile=async(name,scroll)=>{for(const w of [320,375,430])await snap(name,w,scroll)}
 const has=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const phone=(code,errMsg)=>ev(v('button[open-type=getPhoneNumber]')+'[0].dispatchEvent(new CustomEvent("getphonenumber",{detail:'+JSON.stringify({code,errMsg})+',bubbles:true}))')
 const read=async suffix=>ev('(async()=>{const r=await fetch("/api/v1"+'+JSON.stringify(suffix)+',{headers:{Authorization:"Bearer "+sessionStorage.getItem("qa-own-prior"),"X-Miniapp-Client":"customer"}});return r.status})()')
 const getToken=()=>ev("sessionStorage.setItem('qa-own-prior',JSON.parse(localStorage.getItem('newpet:customer:token')));true")
 const submitted=()=>traffic.filter(r=>r[0]==='POST'&&r[1].endsWith('/appointments'))
 await ev("sessionStorage.actor="+JSON.stringify(phase==='form'?'local-customer':'local-new'))
 if(phase!=='form'){
  await click('我的');await wait(present('微信一键登录'));if(phase==='unbound')await mobile('CU07')
  await click('微信一键登录');await wait(present('绑定手机号'));await getToken()
  const before=traffic.length;A.equal(await read('/customer/pets'),403)
  if(phase==='unbound'){
   await phone(undefined,'getPhoneNumber:fail user deny');await wait(has('未完成手机号授权'));await mobile('CU08-unbound')
   A.equal(traffic.slice(before).filter(t=>t[0]==='POST'&&t[1].endsWith('/auth/wechat/phone')).length,0)
   await click('退出登录');await wait(present('微信一键登录'));A.equal(await read('/auth/session'),401)
  }else{
   await phone('local-new-phone','getPhoneNumber:ok');await wait(present('账号与设置'))
   A.equal(await read('/auth/session'),401);await getToken();A.equal(await read('/auth/session'),200)
   await click('账号与设置');await wait(has('已绑定 · 不显示号码'));await mobile('CU08');A.equal(await ev('Boolean(document.body.innerText.match(/1[3-9]\\d{9}/))'),false)
   const sw=v('switch[aria-label=减少动态效果]')+'[0]';await wait(sw);await ev(sw+'.dispatchEvent(new CustomEvent("change",{detail:{value:true},bubbles:true}))');await wait(has('已开启 · 本机此账号'))
   A.equal(await ev('getComputedStyle(document.querySelector(".fd-signout")).transitionDuration'),'0s')
   await visit('/pages/index/index');await wait(present('我的'));await click('我的');await click('账号与设置');await wait(has('已开启 · 本机此账号'));await mobile('CU08-motion')
   await click('返回上一级');await click('账号与设置');await click('退出登录');await wait(present('微信一键登录'));A.equal(await read('/auth/session'),401)
   await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('我的');await click('账号与设置');await wait(has('跟随设备（若支持）'));A.ok(!await ev(has('已开启 · 本机此账号')))

   A.equal(traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/auth/wechat/phone')&&t[2]===200).length,1)
  }
  A.equal(submitted().length,0);return
 }
 await click('微信一键登录');await click('预约');await wait(v('label.fd-pet-tile')+'.length===2')
 const change=async(el,value)=>{await wait(el);await ev(el+' .dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))')}
 await change(v('checkbox-group.fd-pets')+'[0]',['910001',cat]);await wait(v('picker[range-key=service_item_name]')+'.length===2')
 const pet=name=>v('picker[range-key=service_item_name]')+'.find(e=>e.innerText.includes('+JSON.stringify(name)+'))'
 await change(pet('K1 豆豆'),0);await change(pet('小芝麻'),1);await change(v('picker[aria-label=到店日期]')+'[0]',day)
 await change(v('picker[aria-label=到店时间]')+'[0]','23:50');await click('添加特殊要求（选填）')
 const note=v('textarea[aria-label="本次特殊要求（选填）"]')+'[0]';await wait(note);await ev(note+".value='两只宠物请分别核对项目';"+note+".dispatchEvent(new Event('input',{bubbles:true}))")
 await click('提交给门店确认');await wait(has('这个时间门店休息'));A.deepEqual(submitted().map(x=>x[2]),[422])
 await mobile('CU14-closed','#newpet-booking-server-feedback');await change(v('picker[aria-label=到店时间]')+'[0]','10:30')
 await wait('!'+has('这个时间门店休息'));await mobile('CU14');await mobile('CU14-submit','#newpet-booking-form button.np-primary')
 await ev("window.holdReceipt='/appointments'");const button=present('提交给门店确认');await wait(button);await ev('(()=>{const b='+button+';b.click();b.click()})()')
 await wait('window.waitingReceipt===true');A.deepEqual(submitted().map(x=>x[2]),[422,201]);await ev("window.holdReceipt=''")
 await wait(has('预约申请已提交'));await wait(has('小芝麻'));A.deepEqual(submitted().map(x=>x[2]),[422,201])
}
