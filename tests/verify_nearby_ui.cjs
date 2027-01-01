'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic,visit,viewport}){
 const name='NewPet K1 测试门店',other=process.env.UI_OTHER_NAME
 const title='document.querySelector(".np-store-name")?.textContent',text=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const ready=()=>wait('('+present('使用当前位置选店')+')')
 await ready(); A.equal(await ev(title),'选择门店');A.equal(await ev('window.geoCalls||0'),0)
 await click('预约');await wait('document.querySelector(".fd-book-heading-group")');A.equal(await ev(title),'选择门店')
 for(const w of [320,351,375,430])await snap('R66-book-no-store',w)
 await click('首页');await ready()
 await ev("window.wx={getSetting:o=>o.success({authSetting:{'scope.userLocation':false}}),getPrivacySetting:o=>o.success({needAuthorization:false}),getLocation:o=>{window.geoCalls=(window.geoCalls||0)+1;o.fail({errMsg:'auth deny'})}}")
 await click('使用当前位置选店');await wait(text('未能取得可靠位置'));A.equal(await ev(title),'选择门店')
 await ev("window.wx.getLocation=o=>{window.heldNear=()=>o.success({latitude:30,longitude:104,accuracy:6})}")
 await click('使用当前位置选店');await wait('!!window.heldNear');await click('手动选择门店');await click('选择门店：'+other)
 await ev('window.heldNear()');await wait(title+'==='+JSON.stringify(other));await click('预约')
 const view=()=>ev(`(()=>{const h=document.querySelector('.fd-book-heading-group');const title=h.querySelector('.np-store-name'),c=h.querySelector('.fd-store-chooser-button'),r=document.querySelector('.np-store-head > button');const a=h.getBoundingClientRect(),b=c.getBoundingClientRect(),d=r.getBoundingClientRect(),t=title.getBoundingClientRect();return {inside:b.right<=a.right+1,after:b.top>=t.bottom-1,gap:a.right<=d.left+1,wrap:getComputedStyle(title).whiteSpace,eyebrow:document.querySelector('.np-overline').textContent}})()`)
 for(const w of [320,351,375,430]){await snap('R66-book-long-name',w);A.deepEqual(await view(),{inside:true,after:true,gap:true,wrap:'normal',eyebrow:'预约门店'})}
 // Cold start with granted privacy+location. Browser bridge supplies only consent/GPS, never a store selection.
 await ev("sessionStorage.setItem('r66GpsMode','grant')");await visit('/pages/index/index');await wait(title+'==='+JSON.stringify(name));await wait(text('5 公里内最近的门店'));A.equal(await ev('window.geoCalls'),1)
 for(const w of [320,375,430])await snap('R66-auto-store',w)
 await ev("sessionStorage.setItem('r66GpsMode','far')");await visit('/pages/index/index');await wait(text('5 公里内暂无'));A.equal(await ev(title),'选择门店')
 await ev("sessionStorage.removeItem('r66GpsMode')");await click('手动选择门店');await click('选择门店：'+other);await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await wait(title+'==='+JSON.stringify(other))
 await click('切换门店');await click('选择门店：'+name);await wait(title+'==='+JSON.stringify(name));await ev("sessionStorage.setItem('r66GpsMode','far')")
 await visit('/pages/index/index');await wait(title+'==='+JSON.stringify(name));A.equal(await ev('window.geoCalls||0'),0)
 A.ok(!traffic.some(([method,url])=>method!=='GET'&&!url.endsWith('/wechat/exchange')))
 A.ok(!await ev("Object.entries(localStorage).some(([k,v])=>/longitude|latitude|30\\.00|104\\.00/i.test(k+v))"))
 console.log('PASS actual customer Vue+HTTP, denied, late GPS vs manual, cold authorized nearest, distant no selection, current preference wins, private-data isolation and booking title in four widths. GPS callbacks simulated, not real hardware.')
}
