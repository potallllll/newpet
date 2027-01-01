// Called only by the disposable Vue/browser fixture. No production credentials,
// no direct assignment to component state: interact with rendered controls.
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const text=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const shown=s=>'Array.from(document.querySelectorAll("button")).some(b=>b.getClientRects().length&&b.textContent.trim()==='+JSON.stringify(s)+')'
 const no=async s=>A.equal(await ev(shown(s)),false,s+' must not be shown')
 const field=async(selector,label,value)=>{
   const find='Array.from(document.querySelectorAll('+JSON.stringify(selector)+')).find(n=>n.getClientRects().length&&(n.textContent.includes('+JSON.stringify(label)+')||n.getAttribute("aria-label")==='+JSON.stringify(label)+'))'
   await wait(find);await ev(find+'.dispatchEvent(new CustomEvent("change",{bubbles:true,detail:{value:'+JSON.stringify(value)+'}}))');await nap(90)
 }
 const value=async(sel,v)=>{await wait(sel);await ev('(()=>{const e='+sel+';e.value='+JSON.stringify(v)+';e.dispatchEvent(new Event("input",{bubbles:true}));return true})()');await nap(90)}
 const appts=()=>traffic.filter(x=>x[0]==='POST'&&/\/customer\/stores\/[^/]+\/appointments$/.test(x[1]))
 const creates=()=>traffic.filter(x=>x[0]==='POST'&&x[1]==='/api/v1/customer/pets')
 const day=new Date(Date.now()+(48+8)*3600000).toISOString().slice(0,10)
 await click('预约');await no('添加宠物后继续预约');await no('重新加载宠物')
 await ev("sessionStorage.actor='local-new'");await click('微信一键登录');await wait(text('手机号未绑定'));await no('添加宠物后继续预约');await no('重新加载宠物')
 await click('我的');await click('退出登录');await wait(present('微信一键登录'));await click('预约')
 await ev("sessionStorage.actor='local-owner';sessionStorage.lag='/customer/pets';sessionStorage.losePetList='on'")
 await click('微信一键登录');await wait(text('正在读取你的宠物档案'));await no('添加宠物后继续预约');await snap('booking-pets-loading',375)
 await wait(present('重新加载宠物'));await no('添加宠物后继续预约');await snap('booking-pets-load-failure',320);await click('重新加载宠物');await wait(present('添加宠物后继续预约'))
 await field('picker','选择服务类型',1);await field('picker[mode=date]','到店日期',day);await field('picker[mode=time]','到店时间','23:50')
 await click('提交给门店确认');await wait(text('还没有添加宠物，请先添加宠物'));await snap('booking-owner-zero-pets',375)
 A.equal(appts().length,0);A.equal(await ev(text('请选择宠物及到店时间')),false);A.ok(await ev(text(day)));A.ok(await ev(text('23:50')))
 await click('添加宠物后继续预约');await wait(present('保存宠物'));await wait(text('保存宠物后会返回预约'));await snap('booking-existing-pet-editor',375,'#newpet-personal-pet-editor')
 await value('document.querySelector("#newpet-personal-pet-editor input[placeholder=宠物昵称]")','预约引导样宠')
 await ev("sessionStorage.losePetList='on'");await click('保存宠物');await wait(present('重新加载宠物'));await no('添加宠物后继续预约')
 A.equal(creates().length,1);A.equal(creates()[0][2],201);A.equal(appts().length,0);await click('重新加载宠物')
 await wait('document.querySelectorAll(".fd-pet-tile.fd-picked").length===1');A.ok(await ev('document.querySelector(".fd-pet-tile.fd-picked").textContent.includes("已选")'));A.ok(await ev(text('预约引导样宠')));A.ok(await ev(text(day)));A.ok(await ev(text('23:50')));A.ok(await ev(text('本店暂无可预约的美容项目')))
 await click('提交给门店确认');A.equal(appts().length,0);await field('picker','选择服务类型',0)
 await click('提交给门店确认');await wait(text('请为每只已选宠物选择服务项目'));await field('picker[range-key=service_item_name]','预约引导样宠',0)
 await click('提交给门店确认');await wait(text('这个时间门店休息'));A.equal(appts().length,1);A.equal(appts()[0][2],422);await wait('document.querySelector("#newpet-booking-server-feedback")?.textContent.includes("门店休息")');await snap('booking-closed-real-422',375,'#newpet-booking-server-feedback')
 await field('picker[mode=time]','到店时间','10:30');A.equal(await ev(text('这个时间门店休息')),false);await click('提交给门店确认');await wait(text('预约申请已提交'));A.deepEqual(appts().map(x=>x[2]),[422,201]);await snap('booking-saved-and-pending',375)
 await click('我的');await click('退出登录');await wait(present('微信一键登录'));await click('预约');await ev("sessionStorage.actor='local-customer'");await click('微信一键登录')
 await wait(text('请选择本次预约的宠物'));await no('添加宠物后继续预约');await click('提交给门店确认');await wait(text('请选择本次预约的宠物'));A.equal(appts().length,2)
 // Native group change payload as supplied by WeChat's checkbox-group.
 await field('checkbox-group','K1 豆豆',['910001']);await click('提交给门店确认');await wait(text('请选择到店日期。'))
 await field('picker[mode=date]','到店日期',day);await click('提交给门店确认');await wait(text('请选择到店时间。'))
 await field('picker[mode=time]','到店时间','09:30');await click('提交给门店确认');await wait(text('请为每只已选宠物选择服务项目'));await snap('booking-select-service',320)
 await field('picker','选择服务类型',2);await click('提交给门店确认');await wait(text('请选择离店日期。'));await field('picker[mode=date]','离店日期',day);await click('提交给门店确认');await wait(text('请选择离店时间。'));A.equal(appts().length,2);A.equal(creates().length,1)
 if(output)fs.writeFileSync(path.join(output,'booking-pet-receipt.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,pets_post:creates(),appointments_post:appts(),shots,traffic},null,2))
 console.log('PASS booking: guest/restricted/loading/error/confirmed-empty selected independently; owner saves one pet, restores date/time/kind after lost list read and retry; wash service checked; actual outside-hours 422 then one pending 201; selected vs missing date/time/service/boarding checkout independently diagnosed; no unintended POST.')
}
