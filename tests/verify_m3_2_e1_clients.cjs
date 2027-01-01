// Real Vue setup + compiled templates + actual isolated API facts, no forged refund or balances.
const assert=require('node:assert/strict')
const path=require('node:path'),fs=require('node:fs')
const {parse,compileTemplate,compileScript}=require('@vue/compiler-sfc')
const {build}=require('esbuild')
const Module=require('node:module')
const {mount,mountComponent,storage}=require('./verify_k2_clients.cjs')
const {nextTick,createRenderer,h}=require('vue')
const {store,order,receiver,startedDay,paidDay,partialDay,lastDay}=JSON.parse(process.argv[3])
assert.equal(new URL(process.argv[2]).hostname,'127.0.0.1')
for(const id of [store,order,receiver])assert.match(id,/^[1-9]\d{0,19}$/)
for(const day of [startedDay,paidDay,partialDay,lastDay])assert.match(day,/^\d{4}-\d{2}-\d{2}$/)
function template(role,name){
  const p=path.join(__dirname,'..','apps','miniapp','src',role==='staff'?'workbench':'','pages','index',name+'.vue')
  const parsed=parse(fs.readFileSync(p,'utf8'),{filename:p})
  assert.deepEqual(parsed.errors,[])
  const source=parsed.descriptor.template.content
  assert.deepEqual(compileTemplate({filename:p,id:'e-real-local',source}).errors,[])
  return source
}
async function range(ui,from,to=from){ui.from.value=from;ui.to.value=to;ui.invalidate();await ui.search();assert.equal(ui.error.value,'')}

