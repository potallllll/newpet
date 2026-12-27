// Actual bundled Vue SFCs, independent local API/DB. No route-state assignments or mocked service records.
'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
module.exports=async function({ev,wait,click,present,snap,traffic,shots,output,nap}){
 const $visible=sel=>'[...document.querySelectorAll('+JSON.stringify(sel)+')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().height>0)'
 const page=()=>ev('document.body.innerText')
 const root='.fd-board-panel', row=root+' .fd-menurow', title=root+' .fd-navtitle'
 const pick=async(sel,extra='[0]')=>{const el=$visible(sel)+extra;await wait(el);await ev(el+'.click()');await nap(200)}
 const screen=async id=>{for(const width of [320,375,430])await snap(id,width)}
 await ev("sessionStorage.actor='local-owner'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'));await click('业务');await click('寄养')
 await wait($visible(row)+'.length===2');await wait($visible(row)+'.every(e=>/云团|煤球/.test(e.textContent))');await screen('ST45')
 const noPost=traffic.length
 await pick(row,'.find(e=>e.textContent.includes("云团"))')
 try{await wait($visible(root+' .fd-stay-hero')+'[0]')}catch(e){console.error('Stay open diagnostic: ',JSON.stringify({calls:traffic.slice(noPost),runtime:await ev('window.failures'),visible:(await page()).slice(0,1200)}));throw e}
 A.ok((await page()).includes('云团 · 寄养'));A.match(await page(),/40\.00/);A.ok((await page()).includes('隔离测试跟进'))
 await screen('ST47');await click('更正日价');await wait($visible(root+' input[aria-label="更正本次日价（元）"]')+'[0]');await screen('ST49')
 // Open the original corresponding sibling, not a fixture route shortcut.
 await pick(root+' button','.find(e=>e.textContent.includes("煤球")&&e.textContent.includes("在住"))')
 await wait($visible(root+' .fd-detail-title')+'.some(e=>e.textContent.includes("煤球"))');A.ok(!(await page()).includes('隔离测试跟进'));await screen('ST48')
 await click('记一次真实照护');await wait($visible(root+' .fd-care-editor')+'[0]');await screen('ST52')
 A.ok(traffic.slice(noPost).filter(t=>t[0]!=='GET').length===0)
 A.ok(traffic.slice(noPost).some(t=>/\/staff\/orders\/\d+$/.test(t[1])&&t[2]===200))
 const r={kind:'actual Vue in Chromium, real Spring/MySQL/Redis, NOT WeChat or phone',shots,traffic}
 if(output)fs.writeFileSync(path.join(output,'boarding-journey.json'),JSON.stringify(r,null,2))
 console.log('PASS original store boarding list → two sibling details, rate and care screens; no business write by navigation.')
}
