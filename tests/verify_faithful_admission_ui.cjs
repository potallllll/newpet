'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const mode=process.env.UI_APT_PHASE,b=process.env.UI_ADMIT_LOCAL,at=process.env.UI_ADMIT_AT,end=process.env.UI_ADMIT_END
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)',has=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const ch=async(el,value)=>{await wait(el);await ev(el+'.dispatchEvent(new CustomEvent("change",{detail:{value:'+JSON.stringify(value)+'},bubbles:true}))')}
 const typ=async(el,value)=>{await wait(el);await ev(el+'.value='+JSON.stringify(value)+';'+el+'.dispatchEvent(new Event("input",{bubbles:true}))')}
 const form=v('.fd-admission-petform')+'[0]',find=q=>form+'.querySelector('+JSON.stringify(q)+')'
 const group=txt=>v('.fd-admission-petform checkbox-group')+'.find(e=>e.textContent.includes('+JSON.stringify(txt)+'))'
 const shots=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const saves=()=>traffic.filter(t=>t[0]==='POST'&&(/\/staff\/boarding-orders$|\/staff\/appointments\/\d+\/convert$/.test(t[1])))
 const clock=async(label,stamp)=>{const el=v('.fd-admission-petform .fd-clock')+'.find(e=>e.innerText.includes('+JSON.stringify(label)+'))';await ch(el+'.querySelector("picker[mode=date]")',stamp.slice(0,10));await ch(el+'.querySelector("picker[mode=time]")',stamp.slice(11,16));await ch(el+'.querySelector("picker:not([mode])")',Number(stamp.slice(17,19)))}
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'))
 if(mode==='walkin'){
  await click('快捷入口');await click('寄养入住');await click('查看本店顾客：K1 测试顾客');await wait(present('查同次到店预约'))
  const packet=v('.fd-directory checkbox-group')+'.find(e=>e.textContent.includes("小岚"))';await ch(packet,['910001',b])
  const arrDay=v('.fd-directory picker[mode=date]')+'[0]',arrTime=v('.fd-directory picker[mode=time]')+'[0]';await ch(arrDay,at.slice(0,10));await ch(arrTime,at.slice(11,16))
  await ev("window.holdReceipt='/staff/appointments/match'");await click('查同次到店预约');await wait('window.waitingReceipt===true')
  await ch(arrTime,at.slice(11,16)==='15:09'?'15:10':'15:09');await ch(arrTime,at.slice(11,16));await ev("window.holdReceipt=''");await wait('!window.waitingReceipt')
  A.ok(!await ev(has('未找到对应的已确认预约')),'expired match cannot publish a false absence after A/B/A change')
  await click('查同次到店预约');await wait(has('未找到对应的已确认预约'));await click('为所选宠物办理现场寄养');await wait(present('确认办理实际入住'))
  await click('定位入住资料：K1 豆豆 · 910001');await wait(form+'.innerText.includes("K1 豆豆")');await shots('ST46-empty')
  await clock('实际入住',at);await clock('预计离店',end);await typ(find('input[aria-label="本宠协商日价（元，须大于 0）"]'),'45.25');await ch(find('picker[aria-label=入住检查]'),1);await ch(group('决定接收'),['yes'])
  await click('确认办理实际入住');await wait(form+'.innerText.includes("小岚")');A.equal(saves().length,0)
  await clock('实际入住',at);await clock('预计离店',end);const rate=find('input[aria-label="本宠协商日价（元，须大于 0）"]');await typ(rate,'62.50')
  await ch(find('picker[aria-label=入住检查]'),3);await ch(group('决定接收'),['yes']);await click('确认办理实际入住');await wait(has('请填写现场沟通说明'));A.equal(saves().length,0)
  await typ(find('textarea[aria-label^=异常或无法检查]'),'已与主人核对当次入住情况');await typ(find('input[aria-label="安置位置（选填）"]'),'B-02')
  await ch(group('主粮'),['food','bowl']);await ch(v('.fd-admission-petform picker')+'.find(e=>e.innerText.includes("健康资料"))',3)
  await typ(find('textarea[aria-label^=特殊照护]'),'当次主人说明，仅本次记录');await shots('ST46');for(const w of [320,375,430])await snap('ST46-inspection',w,'.fd-admission-petform:not(.fd-off) textarea[aria-label^=特殊照护]');await ev("window.holdReceipt='/staff/appointments/match'")
  await click('确认办理实际入住');await wait('window.waitingReceipt===true');await typ(rate,'68.50');await ev("window.holdReceipt=''")
  await wait(has('入住资料已变化'));A.equal(saves().length,0);for(const w of [320,375,430])await snap('ST46-recheck',w,'.fd-admission-petform:not(.fd-off) input[aria-label^=本宠协商日价]');await click('确认办理实际入住');await wait(has('已办理实际入住'))
  A.deepEqual(saves().map(t=>t[2]),[201]);A.equal(traffic.filter(t=>t[0]!=='GET'&&t[1].includes('/media/')).length,0)
 }else{
  await click('业务');await click('预约管理');await ch(v('.fd-schedule picker')+'[0]',1)
  const row=v('.fd-schedule .fd-appt-row')+'.find(e=>e.innerText.includes("寄养"))';await wait(row);await click('打开松果和柏叶的已确认寄养原预约',row);await wait('document.querySelector("#staff-appointment .fd-visit-id")?.textContent==='+JSON.stringify(process.env.UI_ADMIT_APT));await click('从本预约办理实际入住');await wait(present('确认办理实际入住'))
  await click('定位入住资料：柏叶 · '+process.env.UI_ADMIT_DECLINE_LOCAL);await ch(find('picker[aria-label=入住检查]'),2);await typ(find('textarea[aria-label^=异常或无法检查]'),'本次现场已沟通，不予接收');await ch(group('不接收本宠'),['declined'])
  await wait(present('记录不接收并取消整笔预约'));A.ok(!await ev(present('确认办理实际入住')));await shots('ST46-decline')
  await ev(`window.uni.showModal=o=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=o.content;for(const [label,confirm] of [['再核对',false],['确认取消此预约',true]]){const b=document.createElement('button');b.style.minWidth='65px';b.style.minHeight='44px';b.textContent=label;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
  const cancels=()=>traffic.filter(t=>t[0]==='POST'&&t[1].endsWith('/appointments/'+process.env.UI_ADMIT_APT+'/cancel'));await click('记录不接收并取消整笔预约');await click('再核对');A.equal(cancels().length,0)
  await click('记录不接收并取消整笔预约');await click('确认取消此预约');await wait(has('已取消'));A.equal(cancels().length,1);A.equal(saves().length,0)
 }
}
