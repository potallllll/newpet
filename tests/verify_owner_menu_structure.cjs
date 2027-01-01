// Verify source structure as Vue actually parses it. Classes/decorative symbols
// are not permissions. E1's live owner and employee requests remain the authoritative tests.
const assert=require('node:assert/strict'),{parse}=require('@vue/compiler-dom')
const compact=s=>String(s||'').replace(/\s/g,'')
const cond=n=>compact(n?.props?.find(p=>p.type===7&&p.name==='if')?.exp?.content)
const attr=(n,k)=>n?.props?.find(p=>p.type===6&&p.name===k)?.value?.content
const dir=(n,k,arg)=>compact(n?.props?.find(p=>p.type===7&&p.name===k&&p.arg?.content===arg)?.exp?.content)
const words=n=>n.type===2?n.content.trim():(n.children||[]).map(words).join('')
function check(markup){
 const root=parse(markup),hits=[],nodes=[]
 function walk(n,anc){if(n.type===1)nodes.push({n,anc});if(n.type===1&&n.tag==='StaffPerformance')hits.push({n,anc});for(const child of n.children||[])walk(child,[...anc,n])}
 walk(root,[]);assert.equal(hits.length,2,'one store aggregate and one personal instance required')
 const store=hits.filter(x=>attr(x.n,'surface')==='store'),me=hits.filter(x=>attr(x.n,'surface')==='me')
 assert.equal(store.length,1,'unique store surface required');assert.equal(me.length,1,'unique personal surface required')
 const entry=store[0].n,anc=store[0].anc,owner=anc.at(-1)
 assert.equal(cond(owner),"staffTab==='me'&&context.staff_context.role_key==='merchant_owner'",'store statistics must remain directly inside the owner-only My menu')
 assert.ok(anc.some(x=>cond(x)==="phase==='ready'&&context?.staff_context"),'effective verified staff context required')
 assert.equal(cond(me[0].n),"staffTab==='me'",'personal surface on My only')
 assert.equal(dir(entry,'bind','api'),'api');assert.equal(dir(entry,'on','order'),'openQuickOrder')
 const family=owner.children.filter(x=>x.type===1)
 // The redesigned store aggregate is a secondary screen of My. Its actual visible
 // title is the preceding shared back/title, explicitly associated to this one group.
 const shared=nodes.filter(x=>attr(x.n,'id')==='workbench-my-pane-title')
 assert.equal(shared.length,1,'unique owner heading')
 const heading=shared[0],nav=heading.anc.at(-1),parent=anc.at(-2)
 assert.equal(attr(owner,'aria-labelledby'),attr(heading.n,'id'),'owner heading relationship')
 assert.ok(parent.children.indexOf(nav)>=0&&parent.children.indexOf(nav)<parent.children.indexOf(owner),'owner heading precedes group')
 assert.equal(cond(nav),"staffTab==='me'&&staffPane!=='overview'",'reachable secondary My heading')
 assert.ok(heading.n.children.some(x=>x.type===5&&compact(x.content?.content).startsWith("staffPane==='owner'?'老板管理':")),'owner heading must label the management group')
 assert.ok(nav.children.some(x=>x.type===1&&x.tag==='button'&&dir(x,'on','click')==="staffPane='overview';panel=''"),'back to My required')
 const opener=nodes.filter(x=>x.n.tag==='button'&&dir(x.n,'on','click')==="staffPane='owner'")
 assert.equal(opener.length,1,'exactly one owner menu entry')
 assert.ok(opener[0].anc.some(x=>cond(x)==="context.staff_context.role_key==='merchant_owner'")&&opener[0].anc.some(x=>cond(x)==="staffTab==='me'&&staffPane==='overview'"),'only verified owner may open from My')
 assert.equal(dir(owner,'bind','class'),"{'fd-off':staffPane!=='owner'}",'owner secondary panel should only display when open')
 const named=(label)=>family.findIndex(x=>x.tag==='button'&&words(x)===label)
 const order=[named('门店资料'),named('营业与预约设置'),named('服务项目'),named('员工管理'),family.indexOf(entry),named('优惠券管理'),named('创建邀请码')]
 assert.ok(order.every((x,i)=>x>=0&&(!i||x>order[i-1])),'existing owner settings must follow 10d menu order')
}
module.exports=function verify(markup){
 check(markup)
 assert.throws(()=>check(markup.replaceAll("context.staff_context.role_key==='merchant_owner'","true")),/owner-only/)
 assert.throws(()=>check(markup.replace('surface="store"','surface="me"')),/unique store/)
 assert.throws(()=>check(markup.replace("<text id=\"workbench-my-pane-title\">{{staffPane==='owner'?'老板管理'", "<text id=\"workbench-my-pane-title\">{{staffPane==='owner'?'错误分组'")),/owner heading/)
 assert.throws(()=>check(markup.replace('aria-labelledby="workbench-my-pane-title"','aria-labelledby="unrelated"')),/owner heading/)
 assert.throws(()=>check(markup.replace('>员工管理</button>','>其他</button>')),/menu order/)
}