// The normal page harness loads SFCs via isolated bundles. For this test the editor
// and its real transport must share ApiError's constructor, as in the actual miniapp.
async function loadAttribution(){
  const root=path.resolve(__dirname,'..')
  const file=path.join(root,'apps/miniapp/src/workbench/pages/index/OrderAttribution.vue')
  const {descriptor}=parse(fs.readFileSync(file,'utf8'),{filename:file})
  const compiled=await build({
    stdin:{contents:'export {default as Editor} from '+JSON.stringify(file)+'; export {miniapp,ApiError} from '+JSON.stringify(path.join(root,'apps/shared/k2.ts')),
      loader:'ts',resolveDir:root},absWorkingDir:root,
    define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(process.argv[2].replace(/\/$/,''))},
    bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    plugins:[{name:'e1-attribution-sfc',setup(ctx){
      ctx.onLoad({filter:/OrderAttribution\.vue$/},()=>({
        contents:compileScript(descriptor,{id:'e1-attribution'}).content,resolveDir:path.dirname(file),loader:'ts'
      }))
    }}]
  })
  const mod=new Module(file,module)
  mod.paths=Module._nodeModulePaths(root)
  mod._compile(compiled.outputFiles[0].text,file+'.cjs')
  const {Editor,miniapp,ApiError}=mod.exports
  const originalSetup=Editor.setup
  const authenticate=async()=>{
    const api=miniapp('staff')
    await api.boot()
    assert.equal(api.phase.value,'ready')
    return api
  }
  const editor=async (api,data,fresh)=>{
    let bindings
    const component={...Editor,setup(props,context){bindings=originalSetup(props,context);return bindings},render:()=>h('view')}
    const renderer=createRenderer({createElement:()=>({}),createText:()=>({}),createComment:()=>({}),
      insert(){},remove(){},patchProp(){},setText(){},setElementText(){},parentNode(){return null},nextSibling(){return null}})
    const app=renderer.createApp(component,{api,order:data,onFresh:o=>fresh.push(o)})
    app.mount({});await nextTick()
    return {setup:bindings,unmount:()=>app.unmount()}
  }
  return {authenticate,editor,ApiError}
}
async function run(){
  const shell=template('staff','index')
  assert.match(shell,/<StaffPerformance[^>]*surface="me"[^>]*@order="openQuickOrder"/)
  require('./verify_owner_menu_structure.cjs')(shell) // Vue AST: actual owner guard, reachable store panel, 10d order and three failing mutations
  assert.match(shell,/<OrderAttribution[^>]*:order="attributionOrder"[^>]*@fresh="syncAttribution"/)
  assert.match(template('staff','OrderAttribution'),/@click="retry\(\)"/)
  assert.match(template('staff','StaffPerformance'),/total\.net_consumption/)
  assert.match(template('customer','index'),/ownBill\.order\.refund_amount/)
  const owner=(await mount('staff')).page
  await owner.login()
  owner.selectStaffTab('me')
  const ownerPanel=await mountComponent('staff','StaffPerformance.vue',{api:owner.api,surface:'store'})
  try{
    const ui=ownerPanel.setup
    assert.equal(ui.owner.value,true)
    await ui.show('store')
    await range(ui,startedDay,lastDay)
    assert.deepEqual({...ui.total.value},{consumption_paid:'95.00',consumption_refunded:'95.00',
      net_consumption:'0.00',recharge_paid:'40.00'})
    // A date can be omitted independently; absence of both is valid.
    await range(ui,'',partialDay);assert.equal(ui.total.value.consumption_refunded,'10.00')
    await range(ui,lastDay,'');assert.equal(ui.total.value.net_consumption,'-85.00')
    await range(ui,'','');assert.equal(ui.total.value.recharge_paid,'40.00')
    ui.from.value=lastDay;ui.to.value=startedDay;await ui.search();assert.ok(ui.error.value);assert.equal(ui.total.value,null)
    ui.historical.value=receiver
    await range(ui,partialDay)
    assert.equal(ui.total.value.net_consumption,'-10.00')
    ui.historical.value='999999999';ui.invalidate();await ui.search()
    assert.ok(ui.error.value);assert.equal(ui.total.value,null);assert.equal(ui.loaded.value,false)
  }finally{ownerPanel.unmount()}

  const ownerToken=storage.get('newpet:staff:token')
  // Sign in through the existing exposed page on the receiving clerk, not the owner.
  storage.delete('newpet:staff:token')
  const staff=(await mount('staff')).page, savedLogin=global.uni.login
  const loginClerk=async page=>{
    try{global.uni.login=async()=>({code:'local-join-2'});await page.login()}
    finally{global.uni.login=savedLogin}
  }
  await loginClerk(staff)
  assert.equal(staff.context.value.staff_context.staff_id,receiver)
  const opened=[]
  const staffPanel=await mountComponent('staff','StaffPerformance.vue',{api:staff.api,surface:'me',onOrder:o=>opened.push(o)})
  try{
    const ui=staffPanel.setup
    assert.equal(ui.owner.value,false)
    await ui.show('store');assert.equal(ui.mode.value,'')
    await ui.show('me');await range(ui,startedDay)
    assert.equal(ui.total.value.recharge_paid,'0.00')
    await range(ui,paidDay);assert.equal(ui.total.value.net_consumption,'95.00')
    await range(ui,lastDay);assert.equal(ui.total.value.net_consumption,'-85.00')
    await range(ui,startedDay,lastDay)
    assert.equal(ui.total.value.net_consumption,'0.00')
    assert.ok(ui.rows.value.some(r=>r.order_id===order&&r.paid_amount==='95.00'))
    await ui.open(order)
    assert.equal(opened[0].order.payment_status,'refunded')
    assert.equal(opened[0].order.refund_amount,'95.00')
    ui.phone.value='not-on-file';await range(ui,startedDay,lastDay)
    assert.equal(ui.rows.value.length,0);assert.equal(ui.total.value.consumption_paid,'95.00')
    const real=global.uni.request
    let started,release
    const request=new Promise(resolve=>{started=resolve}), gate=new Promise(resolve=>{release=resolve})
    try{
      global.uni.request=async r=>{
        const response=await real(r)
        if(r.url.includes('/staff/performance/me?')){started();await gate}
        return response
      }
      const loading=ui.show('me')
      await request
      ui.close();release();await loading;await nextTick()
      assert.equal(ui.mode.value,'');assert.equal(ui.total.value,null)
    }finally{release();global.uni.request=real}
  }finally{staffPanel.unmount()}


  // Drive the *actual* original-order editor through the WeChat bridge. Lose the first
  // acknowledgement only AFTER the live server committed. Then a real 401 must
  // not discard the pending operation. After a different actor changes it again,
  // re-login and replay the exact original request while displaying the latest GET.
  const path='/staff/orders/'+order, ownerId=owner.context.value.staff_context.staff_id
  const {authenticate,editor,ApiError}=await loadAttribution()
  const clerkApi=await authenticate()
  // Guard against the harness silently bypassing production instanceof checks.
  await assert.rejects(clerkApi.call('/owner/performance'),e=>e instanceof ApiError && e.status===403)
  const clerkToken=storage.get('newpet:staff:token'),first=await clerkApi.call(path),calls=[]
  let usableClerkToken=clerkToken
  const successes=[],reads=[]
  assert.equal(first.order_performance_staff_id,receiver)
  const realRequest=global.uni.request
  const capture=async r=>{
    if(r.url.endsWith('/performance-attribution')){
      assert.equal(r.method,'POST');assert.equal(r.header['X-HTTP-Method-Override'],'PATCH')
      assert.ok(r.header['Idempotency-Key'])
      calls.push({key:r.header['Idempotency-Key'],body:JSON.parse(JSON.stringify(r.data))})
    }
    const response=await realRequest(r)
    if(r.url.endsWith('/performance-attribution') && response.statusCode===200)
      successes.push(response.data.data)
    if(r.method==='GET' && r.url.endsWith(path) && response.statusCode===200)
      reads.push(response.data.data)
    return response
  }
  let lastFresh=[],clerkPanel=await editor(clerkApi,first,lastFresh),ownerEdit
  try{
    let drop=true
    global.uni.request=async r=>{const response=await capture(r)
      if(drop && r.url.endsWith('/performance-attribution')){drop=false;assert.equal(response.statusCode,200);throw Error('test: response lost after commit')}
      return response
    }
    await clerkPanel.setup.begin()
    clerkPanel.setup.target.value=ownerId
    await clerkPanel.setup.submit()
    const pending=clerkPanel.setup.pending.value
    assert.ok(pending);assert.ok(clerkPanel.setup.error.value);assert.equal(pending.body.audit_reason,null)
    assert.equal(calls.length,1);assert.equal(calls[0].key,pending.key)
    const pendingStorageKey='newpet:order-attribution:'+pending.scope+':'+order
    const savedIntent=JSON.parse(JSON.stringify(storage.get(pendingStorageKey)))
    await require('./receipt_faults.cjs')(clerkPanel.setup.pending,clerkPanel.setup.retry,
      {statusCode:200,data:{data:successes.at(-1)}},[{order_amount_version:null},{order_performance_staff_id:receiver}])
    assert.deepEqual(storage.get(pendingStorageKey),savedIntent)
    const staffBefore=clerkApi.context.value
    // Revoke the real bearer server-side, while leaving this editor/page unaware.
    // Then exercise both a bare gateway-shaped HTTP 401 and the usual structured 401.
    await clerkApi.call('/auth/session','DELETE')
    const rejections=[]
    let stripProblem=true
    global.uni.request=async r=>{
      const response=await capture(r)
      if(r.url.endsWith('/performance-attribution')){
        assert.equal(response.statusCode,401)
        assert.equal(response.data.code,'SESSION_REVOKED')
        rejections.push(response.statusCode)
        if(stripProblem)return {...response,data:{}}
      }
      return response
    }
    await clerkPanel.setup.retry()
    assert.equal(clerkApi.context.value,staffBefore)
    assert.deepEqual(storage.get(pendingStorageKey),savedIntent,'HTTP 401 must preserve the exact pending operation')
    assert.equal(clerkPanel.setup.pending.value?.key,pending.key)
    stripProblem=false
    await clerkPanel.setup.retry()
    assert.deepEqual(rejections,[401,401])
    assert.deepEqual(calls.slice(0,3),[calls[0],calls[0],calls[0]])
    assert.equal(clerkApi.context.value,null)
    assert.equal(clerkApi.phase.value,'login')
    assert.deepEqual(storage.get(pendingStorageKey),savedIntent,'session reset must preserve the identity-scoped operation')
    clerkPanel.unmount();clerkPanel=null
    global.uni.request=capture
    storage.set('newpet:staff:token',ownerToken)
    const ownerApi=await authenticate()
    const after=await ownerApi.call(path)
    assert.equal(after.order_performance_staff_id,ownerId)
    assert.equal(BigInt(after.order_amount_version),BigInt(first.order_amount_version)+1n)
    const ownerFresh=[]
    ownerEdit=await editor(ownerApi,after,ownerFresh)
    assert.equal(ownerEdit.setup.pending.value,null)
    assert.deepEqual(storage.get(pendingStorageKey),savedIntent,'alternate actor must not receive or erase this intent')
    await ownerEdit.setup.begin();ownerEdit.setup.target.value=ownerId
    await ownerEdit.setup.submit()
    assert.equal(ownerFresh.at(-1).order_amount_version,after.order_amount_version)
    assert.match(ownerEdit.setup.notice.value,/未改变/)
    await ownerEdit.setup.begin();ownerEdit.setup.target.value=receiver;ownerEdit.setup.reason.value='归属核对'
    await ownerEdit.setup.submit()
    const latest=ownerFresh.at(-1)
    assert.equal(latest.order_performance_staff_id,receiver)
    assert.equal(BigInt(latest.order_amount_version),BigInt(after.order_amount_version)+1n)
    storage.delete('newpet:staff:token')
    const reconnected=(await mount('staff')).page
    await loginClerk(reconnected)
    assert.equal(reconnected.phase.value,'ready')
    assert.deepEqual(reconnected.context.value.staff_context,staffBefore.staff_context)
    assert.equal(reconnected.context.value.platform_user_id,staffBefore.platform_user_id)
    usableClerkToken=storage.get('newpet:staff:token')
    assert.notEqual(usableClerkToken,clerkToken)
    const reconnectedApi=await authenticate()
    const reopened=await reconnectedApi.call(path)
    assert.equal(reopened.order_amount_version,latest.order_amount_version)
    clerkPanel=await editor(reconnectedApi,reopened,lastFresh)
    assert.equal(clerkPanel.setup.pending.value.key,pending.key)
    const expectCurrentReads=reads.length
    await clerkPanel.setup.retry()
    assert.deepEqual(calls.at(-1),calls[0]);assert.equal(clerkPanel.setup.pending.value,null)
    assert.equal(storage.get(pendingStorageKey),undefined)
    assert.deepEqual(successes.at(-1),successes[0],'replay must return the immutable original receipt')
    assert.equal(successes.at(-1).order_performance_staff_id,ownerId)
    assert.equal(reads.length,expectCurrentReads+1)
    assert.equal(reads.at(-1).order_amount_version,latest.order_amount_version)
    assert.equal(lastFresh.at(-1).order_amount_version,latest.order_amount_version)
    assert.equal(lastFresh.at(-1).order_performance_staff_id,receiver)
    assert.deepEqual([lastFresh.at(-1).order.paid_amount,lastFresh.at(-1).order.refund_amount],['95.00','95.00'])
  }finally{global.uni.request=realRequest;clerkPanel?.unmount();ownerEdit?.unmount();storage.set('newpet:staff:token',usableClerkToken)}

  const customer=(await mount('customer')).page
  await customer.login()
  await customer.openBill(store,order)
  assert.equal(customer.ownBill.value.order.order_id,order)
  assert.deepEqual([customer.ownBill.value.order.payment_status,customer.ownBill.value.order.paid_amount,
    customer.ownBill.value.order.refund_amount],['refunded','95.00','95.00'])
  console.log('PASS E1 401: real commit then dropped acknowledgement; bare and structured real HTTP 401; same staff re-login reuses original key/body and reads current original; other staff never see pending intent.')
  console.log('PASS E1 real B/C/D facts, canonical-to-override attribution transport, lost-ack same-key replay and NOOP in staff/owner Vue and customer original-order Vue (compiled templates, role/period/error/scope and original readback).')
}
run().catch(e=>{console.error(e);process.exitCode=1})
