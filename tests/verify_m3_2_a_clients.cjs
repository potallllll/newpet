// Compile actual Vue components and exercise their public workflow against isolated local HTTP fixtures.
const assert=require('node:assert/strict')
const stillUnconfirmed=require('./receipt_faults.cjs')
const {mount,mountComponent}=require('./verify_k2_clients.cjs')
const {nextTick,createSSRApp,proxyRefs,ref,createRenderer,getCurrentInstance}=require('vue')
const {renderToString}=require('@vue/server-renderer')
const {parse,compileScript,compileTemplate}=require('@vue/compiler-sfc')
const {build,transformSync}=require('esbuild')
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const root=path.resolve(__dirname,'..'),S='910001',T='921010'
const endpoint=new URL(process.argv[2])
assert.equal(endpoint.hostname,'127.0.0.1')
const fileOf=(role,name)=>path.join(root,'apps','miniapp','src',role==='staff'?'workbench':'','pages','index',name+'.vue')
const custom=tag=>['view','text','picker','image','checkbox','checkbox-group','scroll-view'].includes(tag)
const waitFor=async(get,description)=>{
  for(let i=0;i<200;i++){const v=get();if(v)return v;await new Promise(r=>setTimeout(r,25))}
  throw Error(description)
}
function timed(p,description){
  let timer
  return Promise.race([p,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(description)),8500)})]).finally(()=>clearTimeout(timer))
}
function defer(){let resolve,reject;const promise=new Promise((ok,no)=>{resolve=ok;reject=no});return {promise,resolve,reject}}
function compiledTemplate(role,name){
  const file=fileOf(role,name),{descriptor}=parse(fs.readFileSync(file,'utf8'),{filename:file})
  const out=compileTemplate({id:name,filename:file,source:descriptor.template.content,compilerOptions:{isCustomElement:custom}})
  assert.deepEqual(out.errors,[])
  const mod=new Module(file,module);mod.paths=module.paths
  mod._compile(transformSync(out.code,{format:'cjs'}).code,file+'.cjs')
  return {render:mod.exports.render,template:descriptor.template.content}
}
async function renderPage(role,name,props,setup){
  const {render}=compiledTemplate(role,name),ctx=proxyRefs({...props,...setup})
  return renderToString(createSSRApp({setup:()=>()=>render(ctx,[])}))
}

// Capture a genuine server response before delaying its delivery to the component. No forged balances/cursors.
function testWire(){
  const original=global.uni.request,gates=[],posts=[]
  let dropFirst=false,smallPages=false,committed,conflict
  global.uni.request=async r=>{
    const u=new URL(r.url),g=gates.find(g=>!g.used&&g.matches(r,u))
    if(g)g.used=true
    try{
      if(smallPages&&r.method==='GET'&&u.pathname.endsWith('/staff/recharges')){
        // The server still issues and validates the real cursor. Two rows suffice for this fixture.
        u.searchParams.set('limit','1');r={...r,url:u.href}
      }
      const reply=await original(r)
      if(r.method==='POST'&&u.pathname.endsWith('/recharges')){
        if(reply.statusCode===409){conflict=reply;return reply}
        if(reply.statusCode===201)committed=reply
        posts.push({key:r.header['Idempotency-Key'],body:JSON.stringify(r.data),status:reply.statusCode,id:reply.data?.data?.recharge_id})
        if(dropFirst&&posts.length===1){assert.equal(reply.statusCode,201);throw Error('Test: committed HTTP response lost')}
      }
      if(g){g.ready.resolve(reply);if(await g.release.promise==='fail')throw Error('Test: response lost')}
      return reply
    }catch(err){if(g)g.ready.reject(err);throw err}
  }
  return{
    posts,reply:()=>committed,conflict:()=>conflict,dropFirst:()=>{dropFirst=true},smallPages:()=>{smallPages=true},
    hold(matches){const g={matches,ready:defer(),release:defer(),used:false};gates.push(g)
      return {received:()=>timed(g.ready.promise,'expected live HTTP response did not start'),pass:()=>g.release.resolve('pass'),fail:()=>g.release.resolve('fail')}},
    close(){for(const g of gates)g.release.resolve('pass');global.uni.request=original}
  }
}
const staffList=(r,u)=>r.method==='GET'&&u.pathname.endsWith('/staff/recharges')
const staffWallet=(r,u)=>r.method==='GET'&&u.pathname.endsWith('/staff/customers/'+S+'/wallet')
const own=(shop,ledger=false)=>(r,u)=>r.method==='GET'&&u.pathname.endsWith('/customer/stores/'+shop+'/wallet'+(ledger?'/ledger':''))
const eqMoney=s=>s.replace(/[.*+?^\${}()|[\]\\]/g,'\\$&')

