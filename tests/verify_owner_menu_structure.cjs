// Verify source structure as Vue actually parses it. Classes/decorative symbols
// are not permissions. E1's live owner and employee requests remain the authoritative tests.
const assert=require('node:assert/strict'),{parse}=require('@vue/compiler-dom')
const compact=s=>String(s||'').replace(/\s/g,'')
const cond=n=>compact(n?.props?.find(p=>p.type===7&&p.name==='if')?.exp?.content)
const attr=(n,k)=>n?.props?.find(p=>p.type===6&&p.name===k)?.value?.content
const dir=(n,k,arg)=>compact(n?.props?.find(p=>p.type===7&&p.name===k&&p.arg?.content===arg)?.exp?.content)
const words=n=>n.type===2?n.content.trim():(n.children||[]).map(words).join('')
function check(markup){
 const root=parse(markup),hits=[]
 function walk(n,anc){if(n.type===1&&n.tag==='StaffPerformance')hits.push({n,anc});for(const child of n.children||[])walk(child,[...anc,n])}
 walk(root,[]);assert.equal(hits.length,2,'one store aggregate and one personal instance required')
 const store=hits.filter(x=>attr(x.n,'surface')==='store'),me=hits.filter(x=>attr(x.n,'surface')==='me')
 assert.equal(store.length,1,'unique store surface required');assert.equal(me.length,1,'unique personal surface required')
 const entry=store[0].n,anc=store[0].anc,owner=anc.at(-1)
 assert.equal(cond(owner),"staffTab==='me'&&context.staff_context.role_key==='merchant_owner'",'store statistics must remain directly inside the owner-only My menu')
 assert.ok(anc.some(x=>cond(x)==="phase==='ready'&&context?.staff_context"),'effective verified staff context required')
 assert.equal(cond(me[0].n),"staffTab==='me'",'personal surface on My only')
 assert.equal(dir(entry,'bind','api'),'api');assert.equal(dir(entry,'on','order'),'openQuickOrder')
 const family=owner.children.filter(x=>x.type===1)
 const head=family.findIndex(x=>x.tag==='view'&&(attr(x,'class')||'').split(/\s+/).includes('heading')&&words(x)==='老板管理')
 assert.equal(head,0,'owner heading must label the management group')
 const named=(label)=>family.findIndex(x=>x.tag==='button'&&words(x)===label)
 const order=[head,named('营业与预约设置'),named('服务项目'),named('员工管理'),family.indexOf(entry),named('优惠券管理')]
 assert.ok(order.every((x,i)=>x>=0&&(!i||x>order[i-1])),'existing owner settings must follow 10d menu order')
}
module.exports=function verify(markup){
 check(markup)
 assert.throws(()=>check(markup.replaceAll("context.staff_context.role_key==='merchant_owner'","true")),/owner-only/)
 assert.throws(()=>check(markup.replace('surface="store"','surface="me"')),/unique store/)
 assert.throws(()=>check(markup.replace('老板管理','错误分组')),/owner heading/)
}
