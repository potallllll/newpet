'use strict'
const A=require('node:assert/strict')
module.exports=async function({ev,wait,click,present,snap,traffic}){
 const mode=process.env.UI_APT_PHASE,id=process.env.UI_STOP_ID,oid=process.env.UI_STOP_ORDER
 const v=q=>'[...document.querySelectorAll('+JSON.stringify(q)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0)',has=s=>'document.body.innerText.includes('+JSON.stringify(s)+')'
 const frames=async name=>{for(const w of [320,375,430])await snap(name,w)}
 const field=async(q,val)=>{const e=v(q)+'[0]';await wait(e);await ev(e+'.value='+JSON.stringify(val)+';'+e+'.dispatchEvent(new Event("input",{bubbles:true}))')}
 const writes=(end)=>traffic.filter(t=>t[0]!=='GET'&&t[1].endsWith(end))
 await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'))
 if(mode==='price'){
  await click('业务');await click('洗美');await click('历史');const target=v('.fd-service-list-row')+'.find(e=>e.innerText.includes("K1 豆豆"))';await wait(target);await ev(target+'.click()')
  await wait(v('#staff-service')+'.some(e=>e.innerText.includes("已中止"))');await click('明确中止费用');await wait(has('只核对原整单实际应收'))
  const q='input[aria-label="新的整单或本批应收"]';A.equal(await ev(v(q)+'[0].value'),'','uncommitted draft may not survive separate session')
  await click('核对中止费用');await wait(has('请填写新的应收金额'));A.equal(writes('/receivable').length,0)
  await field(q,'38.00');await wait('!'+has('请填写新的应收金额'));await frames('ST44');await click('核对中止费用');await wait(has('¥38.00'));await wait(present('确认费用，不收款'));await frames('ST44-review')
  A.equal(writes('/receivable').length,0);await click('确认费用，不收款');await wait(has('38.00'));A.equal(writes('/receivable').filter(t=>t[2]===200).length,1)
 }else{
  await click('查看洗护或护理服务：'+id);await wait(has('原单 '+oid));await click('中止服务');await wait(present('确认本次中止'))
  await ev(`window.uni.showModal=opts=>new Promise(resolve=>{const d=document.createElement('dialog');d.setAttribute('aria-label','本地宿主确认框');d.textContent=opts.content;for(const [label,confirm] of [[opts.cancelText||'取消',false],[opts.confirmText||'确定',true]]){const b=document.createElement('button');b.textContent=label;b.style.minHeight='44px';b.style.minWidth='64px';b.onclick=()=>{d.close();d.remove();resolve({confirm})};d.appendChild(b)}document.body.appendChild(d);d.showModal()})`)
  if(mode==='stop'){
   await field('textarea[aria-label="中止说明（选填）"]','返回则不应保存');await click('返回服务上一级');A.equal(writes('/interrupt').length,0)
   await click('中止服务');A.equal(await ev(v('textarea[aria-label="中止说明（选填）"]')+'[0].value'),'')
   await field('input[aria-label=中止后实际应收草稿]','38.00');await frames('ST43')
  }else{A.equal(await ev(v('input[aria-label=中止后实际应收草稿]')+'.length'),0);await frames('ST43-multi')}
  await click('确认本次中止');await click('再核对');A.equal(writes('/interrupt').length,0)
  await click('确认本次中止');await click('确认中止')
  if(mode==='stop'){await wait(has('只核对原整单实际应收'));A.equal(await ev(v('input[aria-label="新的整单或本批应收"]')+'[0].value'),'38.00');await frames('ST44-uncommitted-draft')}
  else{await wait(present('明确中止费用'));await click('明确中止费用');await wait(has('同单仍有服务待办'));A.ok(!await ev(present('确认费用，不收款')))}
  A.equal(writes('/interrupt').filter(t=>t[2]===200&&t[1].endsWith('/'+id+'/interrupt')).length,1);A.equal(writes('/receivable').length,0)
 }
 A.equal(traffic.filter(t=>t[0]!=='GET'&&/\/(payments|waive|complete|refunds)$/.test(t[1])).length,0)
}