// Mount and drive the real customer index + wallet together (only unrelated component subtrees are stubbed).
// Native renderer implements the small in-memory host needed for Vue's keyed patch/unmount and picker/button events.
function nativeHost(){
  function node(type,value=''){return {type,text:value,children:[],parent:null,props:{},style:{},tagName:type.toUpperCase(),
    addEventListener(){},removeEventListener(){},setAttribute(){},removeAttribute(){}}}
  function remove(n){const p=n.parent;if(p){const i=p.children.indexOf(n);if(i>=0)p.children.splice(i,1)}n.parent=null}
  const insert=(n,p,anchor)=>{remove(n);const i=anchor?p.children.indexOf(anchor):-1;p.children.splice(i<0?p.children.length:i,0,n);n.parent=p}
  function insertStaticContent(fragment,parent,anchor){
    const ast=require('@vue/compiler-dom').parse(fragment)
    function fromAst(e){
      if(e.type===2)return node('#text',e.content)
      if(e.type!==1)return node('#comment')
      const made=node(e.tag);for(const a of e.props)if(a.type===6)made.props[a.name]=a.value?.content||''
      for(const child of e.children)insert(fromAst(child),made,null)
      return made
    }
    const children=ast.children.map(fromAst);assert.ok(children.length)
    for(const child of children)insert(child,parent,anchor)
    return [children[0],children.at(-1)]
  }
  const renderer=createRenderer({insertStaticContent,createElement:tag=>node(tag),createText:t=>node('#text',t),createComment:()=>node('#comment'),
    insert,
    remove,patchProp(n,k,_,v){n.props[k]=v},setText(n,s){n.text=s},setElementText(n,s){n.text=s;n.children=[]},
    parentNode:n=>n.parent,nextSibling:n=>n.parent?.children[n.parent.children.indexOf(n)+1]||null})
  const tree=node('root'),classes=n=>String(n.props.class||'').split(/\s+/)
  const shown=n=>n.style.display!=='none'&&!classes(n).includes('fd-off')&&!(classes(n).includes('np-storebar')&&ancestor(n,p=>classes(p).includes('fd-me-page')))
  function ancestor(n,pred){for(let p=n.parent;p;p=p.parent)if(pred(p))return true;return false}
  const text=n=>shown(n)?n.text+n.children.map(text).join(' '):''
  function find(n,pred){if(!shown(n))return;if(pred(n))return n;for(const child of n.children){const hit=find(child,pred);if(hit)return hit}}
  const button=label=>{const n=find(tree,n=>n.type==='button'&&(text(n).trim()===label||n.props['aria-label']===label||n.children.some(c=>classes(c).includes('fd-menu-name')&&text(c).trim()===label)));assert.ok(n,'missing visible button: '+label)
    assert.ok(!n.props.disabled,'disabled: '+label);return n.props.onClick({})}
  function balance(){const node=find(tree,n=>classes(n).includes('fd-wallet-balance'));if(!node)return null
    const amount=find(node,n=>classes(n).includes('fd-money'));return amount?text(amount).trim():null}
  return {renderer,tree,text:()=>text(tree),find:pred=>find(tree,pred),button,balance}

}
async function liveCustomer(){
  const filename=fileOf('customer','index'),allow=new Set([filename,fileOf('customer','CustomerWallet')])
  const lifecycle={};global.walletFixLifecycle=lifecycle
  const compiled=await build({absWorkingDir:root,entryPoints:[filename],bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(endpoint.href.replace(/\/$/,''))},
    plugins:[{name:'wallet-parent-and-child',setup(b){
      b.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycle',namespace:'wallet-test'}))
      b.onLoad({filter:/.*/,namespace:'wallet-test'},()=>({contents:
        'export const onHide=()=>{};export const onUnload=()=>{};export const onLoad=f=>globalThis.walletFixLifecycle.load=f;export const onShow=f=>globalThis.walletFixLifecycle.show=f;'}))
      b.onLoad({filter:/\.vue$/},args=>{
        if(!allow.has(path.normalize(args.path)))return {contents:'export default {inheritAttrs:false,render:()=>null}'}
        const {descriptor,errors}=parse(fs.readFileSync(args.path,'utf8'),{filename:args.path,templateParseOptions:{isCustomElement:custom}});assert.deepEqual(errors,[])
        const source=compileScript(descriptor,{id:path.basename(args.path),inlineTemplate:true,templateOptions:{compilerOptions:{isCustomElement:custom}}})
        return {contents:source.content,loader:'ts',resolveDir:path.dirname(args.path)}
      })
    }}]})
  const mod=new Module(filename,module);mod.paths=Module._nodeModulePaths(root);mod._compile(compiled.outputFiles[0].text,filename+'.cjs')
  const h=nativeHost(),app=h.renderer.createApp(mod.exports.default)
  // v-model on native inputs uses host event registration; all network remains real.
  app.mount(h.tree);lifecycle.load?.({});await lifecycle.show();await nextTick()
  return {...h,close(){app.unmount();delete global.walletFixLifecycle}}
}
function chooseDisplayedStore(view,store){
  const picker=view.find(n=>n.type==='picker'&&n.props['range-key']==='store_name')
  assert.ok(picker,'real store picker must be present')
  const i=picker.props.range.findIndex(x=>x.store_id===store)
  assert.notEqual(i,-1,'store must be in real catalog: '+store)
  return picker.props.onChange({detail:{value:String(i)}})
}
async function customerSwitch(wire,balance){
  const v=await liveCustomer()
  const tap=async label=>{await v.button(label);await nextTick()}
  try{
    await chooseDisplayedStore(v,S);await tap('我的');await tap('查看本店钱包明细')
    await waitFor(()=>v.balance()==='¥'+balance,'exact visible original store balance')
    await tap('查看余额明细');assert.match(v.text(),new RegExp('当时余额 ¥'+eqMoney(balance)))
    const failed=wire.hold(own(S));const f=v.button('刷新余额');await failed.received();failed.fail();await f;await nextTick()
    assert.match(v.text(),/网络连接失败/);assert.equal(v.balance(),null,'a read failure is not an actual ¥0.00 balance')
    await tap('返回上一级')
    const balanceGate=wire.hold(own(S)),ledgerGate=wire.hold(own(S,true))
    const a=v.button('刷新余额'),b=v.button('查看余额明细')
    const [ob,ol]=await Promise.all([balanceGate.received(),ledgerGate.received()])
    assert.equal(ob.data.data.available_balance,balance);assert.ok(ol.data.data.items.length>0)
    // Via the actual visible navigation, leave the ledger, then select a different store.
    await tap('返回上一级');await tap('返回上一级');await tap('首页')
    await chooseDisplayedStore(v,T);await tap('我的');await tap('查看本店钱包明细')
    await waitFor(()=>v.balance()==='¥0.00','second store genuinely has a zero balance')
    await tap('查看余额明细');assert.match(v.text(),/暂无余额流水/)
    balanceGate.pass();ledgerGate.fail();await Promise.all([a,b]);await nextTick()
    assert.equal(v.balance(),'¥0.00');assert.match(v.text(),/暂无余额流水/)
    assert.doesNotMatch(v.text(),new RegExp(eqMoney(balance)+'|网络连接失败|当时余额 ¥|¥88\\.00'))
  }finally{v.close()}
}

