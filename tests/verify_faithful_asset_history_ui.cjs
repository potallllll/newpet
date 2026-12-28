'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic,send}){
 const phase=process.env.UI_APT_PHASE,has=x=>'document.body.innerText.includes('+JSON.stringify(x)+')',vis=x=>'[...document.querySelectorAll('+JSON.stringify(x)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)'
 const shots=async(n,sel)=>{for(const w of [320,375,430])await snap(n,w,sel)}
 const type=async(label,value)=>{const x=vis('[aria-label="'+label+'"]')+'[0]';await click('输入：'+label,x);await send('Input.dispatchKeyEvent',{type:'keyDown',key:'a',code:'KeyA',modifiers:2,windowsVirtualKeyCode:65});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'a',code:'KeyA',modifiers:2,windowsVirtualKeyCode:65})
   if(value)await send('Input.insertText',{text:value});else{await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Backspace',code:'Backspace',windowsVirtualKeyCode:8});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Backspace',code:'Backspace',windowsVirtualKeyCode:8})}
   await wait(x+'.value==='+JSON.stringify(value))}
 const pick=async(x,value)=>{await wait(x);await ev(x+".dispatchEvent(new CustomEvent('change',{detail:{value:"+JSON.stringify(value)+"},bubbles:true}))")}
 const drop=async(path)=>ev('(()=>{const old=window.uni.request;window.uni.request=async o=>{const r=await old(o);if(o.method==="POST"&&new URL(o.url).pathname.endsWith('+JSON.stringify(path)+')&&r.statusCode>=200&&r.statusCode<300){window.uni.request=old;throw Error("lost recorded success in isolated browser")};return r}})()')
 const countWrites=()=>traffic.filter(t=>t[0]==='POST'&&!t[1].includes('/auth/')).length
 await ev("sessionStorage.actor="+JSON.stringify(phase==='own'?'local-customer':'local-join'));await click('微信一键登录');await click('我的')
 if(phase==='own'){
  await click('我的钱包');await wait(has('23.60'));await click('刷新余额');await wait(has('23.60'));await click('查看余额明细')
  const lines=vis('.fd-wallet-record');await wait(lines+'.length===20');await click('更多流水');await wait(lines+'.length===21');await wait('!('+present('更多流水')+')')
  A.equal(countWrites(),0);await shots('CU45-21-original-ledgers');return
 }
 await click('进入门店工作台');await click('客户');await click('查看本店顾客：'+process.env.UI_CUSTOMER_NAME)
 await ev(`window.uni.showModal=opt=>new Promise(resolve=>{const d=document.createElement('dialog');d.textContent=opt.title+' · '+opt.content;for(const [label,confirm] of [['返回核对',false],['明确确认本次操作',true]]){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.append(b)}document.body.append(d);d.showModal()})`)
 if(phase==='coupons'){
  await click('会员资产 · 优惠券');await click('刷新持券');await wait(present('更多持券'));await click('更多持券');await wait(vis('.fd-member-coupons label.coupon-line')+'.length===21');await wait('!('+present('更多持券')+')');await click('单独赠送优惠券')
  await click('选择赠券模板');await wait(present('更多启用模板'));await click('更多启用模板');await wait(present('选择 · 本店核对券1'));await wait('!('+present('更多启用模板')+')');await click('选择 · 本店核对券1');await click('清除已选赠券');await wait('!('+present('清除已选赠券')+')')
  await click('选择 · 本店核对券21');const qty=vis('input[aria-label="赠送张数"]')+'[0]';await ev(qty+".dispatchEvent(new CustomEvent('input',{detail:{value:'2'},bubbles:true}))");await wait(has('2 张'))
  await drop('/coupons/grants');await click('确认赠券');await click('明确确认本次操作');await wait(present('核实上次删除未用券')+'||'+present('核实上次赠券'));await shots('ST25-uncertain-grant')
  await click('核实上次赠券');await wait(has('赠券已确认'));await click('减少未用券');await wait(present('更多持券'));await click('更多持券');await wait(vis('.fd-member-coupons label.coupon-line')+'.length===23')
  const selected=process.env.UI_REMOVE,check=vis('checkbox[value="'+selected+'"]')+'[0]',group=vis('.fd-member-coupons checkbox-group')+'[0]';await wait(check);await pick(group,[selected]);await click('删除所选未用券（1 张）');await click('明确确认本次操作')
  await wait(has('删除未用券已确认'));await click('历史券');await wait(present('更多持券'));await click('更多持券');await wait(has('券号 '+selected));await wait(has('已删除'));await shots('ST24-paged-removed');return
 }
 await click('顾客钱包与充值记录');await wait(present('刷新钱包'));await click('刷新钱包');await wait(has('本店可用'))
 if(phase==='recharge'){
  await click('登记充值');await type('实收本金','3.00');await type('赠送余额（选填）','0.60');await type('赠送余额或优惠券时须填写备注','离线登记回执核实')
  await pick(vis('.fd-recharge-entry picker:not([mode])')+'[0]',2);await pick(vis('.fd-recharge-entry picker[mode=date]')+'[0]',process.env.UI_CASH_DAY);await pick(vis('.fd-recharge-entry picker[mode=time]')+'[0]','10:30')
  await drop('/recharges');await click('确认登记');await wait(has('钱包到账 ¥3.60'));await click('明确确认本次操作')
  await wait(present('核实上次提交'));await wait(has('原申请：实收本金 ¥3.00'));await shots('ST21-uncertain-real-receipt');await click('核实上次提交');await wait(has('已记账 · 原充值单'));await wait(has('¥3.00'));return
 }
 await click('充值记录');const rows=vis('.fd-recharge-record');await wait(rows+'.length===20');await click('更多记录');await wait(rows+'.length===21');await wait('!('+present('更多记录')+')')
 await click('日期或顾客筛选');const filter='.fd-register-filters ';await pick(vis(filter+'picker:not([mode])')+'[0]',1);await click('查询充值记录');await wait(has('暂无符合条件的充值记录'));await wait(rows+'.length===0')
 await pick(vis(filter+'picker:not([mode])')+'[0]',3);await pick(vis(filter+'picker[mode=date]')+'[0]',process.env.UI_RECORD_DAY);await pick(vis(filter+'picker[mode=date]')+'[1]',process.env.UI_RECORD_DAY)
 await type('本店顾客联系手机号','19900000019');await click('查询充值记录');await wait(has('暂无符合条件的充值记录'));await type('本店顾客联系手机号','19900000001');await click('查询充值记录');await wait(rows+'.length===20');await click('收起筛选')
 const actual=vis('[aria-label="查看原充值 '+process.env.UI_RECHARGE+'"]')+'[0]';await wait(actual);A.ok((await ev(actual+'.innerText')).includes('录入 '+process.env.UI_RECORD_DAY));A.ok((await ev(actual+'.innerText')).includes('实际收款 '+process.env.UI_CASH_DAY+' 10:30'))
 await shots('ST22-recorded-vs-paid');await click('查看原充值 '+process.env.UI_RECHARGE);await wait(has('登记录入时间'));await wait(has('离线登记回执核实'));await click('关闭详情');await wait(rows+'.length===20');A.equal(countWrites(),0)
}
