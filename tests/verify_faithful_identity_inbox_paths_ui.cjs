'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function(h){const{ev,wait,click,present,snap,traffic,nap}=h,{v,H,change,dialogs}=require('./fidelity-pointer-fields.cjs')(h),phase=process.env.UI_APT_PHASE
 const frames=async n=>{for(const w of [320,375,430])await snap(n,w)}
 const phone=async()=>{const btn=v('button[open-type=getPhoneNumber]')+'[0]';await wait(btn);await ev(btn+'.dispatchEvent(new CustomEvent("getphonenumber",{detail:{code:"local-conflict-phone",errMsg:"getPhoneNumber:ok"},bubbles:true}))')}
 if(phase==='messages'){
  await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('我的');await click('消息');await wait(present('查看或刷新消息'));await click('查看或刷新消息')
  const rows=v('.fd-message-row'),readWrites=()=>traffic.filter(x=>x[0]==='POST'&&/\/messages\/\d+\/read$/.test(x[1]))
  await wait(rows+'.length===30');await click('更多消息');await wait(rows+'.length===31');await frames('CU12-second-page')
  const pk=v('.fd-message-filters picker');await change(pk+'[1]',1);await wait(H('暂无符合条件的消息'));await change(pk+'[1]',2);await wait(rows+'.length===30')
  await change(pk+'[0]',1);await wait(rows+'.length===30');await dialogs();await click('全部标记已读');await click('返回不修改');A.equal(readWrites().length,0)
  await click('全部标记已读');await ev("window.holdReceipt='/messages'");await click('确认');await wait('window.waitingReceipt===true');const dir=process.env.UI_SYNC_DIR
  fs.writeFileSync(path.join(dir,'snapshot-ready'),'after original real unread response');for(let i=0;i<180&&!fs.existsSync(path.join(dir,'new-ready'));i++)await nap(75);A.ok(fs.existsSync(path.join(dir,'new-ready')));await ev("window.holdReceipt=''")
  for(let i=0;i<220&&readWrites().length<31;i++)await nap(85)
  A.equal(readWrites().length,31);await wait(present('查看或刷新消息'));await click('查看或刷新消息');await wait(rows+'.length===1');await frames('CU12-new-remains')
 }else{
  await ev("sessionStorage.actor='local-conflict'");await click('微信一键登录');await wait(H('手机号未绑定'));await click('我的');await wait(present('绑定手机号'));await phone();await wait(present('确认换绑'))
  const writes=()=>traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/auth/wechat/rebind'));await frames('CU08-binding-conflict-'+phase)
  if(phase==='cancel'){await ev("sessionStorage.loseCancel='on'");await click('取消换绑／选择其他手机号');await wait(present('重试取消换绑'));A.ok(!await ev(present('确认换绑')));await frames('CU08-cancel-unconfirmed')
   await click('重试取消换绑');await wait(present('绑定手机号'));await wait(H('原账号绑定保持不变'));A.equal(writes().length,0);A.equal(traffic.filter(x=>x[1].endsWith('/rebind/cancel')&&x[2]===204).length,2)
  }else{
   await click('确认换绑');await wait(present('加入或开设门店'));A.equal(writes().filter(x=>x[2]===200).length,1);A.ok(!await ev(present('进入门店工作台')))
   await click('我的宠物');await wait(H('K1 豆豆'));await frames('CU36-after-real-rebind')
  }
 }
}