// There is no staff store picker; exercise the production parent's key/props under a simulated session-context transition.
// This never changes the authenticated bearer or requests other-store financial data.
async function staffParentScope(page){
  const {render,template}=compiledTemplate('staff','index'),h=nativeHost(),captured=[]
  const real=page.context.value,ctxRef=ref(real)
  const ctx=proxyRefs({...page,context:ctxRef,walletOpen:ref(true)})
  const app=h.renderer.createApp({setup:()=>()=>render(ctx,[])})
  for(const m of new Set([...template.matchAll(/<([A-Z][A-Za-z0-9]*)\b/g)].map(x=>x[1]))){
    app.component(m,m==='StaffWallet'?{inheritAttrs:false,setup(){
      const v=getCurrentInstance().vnode;captured.push([v.key,v.props.store,v.props.customer?.id||'all']);return ()=>null
    }}:{inheritAttrs:false,render:()=>null})
  }
  app.mount(h.tree)
  try{
    assert.equal(captured.length,1)
    ctxRef.value={...real,staff_context:{...real.staff_context,store_id:T}}
    await nextTick()
    assert.equal(captured.length,2,'a changed store with the same customer must create a new wallet instance')
    assert.deepEqual(captured.map(x=>x.slice(1)),[[S,S],[T,S]]);assert.notEqual(captured[0][0],captured[1][0])
  }finally{app.unmount()}
}
async function run(){
  const {page:c}=await mount('customer');await c.login();assert.equal(c.phase.value,'ready')
  const {page:s}=await mount('staff');await s.login();assert.equal(s.phase.value,'ready')
  await s.openWallet(S,'Wallet Vue fixture');assert.equal(s.walletOpen.value,true)
  const staffProps={api:s.api,customer:{id:S,name:'Wallet Vue fixture'},store:S,writable:true,onReceipt:s.rememberWalletReceipt}
  const customerProps={api:c.api,store:S}
  const staff=await mountComponent('staff','StaffWallet.vue',staffProps)
  const cpt=await mountComponent('customer','CustomerWallet.vue',customerProps)
  const w=staff.setup,a=cpt.setup,wire=testWire()
  try{
    await waitFor(()=>w.wallet.value&&a.summary.value,'Vue wallet reads')
    assert.equal(w.wallet.value.available_balance,'430.00');assert.equal(a.summary.value.available_balance,'430.00')
    await a.ledger();const ledgerCount=a.rows.value.length;assert.equal(a.rows.value[0].balance_after,'430.00')
    global.uni.showModal=async settings=>{assert.match(settings.content,/12\.03/);assert.match(settings.content,/14\.07/);return {confirm:true,cancel:false}}
    w.principal.value='12.03';w.bonus.value='2.04';await w.submit();assert.match(w.error.value,/备注/)
    w.note.value='Vue private test note';w.method.value=2
    const realDay=w.happenedDay.value
    w.happenedDay.value='2021-02-29';await w.submit()
    assert.match(w.error.value,/收款时间/);assert.equal(wire.posts.length,0)
    w.happenedDay.value=realDay
    wire.smallPages();await w.search();assert.ok(w.next.value,'real two-record cursor')
    // Retire both an outstanding pagination and a newer first-page query when the write's refresh is issued.
    const paging=wire.hold((r,u)=>staffList(r,u)&&u.searchParams.has('cursor'))
    const oldPage=w.search(true);const pReply=await paging.received();assert.ok(pReply.data.data.items.length)
    const list=wire.hold((r,u)=>staffList(r,u)&&!u.searchParams.has('cursor'))
    w.mobile.value='19900000019'
    const oldList=w.search();const lReply=await list.received();assert.equal(lReply.data.data.items.length,0)
    w.mobile.value='19900000001'
    // A fresh stale-version failure is conclusive, unlike a 409 after an unknown result.
    const liveVersion=w.wallet.value.row_version
    w.wallet.value.row_version='999999'
    await w.submit()
    assert.equal(wire.conflict()?.data.code,'VERSION_CONFLICT')
    assert.equal(w.pending.value,null);assert.equal(w.wallet.value.row_version,liveVersion)
    wire.dropFirst()
    await w.submit();assert.ok(w.pending.value);assert.equal(w.result.value,null)
    const failure=wire.hold(staffWallet),badRead=w.refresh()
    await failure.received();failure.fail();await badRead;assert.equal(w.wallet.value,null)
    let html=await renderPage('staff','StaffWallet',staffProps,w)
    assert.match(html,/核实上次提交/);assert.match(html,/不要再录|不要重复|暂未确认/);assert.doesNotMatch(html,/已记账 · 原充值单/)
    await w.submit();assert.equal(wire.posts.length,1)
    const attempt=s.walletResume.value;assert.ok(attempt);assert.equal(s.closeWallet(),false)
    // A pending attempt can be restored on a same-scope remount, not under another customer or store.
    const restored=await mountComponent('staff','StaffWallet.vue',{...staffProps,resume:attempt})
    try{assert.equal(restored.setup.pending.value?.key,attempt.key)}finally{restored.unmount()}
    const elsewhere=await mountComponent('staff','StaffWallet.vue',{...staffProps,store:T,resume:attempt})
    try{assert.equal(elsewhere.setup.pending.value,null);await elsewhere.setup.retry();assert.equal(wire.posts.length,1)}
    finally{elsewhere.unmount()}
    // Corrupt only what the component receives. The server has already committed the original.
    await stillUnconfirmed(w.pending,w.retry,wire.reply(),[
      {recharge_id:''},{customer_id:T},{recharge_paid_amount:'1.00'},{recharge_bonus_amount:'0.00'},
      {occurred_at:'2001-02-03T00:00:00Z'},{wallet_note:null},
      {recharge_bonus_coupon_items:[{coupon_template_id:'1',coupon_grant_quantity:1}]}
    ],[wire.conflict()])
    assert.equal(w.result.value,null);assert.equal(s.walletResume.value?.key,attempt.key)
    assert.equal(s.closeWallet(),false);assert.match(w.error.value,/核实上次提交/)
    await timed(w.retry(),'original receipt recovery/forced refresh blocked by stale reads')
    assert.deepEqual(wire.posts[0],wire.posts[1]);assert.equal(wire.posts.length,2)
    assert.ok(wire.posts[0].id);assert.equal(wire.posts[0].id,w.result.value.recharge_id);assert.equal(w.pending.value,null);assert.equal(s.walletResume.value,null)
    assert.equal(w.result.value.recharge_paid_amount,'12.03');assert.equal(w.wallet.value.available_balance,'444.07')
    const rid=w.result.value.recharge_id,rows=w.rows.value.map(x=>x.recharge_id),cursor=w.next.value
    assert.deepEqual(rows,[rid]);assert.ok(cursor)
    // An old finally cannot clear busy while the current filter's request is still outstanding.
    const liveList=wire.hold(staffList),newList=w.search();await liveList.received()
    paging.pass();list.fail();await Promise.all([oldPage,oldList])
    assert.equal(w.listBusy.value,true);assert.equal(w.listError.value,'')
    liveList.pass();await newList;assert.deepEqual(w.rows.value.map(x=>x.recharge_id),rows);assert.equal(w.next.value,cursor)
    assert.equal(w.listBusy.value,false);assert.equal(w.listError.value,'')
    assert.equal((await s.api.all('/staff/recharges?customer_id='+S)).filter(r=>r.recharge_id===rid).length,1)
    w.setPeriod(1);await w.search();assert.equal(w.rows.value.length,0,'unmatched yesterday must stay empty')
    await a.refresh();await a.ledger();assert.equal(a.summary.value.available_balance,'444.07')
    assert.equal(a.rows.value.length,ledgerCount+1);assert.equal(a.rows.value[0].balance_after,'444.07')
    const customerHtml=await renderPage('customer','CustomerWallet',customerProps,a)
    // Different labelled surfaces now render amounts as separate elements. Verify the
    // actual compiled markup and visible scope, never match a number in the hidden ledger by accident.
    const {parse:parseDom}=require('@vue/compiler-dom')
    function visibleText(root,klass){
      const matches=[]
      const walk=(n,visible=true)=>{if(n.type===2)return visible?n.content:''
        const styles=String(n.props?.find(p=>p.name==='class')?.value?.content||'').split(/\s+/)
        visible=visible&&!styles.includes('fd-off')
        const inner=(n.children||[]).map(c=>walk(c,visible)).join(' ')
        if(visible&&styles.includes(klass))matches.push(inner.replace(/\s+/g,' ').trim());return inner}
      walk(parseDom(root));return matches
    }
    assert.deepEqual(visibleText(customerHtml,'fd-money'),['¥444.07'])
    assert.match(visibleText(customerHtml,'fd-wallet-balance')[0],/当前可用余额 ¥444\.07/)
    assert.equal(visibleText(customerHtml,'fd-wallet-record').length,0,'ledger is a separate screen, not hidden text evidence')
    const ledgerHtml=await renderPage('customer','CustomerWallet',{...customerProps,ledgerOnly:true},a)
    assert.ok(visibleText(ledgerHtml,'fd-wallet-record').some(text=>text.includes('当时余额 ¥430.00')))
    assert.doesNotMatch(ledgerHtml,/Vue private test note/)
    assert.doesNotMatch(customerHtml,/Vue private test note/);assert.match(await renderPage('staff','StaffWallet',staffProps,w),/已记账 · 原充值单/)
    // Read old balance before a second genuine payment. Deliver it only after the new wallet is displayed.
    const oldWalletGate=wire.hold(staffWallet),slow=w.refresh(),raw=await oldWalletGate.received()
    assert.equal(raw.data.data.available_balance,'444.07')
    global.uni.showModal=async settings=>{assert.match(settings.content,/0\.01/);return {confirm:true,cancel:false}}
    w.principal.value='0.01'
    await timed(w.submit(),'stale wallet GET blocked successful recharge refresh')
    assert.equal(wire.posts.length,3);assert.notEqual(w.result.value.recharge_id,rid);assert.equal(w.wallet.value.available_balance,'444.08')
    assert.equal(w.rows.value.length,0,'a fresh write must not appear in a nonmatching date filter')
    const currentWallet=wire.hold(staffWallet),newRead=w.refresh();await currentWallet.received()
    oldWalletGate.pass();await slow;assert.equal(w.walletBusy.value,true)
    assert.equal(w.wallet.value.available_balance,'444.08');currentWallet.pass();await newRead;assert.equal(w.walletBusy.value,false)
    const noWrite=await mountComponent('staff','StaffWallet.vue',{api:s.api,customer:{id:S,name:'Read only'},store:S,writable:false})
    try{await waitFor(()=>noWrite.setup.wallet.value,'readonly wallet');await noWrite.setup.submit();assert.equal(noWrite.setup.result.value,null)}
    finally{noWrite.unmount()}
    await staffParentScope(s)
    await customerSwitch(wire,w.wallet.value.available_balance)
    console.log('PASS real wallet Vue: exact-key committed receipt recovery despite failed wallet read; stale list, pagination and wallet; staff store key; picker-driven customer switch, read failure versus zero')
  }finally{wire.close();staff.unmount();cpt.unmount();await nextTick()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
