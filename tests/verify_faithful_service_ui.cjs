'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const phase=process.env.UI_APT_PHASE,id=process.env.UI_SVC_ID
 const v=s=>'Array.from(document.querySelectorAll('+JSON.stringify(s)+')).filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const choose=async p=>{await wait(p);await ev(p+'.click()');await nap(230)}
 const pick=async(p,value)=>{await wait(p);await ev(p+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))');await nap(100)}
 const fill=async(p,value)=>{await wait(p);await ev(p+'.value='+JSON.stringify(value)+';'+p+".dispatchEvent(new Event('input',{bubbles:true}))");await nap(70)}
 const mobile=async s=>{for(const w of [320,375,430])await snap(s,w)}
 if(phase==='customer-home'){
  await ev("sessionStorage.actor='local-customer'");await click('微信一键登录')
  const card=v('.fd-current .fd-service-card')+'.find(e=>e.innerText.includes("K1 豆豆") && e.innerText.includes("洗护中"))';await wait(card);await mobile('CU01')
  const pre=traffic.length;await choose(card+'.querySelector(".fd-card-actions button")');await wait(v('#own-service')+'[0]')
  A.ok((await ev('document.querySelector("#own-service").innerText')).includes('K1 豆豆'))
  A.ok(traffic.slice(pre).some(x=>x[0]==='GET'&&x[1].endsWith('/service-records/'+id)&&x[2]===200))
  A.equal(traffic.slice(pre).filter(x=>x[0]==='POST').length,0);await mobile('CU20')
  if(output)fs.writeFileSync(path.join(output,'service-customer-home.json'),JSON.stringify({scope:'cold customer sees real started pet from homepage, active-result read only',shots,traffic},null,2));return
 }
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'))
 if(['edit','reopen'].includes(phase)){
  await click('业务');await click('洗美');await click('历史');await wait(v('.fd-service-list-row')+'.some(e=>e.innerText.includes("K1 豆豆"))')
  if(phase==='edit'){
   A.equal(await ev(v('.fd-work-head')+'.length'),0);A.equal(await ev(v('.staff-nav')+'.length'),0)
   await mobile('ST33');const shortcutFrom=traffic.length
   for(const mode of ['临时开单','会员开单']){await click(mode);await wait(present('返回快捷入口'));await click('返回快捷入口');await click('业务');await click('洗美');await click('历史');await wait(v('.fd-service-list-row')+'.some(e=>e.innerText.includes("K1 豆豆"))')}
   A.equal(traffic.slice(shortcutFrom).filter(t=>!['GET','HEAD'].includes(t[0])).length,0)
   await click('查询与筛选');await wait('document.querySelector(".fd-wash-query")?.innerText.includes("有记录")');await mobile('ST34');await click('编辑查询条件');const navFrom=traffic.length
   // Both original related queries are still reachable from the legal filter context and return to the exact wash list.
   for(const label of ['寄养管理','已离店待结（无须先挂单）']){await click(label);await wait(v('.fd-board-panel .fd-navtitle')+'[0]');await click('返回寄养上一级');await wait(present('收起筛选'))}
   A.ok(traffic.slice(navFrom).some(t=>t[0]==='GET'&&t[1].endsWith('/staff/boardings')&&t[2]===200));A.equal(traffic.slice(navFrom).filter(t=>t[0]!=='GET').length,0)
   const filters='.fd-records-surface .fd-card',field=(start)=>v(filters+' picker')+'.find(e=>e.innerText.trim().startsWith('+JSON.stringify(start)+'))'
   const today=new Date(Date.now()+8*3600e3).toISOString().slice(0,10)
   const from=new Date(Date.now()+8*3600e3-864e5).toISOString().slice(0,10)
   const noResult='document.querySelector(".fd-records-surface")?.innerText.includes("暂无记录")'
   const input=v(filters+' input[aria-label="顾客手机号（选填）"]')+'[0]'
   // Existing original filters: non-matching synthetically chosen contact cannot disclose another customer.
   await pick(field('洗美历史'),3);await fill(input,'19900000000');await click('查询');await wait(noResult)
   await fill(input,'');await pick(field('结算状态'),1);await pick(field('开始日期'),from);await pick(field('结束日期'),today)
   await pick(field('业务类型'),1);await pick(field('服务状态'),2);await click('查询');await wait(noResult)
   const answer=(state)=>'performance.getEntriesByType("resource").some(e=>{const u=new URL(e.name);return u.pathname.endsWith("/staff/service-records")&&u.searchParams.get("payment_status")==="unpaid"&&u.searchParams.get("view")==="history"&&u.searchParams.get("service_type")==="wash"&&u.searchParams.get("service_internal_status")==='+JSON.stringify(state)+'&&u.searchParams.get("date_from")==='+JSON.stringify(from)+'&&u.searchParams.get("date_to")==='+JSON.stringify(today)+'})'
   await wait(answer('cancelled'));await pick(field('服务状态'),1);await click('查询');await wait(v('.fd-service-list-row')+'.some(e=>e.innerText.includes("K1 豆豆"))');await wait(answer('completed'))
   await click('清除日期');await click('查询');await wait(v('.fd-service-list-row')+'.some(e=>e.innerText.includes("K1 豆豆"))');A.equal(traffic.slice(navFrom).filter(t=>t[0]!=='GET').length,0)
   await click('收起筛选')}

  await choose(v('.fd-service-list-row')+'.find(e=>e.innerText.includes("K1 豆豆"))')
 }else{await choose(v('.fd-desktop .fd-menurow')+'.find(e=>e.innerText.includes("服务 '+id+' ·"))')}
 await wait(v('#staff-service')+'[0]?.dataset.serviceId==='+JSON.stringify(id));const from=traffic.length
 async function photoNext(expected){
  const mark=traffic.length
  await click('护理照片');await wait(present('保存并进入下一步'))
  const cta=v('#staff-service .fd-photo-next')+'[0]'
  await wait(cta);A.ok(await ev(cta+'.getBoundingClientRect().height>=44'))
  A.ok(await ev('Math.abs(innerHeight-'+cta+'.getBoundingClientRect().bottom)<42'))
  A.ok(await ev(v('#staff-service .fd-photo-next-bar .fd-muted')+'[0].innerText.includes("照片选填")'))
  if(expected==='完成前复检'){
   await ev("window.uni.chooseImage=async()=>({tempFilePaths:['synthetic-local-draft.jpg']})")
   const select=v('#staff-service .fd-photo-pair button')+'.find(e=>e.innerText.trim()==="选图")'
   await choose(select);await wait(v('#staff-service .fd-photo-next-bar .fd-muted')+'[0].innerText.includes("本次暂存 1 张，未上传")')
  }
  await mobile('ST39-next-'+expected)
  await click('保存并进入下一步')
  await wait(v('#staff-service .fd-navtitle')+'[0].innerText.includes('+JSON.stringify(expected)+')')
  A.equal(traffic.slice(mark).filter(t=>t[0]!=='GET').length,0,'navigation-only, no media write or lifecycle change')
  A.equal(await ev(v('#staff-service .fd-photo-next')+'.length'),0)
  if(expected==='完成前复检'){
   await click('返回服务上一级');await click('护理照片');await wait(v('#staff-service .fd-photo-next-bar .fd-muted')+'[0].innerText.includes("本次暂存 1 张，未上传")')
   const remove=v('#staff-service .fd-photo-pair button')+'.find(e=>e.innerText.trim()==="移除")'
   await choose(remove);await wait(v('#staff-service .fd-photo-next-bar .fd-muted')+'[0].innerText.includes("照片选填")')
   await click('保存并进入下一步');await wait(v('#staff-service .fd-navtitle')+'[0].innerText.includes("完成前复检")')
   A.equal(traffic.slice(mark).filter(t=>t[0]!=='GET').length,0,'synthetic picker draft survives navigation, remove before completion; no uploads')
  }
 }
 if(phase==='start'){
  await photoNext('服务前检查');await mobile('ST38');await click('开始服务');await wait('document.body.innerText.includes("六项洗前检查")')
  const p=v('#staff-service .fd-check-card picker');A.equal(await ev(p+'.length'),6)
  for(let i=0;i<6;i++)await pick(p+'['+i+']',i===2?1:0)
  await fill(v('#staff-service input[placeholder="检查情况（必填）"]')+'[0]','与主人当面核对眼周情况')
  await click('开始服务');await wait('document.body.innerText.includes("确认主人同意继续")');A.equal(traffic.slice(from).filter(x=>x[0]==='POST').length,0)
  await pick(v('#staff-service .fd-check-card picker')+'[6]',0);await mobile('ST38-checked');await click('开始服务')
  await wait(present('完成前复检'));await mobile('ST36')
 }else if(phase==='care'){
  await click('服务前检查记录');await wait('document.body.innerText.includes("眼周分泌物")');await click('返回服务上一级');await photoNext('完成前复检');await click('返回服务上一级');A.ok(!traffic.slice(from).some(x=>x[1].includes('/media/')))
  await click('追加护理');const project=v('#staff-service picker[range-key="service_item_name"]')+'[0]';await pick(project,0);await wait(v('#staff-service input[aria-label="护理项目原价（元）"]')+'[0]?.value==="15.00"');await wait('document.body.innerText.includes("K1 豆豆") && document.body.innerText.includes("¥95.00")');await mobile('ST37')
  await click('加入原单');await wait(present('完成前复检'))
  await click('追加护理');await pick(project,0);await wait('document.body.innerText.includes("本宠原单已有此护理")')
  await click('加入原单');await wait('document.body.innerText.includes("不能重复追加")');await mobile('ST37-already')
  await click('返回服务上一级')
 }else if(phase==='finish'){
  await click('完成前复检');await click('完成服务');await wait('document.body.innerText.includes("请确认复检结果")');A.equal(traffic.slice(from).filter(x=>x[0]==='POST').length,0)
  await pick(v('.fd-finish-form picker')+'[0]',1);await wait('document.body.innerText.includes("请确认复检结果")');A.equal(traffic.slice(from).filter(x=>x[0]==='POST').length,0)
  await pick(v('.fd-finish-form picker')+'[0]',0);await wait('!document.body.innerText.includes("请确认复检结果")');await fill(v('#staff-service textarea[aria-label="服务小结（选填）"]')+'[0]','梳理完毕，请关注眼周');await mobile('ST40')
  await click('完成服务');await wait(present('更正普通说明'));await wait('document.body.innerText.includes("K1 豆豆") && document.body.innerText.includes("梳理完毕，请关注眼周")');await mobile('ST35');await click('本次结算')
  await wait(v('#staff-settlement')+'[0]');A.ok((await ev('document.querySelector("#staff-settlement").innerText')).includes('完成本单业务并确认应收后'))
  A.ok(!await ev(present('确认免单')));A.equal(traffic.slice(from).filter(x=>x[1].endsWith('/payments')&&x[0]==='POST').length,0)
  const sibling=process.env.UI_SIBLING_ID;await click('查看服务 #'+sibling);await wait(v('#staff-service')+'[0]?.dataset.serviceId==='+JSON.stringify(sibling))
  await wait(present('服务前检查'));await click('返回服务上一级');await wait(present('查看服务 #'+sibling))
  await click('返回原单上一级');await wait(present('更正普通说明'));A.equal(await ev(v('#staff-service')+'[0].dataset.serviceId'),id)
 }else if(phase==='edit'){
  await photoNext('更正普通说明');await fill(v('#staff-service textarea[aria-label="更正普通说明（可清空）"]')+'[0]','已复核普通说明');await mobile('ST41');await click('保存普通说明或补图');await wait(present('更正普通说明'))
 }else{
  await click('核对重新处理条件');const reason=v('#staff-service textarea[aria-label="重新处理原因（选填）"]')+'[0]'
  await wait(reason);A.equal(await ev(v('#staff-service input[aria-label="操作原因（选填）"]')+'.length'),0,'only the visible pane owns the reason field')
  await fill(reason,'同宠原单重新核对');await mobile('ST42')
  const cta=present('重新处理');await wait(cta);A.equal(await ev(cta+'.innerText.trim()'),'确认重新处理');A.ok(await ev('Math.abs(innerHeight-'+cta+'.getBoundingClientRect().bottom)<42'),'bottom primary CTA');A.ok(await ev(reason+'.getBoundingClientRect().height>=90'),'multiline voluntary reason')
  await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.title;for(const [label,confirm] of [['暂不重新处理',false],['确认本宠重新处理',true]]){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
  await click('重新处理');await click('暂不重新处理');A.equal(traffic.slice(from).filter(x=>x[0]==='POST').length,0);await click('重新处理');await click('确认本宠重新处理');await wait(present('完成前复检'))
 }
 A.equal(traffic.slice(from).filter(x=>['POST','PATCH'].includes(x[0])&&x[1].includes('/service-records/'+id+'/')&&x[2]>=200&&x[2]<300).length,1)
 if(output)fs.writeFileSync(path.join(output,'service-'+phase+'.json'),JSON.stringify({scope:'actual Vue/browser, authorized temporary staff, real service; media state presentation only',shots,traffic},null,2))
}
