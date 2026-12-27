// Actual bundled Vue SFCs, independent local API/DB. No route-state assignments or mocked service records.
'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const $visible=sel=>'[...document.querySelectorAll('+JSON.stringify(sel)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().height>0)'
 const page=()=>ev('document.body.innerText')
 const root='.fd-board-panel', row=root+' .fd-stay-row', title=root+' .fd-navtitle'
 const pick=async(sel,extra='[0]')=>{const el=$visible(sel)+extra;await wait(el);await ev(el+'.click()');await nap(200)}
 const elEvent=async(el,value)=>{await wait(el);await ev(el+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))');await nap(150)}
 const clockPicker=(label,sub)=>$visible(root+' .fd-check-facts .fd-clock')+'.find(e=>e.querySelector(".fd-field-label")?.textContent.includes('+JSON.stringify(label)+')).querySelector('+JSON.stringify(sub)+')'
 const snapAt=async(id,selector)=>{for(const width of [320,375,430])await snap(id,width,selector)}
 const screen=async id=>{for(const width of [320,375,430])await snap(id,width)}
 await ev("sessionStorage.actor='local-owner'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'));await click('业务');await click('寄养')
 if(process.env.UI_BOARDING_PHASE==='resolve'){
  await click('已离店待结');await wait($visible(row)+'.length===1&&'+$visible(row)+'[0].textContent.includes("云团")');await pick(row)
  await wait('document.body.innerText.includes("异常待处理")');await click('更正此条')
  await wait($visible(root+' .fd-incident-original')+'[0].innerText.includes("待处理")');A.ok(!await ev($visible(root+' .fd-incident-original')+'[0].innerText.includes("暂未联系")'))
  const flag=$visible(root+' .fd-care-editor label')+'.find(e=>e.textContent.includes("已实际处理")).querySelector("switch")'
  await elEvent(flag,true);const field=$visible(root+' textarea[aria-label="填写实际处理结果"]')+'[0]';await wait(field)
  const from=traffic.length;await click('保存本宠这一次照护');await wait('document.body.innerText.includes("请填写实际处理结果")')
  A.equal(traffic.slice(from).filter(x=>x[0]==='PUT').length,0)
  await ev(field+".value='已核对现场情况并完成处理';"+field+".dispatchEvent(new Event('input',{bubbles:true}))")
  await wait('!document.body.innerText.includes("请填写实际处理结果")');A.equal(traffic.slice(from).filter(x=>x[0]==='PUT').length,0)
  await snapAt('ST53-handling',root+' textarea[aria-label="填写实际处理结果"]');await click('保存本宠这一次照护')
  await wait('document.body.innerText.includes("已核对现场情况并完成处理") && '+$visible(root+' .fd-stay-hero')+'[0]')
  A.equal(traffic.slice(from).filter(x=>x[0]==='PUT'&&x[1].includes('/care-events/')&&x[2]===200).length,1)
  if(output)fs.writeFileSync(path.join(output,'boarding-actual-resolution.json'),JSON.stringify({native_wechat:false,shots,traffic},null,2));return
 }
 if(process.env.UI_BOARDING_PHASE==='correction'){
  await click('已离店待结');await wait($visible(row)+'.length===1&&'+$visible(row)+'[0].textContent.includes("云团")')
  await pick(row);await click('更正本批实际时间');await wait($visible(root+' .fd-check-facts')+'[0]')
  A.equal(await ev($visible(root+' .fd-checkout-check checkbox-group')+'.length'),0)
  A.match(await page(),/首次确认 \d{4}-\d{2}-\d{2}/);A.ok((await page()).includes('更正说明（选填）')&&(await page()).includes('不登记收款'))
  const d=clockPicker('实际入住','picker[mode=date]');const before=await ev(d+".textContent.match(/\\d{4}-\\d{2}-\\d{2}/)[0]");const old=new Date(before+'T12:00:00Z');old.setUTCDate(old.getUTCDate()-1)
  await elEvent(d,old.toISOString().slice(0,10));await screen('ST51');await snapAt('ST51-amount',root+' .fd-check-totals')
  await click('确认更正原批实际时间');await wait($visible(root+' .fd-stay-hero')+'[0]')
  A.equal(traffic.filter(x=>['PATCH','POST'].includes(x[0])&&x[1].endsWith('/boarding-times')&&x[2]===200).length,1)
  if(output)fs.writeFileSync(path.join(output,'boarding-correction.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,shots,traffic},null,2));return
 }
 await wait($visible(row)+'.length===2');await wait($visible(row)+'.every(e=>/云团|煤球/.test(e.textContent))');await screen('ST45')
 const noPost=traffic.length
 await pick(row,'.find(e=>e.textContent.includes("云团"))')
 try{await wait($visible(root+' .fd-stay-hero')+'[0]')}catch(e){console.error('Stay open diagnostic: ',JSON.stringify({calls:traffic.slice(noPost),runtime:await ev('window.failures'),visible:(await page()).slice(0,1200)}));throw e}
 A.ok((await page()).includes('云团 · 寄养'));A.match(await page(),/40\.00/);A.ok((await page()).includes('隔离测试跟进'))
 await screen('ST47')
 await ev("window.uni.showModal=async()=>({confirm:true,cancel:false})")
 await click('更正此条');await wait($visible(root+' .fd-incident-original')+'[0]');await wait($visible(root+' .fd-care-editor')+'[0]');A.ok(await ev($visible(root+' .fd-incident-original')+'[0].innerText.includes("隔离测试跟进")'));await screen('ST53');await click('核对或更正原照护内容');await wait($visible(root+' .fd-care-editor picker[range]')+'[0]')
 await snapAt('ST53-visibility',root+' .fd-care-editor picker[range]')
 await click('返回寄养上一级');await wait($visible(root+' .fd-stay-hero')+'[0]');await click('更正日价');await wait($visible(root+' input[aria-label="更正本次日价（元）"]')+'[0]');await screen('ST49')
 A.ok((await page()).includes('本次整段日价'));A.ok(!(await page()).includes('本宠照护时间轴'))
 await click('返回寄养上一级');await wait($visible(root+' .fd-stay-hero')+'[0]')
 // Open the original corresponding sibling, not a fixture route shortcut.
 await pick(root+' button','.find(e=>e.textContent.includes("煤球")&&e.textContent.includes("在住"))')
 await wait($visible(root+' .fd-detail-title')+'.some(e=>e.textContent.includes("煤球"))');A.ok(!(await page()).includes('隔离测试跟进'));await screen('ST48')
 await click('核对本次实际接走的宠物');await wait($visible(root+' .fd-checkout-check')+'[0]');await screen('ST50-empty')
 A.ok((await page()).includes('已选 0 / 2 只'));A.equal(await ev($visible(root+' .fd-check-facts')+'.length'),0)
 A.ok(await ev($visible(root+' .fd-checkout-check .fd-board-bar button')+'[0].disabled'))
 await ev("window.uni.showModal=async()=>({confirm:true,cancel:false})");await click('返回寄养上一级')
 await wait($visible(root+' .fd-detail-title')+'.some(e=>e.textContent.includes("煤球"))')
 await click('记一次真实照护');await wait($visible(root+' .fd-care-editor')+'[0]');await screen('ST52');await snapAt('ST52-visibility',root+' .fd-care-editor .np-area')
 A.ok(traffic.slice(noPost).filter(t=>t[0]!=='GET').length===0)
 A.ok(traffic.slice(noPost).some(t=>/\/staff\/orders\/\d+$/.test(t[1])&&t[2]===200))
 // Assert persisted writes separately from read-only navigation.
 await click('喂食');const area=$visible(root+' textarea[aria-label="简短说明（选填）"]')+'[0]'
 await ev(area+".value='仅本店的云端验收照护';"+area+".dispatchEvent(new Event('input',{bubbles:true}))")
 await click('保存本宠这一次照护');await wait('document.body.innerText.includes("仅本店的云端验收照护") && '+$visible(root+' .fd-stay-hero')+'[0]')
 await click('更正日价')
 const price=$visible(root+' input[aria-label="更正本次日价（元）"]')+'[0]';await ev(price+".value='42.50';"+price+".dispatchEvent(new Event('input',{bubbles:true}))")
 const why=$visible(root+' textarea[aria-label="调价原因（选填）"]')+'[0]';await wait(why);await ev(why+".value='已核对本宠整次实际约定日价';"+why+".dispatchEvent(new Event('input',{bubbles:true}))");
 await click('更正本宠整次日价');await wait($visible(root+' .fd-stay-hero')+'.some(e=>e.textContent.includes("42.50"))')
 await click('返回寄养上一级');await wait($visible(row)+'.length===2');await pick(row,'.find(e=>e.textContent.includes("云团"))')
 await click('核对本次实际接走的宠物');const grp=$visible(root+' .fd-checkout-check checkbox-group')+'.find(e=>e.textContent.includes("云团"))'
 await elEvent(grp,['yes']);await wait($visible(root+' .fd-check-facts')+'.length===1')
 A.ok((await page()).includes('已选 1 / 2 只')&&(await page()).includes('主粮、碗'))
 const at=clockPicker('实际离店','picker:not([mode])');await elEvent(at,0)
 await screen('ST50');await snapAt('ST50-amounts',root+' .fd-check-totals')
 A.ok((await page()).includes('基础费 ¥'));A.ok(/预计应收\s*¥[1-9]/.test(await page()))
 await click('确认已接走并保存本批应收');await wait(present('更正本批实际时间'))
 A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/boarding-checkouts')&&x[2]===201).length,1)
 A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/payments')).length,0)
 A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/care-events')&&x[2]===201).length,1)
 A.equal(traffic.filter(x=>['PATCH','POST'].includes(x[0])&&x[1].endsWith('/daily-rate')&&x[2]===200).length,1)
 const r={kind:'actual Vue in Chromium, real Spring/MySQL/Redis, NOT WeChat or phone',shots,traffic}
 if(output)fs.writeFileSync(path.join(output,'boarding-journey.json'),JSON.stringify(r,null,2))
 console.log('PASS original store boarding list → two sibling details, rate and care screens; no business write by navigation.')
}
