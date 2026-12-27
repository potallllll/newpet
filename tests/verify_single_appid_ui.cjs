// Drives real Vue setup and HTTP on one synthetic WeChat device. Not an IDE or phone receipt.
const assert=require('node:assert/strict')
const {mount,mountComponent,storage}=require('./verify_k2_clients.cjs')
const endpoint=new URL(process.argv[2])
assert.equal(endpoint.hostname,'127.0.0.1')
async function guestInboxIntent(root){
  // Keep the actual local HTTP transport. Observe authorized message-list reads,
  // not the login copy or an unread-count request; no synthetic response here.
  let during='guest',guestLists=0,authorizedLists=0
  const request=global.uni.request
  global.uni.request=async args=>{
    const response=await request(args)
    if(new URL(args.url).pathname.endsWith('/messages') && (!args.method || args.method==='GET')){
      if(during==='guest')guestLists++
      if(during==='login' && response.statusCode===200 && args.header?.Authorization)authorizedLists++
    }
    return response
  }
  try{
    await root.openInbox()
    assert.equal(root.phase.value,'login');assert.equal(root.inbox.visible.value,false)
    root.selectTab('home')
    global.uni.login=async()=>({code:'local-customer'});during='cancelled';await root.login()
    assert.equal(root.inbox.visible.value,false,'leaving My must cancel guest inbox intent')
    await root.signOut();during='guest'
    await root.openInbox()
    assert.equal(root.activeTab.value,'me');assert.equal(root.inbox.visible.value,false)
    during='login';await root.login()
    assert.equal(root.inbox.visible.value,true,'guest Messages must reopen the original inbox after login')
    assert.equal(root.inbox.loaded.value,true);assert.equal(root.inbox.error.value,'')
    assert.equal(guestLists,0,'a guest must never request the protected inbox')
    assert.equal(authorizedLists,1,'one actual authenticated list read is required')
  }finally{global.uni.request=request}
  console.log('PASS guest Messages intent: no protected guest read, switching tab cancels it, explicit login reads one real authorized inbox.')
}
async function independentWechatSession(){
  // Use the real Vue root + local synthetic-WeChat Spring HTTP endpoint. This
  // proves session and permission behavior, not WeChat's real-account phone eligibility.
  const request=global.uni.request, login=global.uni.login
  let privateReads=0,phoneCalls=0,cancelCalls=0,challenge=''
  global.uni.request=async args=>{
    const path=new URL(args.url).pathname
    if(path.endsWith('/customer/pets') || path.endsWith('/messages'))privateReads++
    if(path.endsWith('/auth/wechat/phone'))phoneCalls++
    if(path.endsWith('/auth/wechat/rebind/cancel'))cancelCalls++
    const result=await request(args)
    if(path.endsWith('/auth/wechat/phone')&&result.data?.data?.state==='rebind_required')
      challenge=result.data.data.challenge_token
    return result
  }
  try{
    storage.clear()
    const root=(await mount('customer',{},'same')).page
    global.uni.login=async()=>({code:'local-new'})
    await root.login()
    const token=storage.get('newpet:customer:token'),oldPrompt=root.authPrompt.value
    assert.match(token,/^[A-Za-z0-9_-]{43}$/);assert.equal(root.phase.value,'phone')
    assert.equal(root.context.value,null);assert.ok(root.shop.value)
    assert.equal(privateReads,0,'restricted login must not read private records')
    root.selectTab('me')
    await root.phone(undefined,'getPhoneNumber:fail no permission',oldPrompt)
    assert.equal(root.phase.value,'phone');assert.ok(root.message.value.includes('权限'))
    assert.equal(storage.get('newpet:customer:token'),token);assert.equal(phoneCalls,0)
    await root.phone(undefined,'getPhoneNumber:fail user deny',oldPrompt)
    assert.equal(phoneCalls,0)
    // The same external workbench message target can be opened again on a
    // cold start. Merely resolving its public store must not read the message.
    const link={to:'workbench',store_id:'910001',message_id:'1'}
    const linked=await mount('customer',link,'same')
    assert.equal(linked.page.workbenchTarget,true)
    assert.equal(linked.page.messageTarget.id,link.message_id)
    await linked.page.phone(undefined,'getPhoneNumber:fail user deny')
    linked.page.suspendResult();await linked.onShow()
    assert.equal(linked.page.phase.value,'phone');assert.equal(linked.page.workbenchTarget,true)
    assert.equal(linked.page.messageTarget.id,link.message_id);assert.equal(privateReads,0)
    // Opening from an ordinary icon launch does not resurrect a prior user's
    // private route/draft. The verified restricted credential itself survives.
    const cold=(await mount('customer',{},'same')).page
    assert.equal(cold.phase.value,'phone');assert.equal(cold.context.value,null)
    assert.equal(cold.workbenchTarget,false);assert.equal(cold.messageTarget,null)
    assert.equal(storage.get('newpet:customer:token'),token);assert.equal(privateReads,0)
    assert.ok(cold.shop.value)
    await assert.rejects(()=>cold.api.call('/customer/pets'),e=>e.status===403&&e.code==='PHONE_BINDING_REQUIRED')
    await assert.rejects(()=>cold.api.rotate('staff'),e=>e.status===403&&e.code==='PHONE_BINDING_REQUIRED')
    assert.equal(cold.phase.value,'phone');assert.equal(storage.get('newpet:customer:token'),token)
    assert.equal(storage.has('newpet:staff:token'),false)
    await cold.signOut()
    assert.equal(cold.phase.value,'login');assert.equal(storage.has('newpet:customer:token'),false)
    const revoked=await fetch(endpoint.href+'/auth/session',{headers:{Authorization:'Bearer '+token}})
    assert.equal(revoked.status,401)
    await cold.openInbox()
    await cold.login()
    assert.equal(cold.phase.value,'phone');assert.equal(cold.inbox.visible.value,false)
    const second=storage.get('newpet:customer:token')
    await cold.phone(undefined,'getPhoneNumber:fail user deny',oldPrompt)
    assert.equal(phoneCalls,0,'old native prompt must not trigger a server write')
    await cold.phone('local-conflict-phone')
    assert.equal(cold.phase.value,'rebind');assert.equal(cold.context.value,null)
    await cold.api.cancelRebind()
    assert.equal(cancelCalls,1);assert.equal(cold.phase.value,'phone');assert.equal(storage.get('newpet:customer:token'),second)
    const replay=await fetch(endpoint.href+'/auth/wechat/rebind',{method:'POST',headers:{
      Authorization:'Bearer '+challenge,'Content-Type':'application/json','X-Miniapp-Client':'customer',
      'Idempotency-Key':'cancelled-vue-challenge-01'},body:JSON.stringify({confirmed:true})})
    assert.equal(replay.status,401,'server must reject previously cancelled challenge')
    await cold.phone('local-new-phone')
    assert.equal(cold.phase.value,'ready');assert.ok(cold.context.value.platform_user_id)
    assert.equal(cold.context.value.staff_context,null);assert.equal(cold.inbox.visible.value,true)
    assert.notEqual(storage.get('newpet:customer:token'),second)
    const promoted=await fetch(endpoint.href+'/auth/session',{headers:{Authorization:'Bearer '+second}})
    assert.equal(promoted.status,401)
    await cold.signOut()
    console.log('PASS independent WeChat login through Vue + real local HTTP: public browsing, denied native phone callback, token cold restoration, server 403 without logout, restricted logout/revocation, explicit rebind cancellation, phone promotion and original inbox restoration.')
  }finally{global.uni.request=request;global.uni.login=login;storage.clear()}
}
// Real Vue script + compiled product template; all displayed store/product data
// come from the disposable real HTTP target seeded through staff API.
async function productMarkup(root){
  const {readFileSync}=require('node:fs'),path=require('node:path'),Module=require('node:module')
  const {parse,compileTemplate}=require('@vue/compiler-sfc'),{transformSync}=require('esbuild')
  const {proxyRefs,createSSRApp}=require('vue'),{renderToString}=require('@vue/server-renderer')
  const file=path.resolve(__dirname,'../apps/miniapp/src/pages/index/CustomerProducts.vue')
  const descriptor=parse(readFileSync(file,'utf8'),{filename:file}).descriptor
  const code=compileTemplate({source:descriptor.template.content,id:'qa2-detail',filename:file,
    compilerOptions:{isCustomElement:s=>['view','text','picker','image','scroll-view'].includes(s)}})
  assert.deepEqual(code.errors,[])
  const module=new Module(file);module.paths=Module._nodeModulePaths(path.dirname(file))
  module._compile(transformSync(code.code,{format:'cjs'}).code,file+'.cjs')
  const panel=await mountComponent('customer','CustomerProducts.vue',{work:root.products})
  try{return await renderToString(createSSRApp({setup:()=>()=>module.exports.render(proxyRefs(panel.setup),[])}))}
  finally{panel.unmount()}
}
async function productLoginTargets(which){
  assert.ok(['primary','cancellation'].includes(which))
  const request=global.uni.request,login=global.uni.login,observed=[]
  let delay=null
  global.uni.request=async args=>{
    const path=new URL(args.url).pathname
    const result=await request(args)
    observed.push({path,method:args.method,status:result.statusCode})
    if(delay && path.endsWith('/auth/wechat/exchange')){
      const held=delay;held.arrived();await held.release
    }
    return result
  }
  const guest=async code=>{
    storage.clear();const root=(await mount('customer',{},'same')).page
    global.uni.login=async()=>({code:'local-'+code})
    assert.equal(root.phase.value,'login')
    return root
  }
  async function show(root,name){
    await root.showProducts()
    const product=root.products.catalog.value.find(p=>p.product_name===name)
    assert.ok(product,'missing real public product '+JSON.stringify({
      phase:root.phase.value,store:root.shop.value?.store_id,productError:root.products.error.value,
      rootError:root.error.value,count:root.products.catalog.value.length,recent:observed.slice(-15)}))
    await root.products.openProduct(product.product_id)
    assert.equal(root.products.product.value?.product_id,product.product_id)
    return product
  }
  const verifyDetail=(root,p)=>{assert.equal(root.activeTab.value,'home');assert.ok(root.productPanel.value)
    assert.equal(root.products.view.value,'product');assert.equal(root.products.product.value?.product_id,p.product_id)}
  const readCount=p=>observed.filter(r=>r.method==='GET'&&r.path.endsWith('/products/'+p.product_id)).length
  try{
    let root,old,reads
    if(which==='primary'){
    root=await guest('customer');old=await show(root,'QA2 Original Detail');reads=readCount(old)
    assert.match(await productMarkup(root),/QA2 Original Detail/)
    await root.login()
    assert.equal(root.phase.value,'ready');verifyDetail(root,old);assert.equal(readCount(old),reads+1)
    const bound=await productMarkup(root)
    assert.match(bound,/QA2 Original Detail/);assert.match(bound,/直接提交购买需求/)
    await root.signOut()

    root=await guest('join-2');old=await show(root,'QA2 Original Detail')
    root.selectTab('me');await root.login();assert.equal(root.phase.value,'phone')
    await root.phone(undefined,'getPhoneNumber:fail user deny')
    assert.equal(root.phase.value,'phone');assert.equal(root.activeTab.value,'me')
    // Revalidate foreground while the original detail is hidden under My.
    root.suspendResult();await root.resumeVisible()
    reads=readCount(old)
    await root.phone('local-join-2-phone')
    assert.equal(root.phase.value,'ready');verifyDetail(root,old);assert.equal(readCount(old),reads+1)
    assert.match(await productMarkup(root),/QA2 Original Detail/)
    await root.signOut()
    }else{
    root=await guest('founder-2');old=await show(root,'QA2 Original Detail')
    await root.login();assert.equal(root.phase.value,'phone');verifyDetail(root,old);root.selectTab('me')
    const other=root.stores.value.findIndex(s=>s.store_name==='QA2 alternate public store')
    assert.ok(other>=0)
    const otherStore=root.stores.value[other].store_id
    await root.chooseStore({detail:{value:other}})
    reads=readCount(old)
    await root.phone('local-founder-2-phone')
    assert.equal(root.phase.value,'ready');assert.equal(root.shop.value.store_id,otherStore)
    assert.equal(readCount(old),reads);assert.equal(root.products.product.value,null)
    await root.signOut()

    // A real login response held during an explicit catalogue navigation may
    // not restore the cancelled detail after arrival. It is not a mock reply.
    root=await guest('customer');old=await show(root,'QA2 Original Detail')
    let arrive,release
    const arrived=new Promise(r=>{arrive=r})
    delay={arrived:arrive,release:new Promise(r=>{release=r})}
    const signing=root.login()
    await arrived
    await root.products.showProducts()
    reads=readCount(old);release();delay=null;await signing
    assert.equal(root.phase.value,'ready');assert.equal(readCount(old),reads)
    assert.notEqual(root.products.product.value?.product_id,old.product_id)
    await root.signOut()

    // Disable an actual product after the guest viewed it, using a separate
    // legitimate owner credential. Restoration must query and observe 404.
    root=await guest('customer');old=await show(root,'QA2 Alternate Detail')
    const send=async(path,method,body,token,audience,key)=>{
      const r=await fetch(endpoint.href+path,{method,headers:{'Content-Type':'application/json',
        'X-Miniapp-Client':audience,...(token?{Authorization:'Bearer '+token}:{}),...(key?{'Idempotency-Key':key}:{})},
        body:body?JSON.stringify(body):undefined})
      const packet=await r.json();assert.ok(r.ok,path+' '+r.status+' '+packet.code);return packet.data
    }
    const owner=await send('/auth/wechat/exchange','POST',{wx_login_code:'local-owner'},null,'customer')
    const staff=await send('/auth/session/switch','POST',{target_context:'staff'},owner.access_token,'customer')
    const listing=await send('/staff/products?q='+encodeURIComponent('QA2 Alternate Detail'),'GET',null,staff.access_token,'staff')
    const row=listing.items.find(x=>x.product_id===old.product_id);assert.ok(row)
    await send('/staff/products/'+row.sku_id,'PUT',{row_version:row.row_version,product_name:row.product_name,
      product_category_id:row.product_category_id,sale_price:row.sale_price,product_description:row.product_description,
      product_enabled:false,is_recommended:row.is_recommended},staff.access_token,'staff','qa2-close-public-detail')
    reads=readCount(old);await root.login()
    assert.equal(root.phase.value,'ready');assert.equal(readCount(old),reads+1)
    assert.equal(root.products.product.value,null);assert.ok(root.products.error.value)
    assert.ok(observed.some(r=>r.path.endsWith('/products/'+old.product_id)&&r.status===404))
    assert.doesNotMatch(await productMarkup(root),/QA2 Alternate Detail/)
    await root.signOut()
    }
    assert.ok(!observed.some(r=>r.method!=='GET' && /\/cart(?:\/|$)|\/product-orders(?:\/|$)/.test(r.path)),
      'no authentication or restoration may submit any cart/purchase')
    console.log(which==='primary'?
      'PASS product target login primary: direct bound and My→native denial/foreground/phone promotion, exact revalidated detail rendered, no cart/purchase writes.':
      'PASS product target login cancellation: restricted direct login preserves detail, explicit store and catalogue cancellation, real unavailable 404, no cart/purchase writes.')
  }finally{global.uni.request=request;global.uni.login=login;storage.clear()}
}
async function deniedWorkbenchTargets(){
  const login=global.uni.login,request=global.uni.request
  const requests=[]
  global.uni.request=async args=>{requests.push(new URL(args.url).pathname);return request(args)}
  try{
    global.uni.login=async()=>({code:'local-customer'})
    for(const target of [{to:'workbench'},{to:'workbench',store_id:'910001',message_id:'1'}]){
      storage.clear();global.lastFixtureRoute=''
      const root=(await mount('customer',target,'same')).page
      assert.equal(root.activeTab.value,'me');await root.login()
      assert.equal(root.phase.value,'ready');assert.equal(root.activeTab.value,'home')
      assert.match(root.error.value,/没有有效门店任职/)
      assert.equal(storage.has('newpet:staff:token'),false);assert.equal(global.lastFixtureRoute,'')
      await root.signOut()
    }
    assert.ok(!requests.some(p=>p.includes('/staff/')||p.endsWith('/auth/session/switch')))
    console.log('PASS ordinary customer denied plain workbench and workbench-message deep link: actual home selected, no staff requests/token.')
  }finally{global.uni.login=login;global.uni.request=request;storage.clear()}
}
async function run(){
  const compiled=require('esbuild').buildSync({entryPoints:[require.resolve('../apps/shared/launch-target.ts')],bundle:true,
    platform:'node',format:'cjs',write:false,define:{'import.meta.env.VITE_NEWPET_API_BASE':'""'}})
  const m=new (require('module'))();m._compile(compiled.outputFiles[0].text,'launch-target.cjs')
  const parse=m.exports.launchTarget,approved='https://shop.corpdomain.net/api/v1'
  const q=encodeURIComponent('https://shop.corpdomain.net/newpet/open?message_id=23&store_id=910001&to=workbench')
  assert.deepEqual(parse({q},approved),{kind:'message',id:'23',store:'910001',workbench:true})
  assert.equal(parse({q},'https://other.corpdomain.net/api/v1'),null)
  assert.equal(parse({q,to:'workbench'},approved),null)
  assert.equal(parse({scene:encodeURIComponent('message_id=1&message_id=2')},approved),null)
  assert.equal(parse({message_id:'01',to:'workbench'}),null)
  assert.equal(parse({invite_token:'x'.repeat(43),service_record_id:'2'}),null)
  await independentWechatSession()
  storage.clear()
  const root=(await mount('customer',{},'same')).page
  assert.equal(root.phase.value,'login');assert.ok(root.shop.value)
  assert.deepEqual(root.customerTabs.map(t=>t.label),['预约','首页','我的'])
  assert.equal(root.activeTab.value,'home');root.selectTab('me');assert.equal(root.activeTab.value,'me')
  await guestInboxIntent(root)
  assert.equal(root.context.value.staff_context,null)
  await assert.rejects(()=>root.api.rotate('staff'),e=>e.code==='ACTION_FORBIDDEN')
  assert.equal(storage.has('newpet:staff:token'),false)
  await root.signOut()
  global.uni.login=async()=>({code:'local-owner'});await root.login()
  const id=root.context.value.platform_user_id,old=storage.get('newpet:customer:token')
  assert.equal(root.context.value.staff_context.role_key,'merchant_owner')
  root.selectTab('me');assert.equal(root.activeTab.value,'me')
  const request=global.uni.request
  let resolve,started;const ready=new Promise(r=>{started=r})
  global.uni.request=async args=>{
    const result=await request(args)
    if(args.url.endsWith('/auth/session')&&args.header.Authorization==='Bearer '+old){
      started();await new Promise(r=>{resolve=r})
    }
    return result
  }
  const late=root.api.call('/auth/session');await ready
  try{
    await root.enterWorkbench()
    assert.equal(global.lastFixtureRoute,'/workbench/pages/index/index')
    assert.equal(storage.has('newpet:customer:token'),false);assert.ok(storage.get('newpet:staff:token'))
    resolve();await assert.rejects(late,/身份已更新/)
  }finally{global.uni.request=request}
  const shop=(await mount('staff',{},'same')).page
  assert.equal(shop.context.value.platform_user_id,id);assert.equal(shop.phase.value,'ready')
  assert.deepEqual(shop.staffTabs.map(x=>x.id),['workbench','business','quick','customers','me'])
  // A real inventory draft commits, the client loses its response, and the user changes modes.
  const intakePath='/staff/stock-intakes',body={stock_intake_method:'manual'}
  let originalID='',observedKey=''
  global.uni.request=async args=>{
    const r=await request(args)
    if(args.url.endsWith(intakePath)&&args.method==='POST'){
      assert.equal(r.statusCode,201);originalID=r.data.data.stock_intake_id;observedKey=args.header['Idempotency-Key']
      throw Error('lost original synthetic stock receipt')
    }
    return r
  }
  try{await assert.rejects(()=>shop.api.call(intakePath,'POST',body,'unified-stock-lost-01'))}
  finally{global.uni.request=request}
  assert.ok(originalID);assert.equal(observedKey,'unified-stock-lost-01')
  const firstStaff=storage.get('newpet:staff:token')
  await shop.leaveWorkbench()
  assert.equal(global.lastFixtureRoute,'/pages/index/index')
  assert.ok(storage.get('newpet:customer:token'));assert.equal(storage.has('newpet:staff:token'),false)
  const cold=(await mount('customer',{},'same')).page
  assert.equal(cold.context.value.platform_user_id,id)
  await cold.enterWorkbench()
  const resumed=(await mount('staff',{},'same')).page
  global.uni.request=async args=>{
    if(args.url.endsWith(intakePath)&&args.method==='POST')assert.equal(args.header['Idempotency-Key'],observedKey)
    return request(args)
  }
  try{
    const receipt=await resumed.api.call(intakePath,'POST',body,'new-screen-fresh-key-02')
    assert.equal(receipt.stock_intake_id,originalID)
    const original=await resumed.api.call(intakePath+'/'+originalID);assert.equal(original.stock_intake_id,originalID)
  }finally{global.uni.request=request}
  const secondStaff=storage.get('newpet:staff:token')
  const normal=(await mount('customer',{},'same')).page
  assert.equal(normal.context.value.platform_user_id,id);assert.equal(storage.has('newpet:staff:token'),false)
  for(const t of [old,firstStaff,secondStaff]){
    const r=await fetch(endpoint.href+'/auth/session',{headers:{Authorization:'Bearer '+t}})
    assert.equal(r.status,401);assert.equal((await r.json()).code,'SESSION_REVOKED')
  }
  const again=(await mount('customer',{},'same')).page
  await again.enterWorkbench()
  const work=(await mount('staff',{},'same')).page
  const notices=await work.api.call('/messages?store_id=910001&limit=50')
  const msg=notices.items.find(m=>m.jump_target?.kind==='appointment')
  assert.ok(msg);await work.leaveWorkbench()
  const link={to:'workbench',store_id:'910001',message_id:msg.message_id}
  await mount('customer',link,'same')
  assert.ok(global.lastFixtureRoute.startsWith('/workbench/pages/index/index?message_id='))
  const notification=(await mount('staff',link,'same')).page
  assert.equal(notification.inbox.opened.value?.message_id,msg.message_id)
  const reread=await notification.api.call('/messages?store_id=910001&limit=50')
  assert.equal(reread.items.find(m=>m.message_id===msg.message_id).read_status,true)
  await notification.leaveWorkbench()
  // 03g §11.1: preserve only after proof of the same current user and store;
  // a different user's booking dates must never survive a logout/login cycle.
  const warm=await mount('customer',{},'same')
  const d=warm.page
  d.adding.value=true;d.petName.value='QA unsubmitted';d.day.value='2031-05-19';d.time.value='14:37'
  d.suspendResult()
  global.uni.request=async args=>{if(args.url.endsWith('/auth/session'))throw Error('offline');return request(args)}
  try{await warm.onShow();assert.equal(d.resumeGate.value,'retry')}finally{global.uni.request=request}
  await d.resumeVisible();assert.equal(d.resumeGate.value,'');assert.ok(d.adding.value)
  assert.equal(d.petName.value,'QA unsubmitted');assert.equal(d.day.value,'2031-05-19')
  await d.signOut();global.uni.login=async()=>({code:'local-customer'});await d.login()
  assert.equal(d.adding.value,false);assert.equal(d.petName.value,'');assert.equal(d.day.value,'');assert.equal(d.time.value,'')
  console.log('PASS same-session foreground draft survives revalidation and offline retry; different user inherits no pet or appointment draft')
  const foreign='zz/../../'
  global.lastFixtureRoute=''
  await mount('customer',{invite_token:foreign},'same')
  assert.equal(global.lastFixtureRoute,'')
  console.log('PASS one-device real Vue + live HTTP: guest browse, no workbench for ordinary customer, owner switch, stale response discarded, role return and cold launch, all spent credentials rejected; lost stock write preserved original key/ID across switches; authenticated message route read back the original notice; external/malformed launch targets rejected.')
}
function guarded(name,task){
  let settled=false
  const watchdog=setTimeout(()=>{console.error('FAIL '+name+' timed out');process.exit(1)},120000)
  watchdog.unref()
  process.once('beforeExit',()=>{if(!settled){console.error('FAIL '+name+' ended before completion');process.exitCode=1}})
  task().catch(e=>{console.error(e);process.exitCode=1})
    .finally(()=>{settled=true;clearTimeout(watchdog)})
}
module.exports={guarded,productLoginTargets,deniedWorkbenchTargets}
if(require.main===module)guarded('single AppID Vue suite',run)
