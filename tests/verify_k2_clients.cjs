// Exercise the two actual Vue page setup functions with a synthetic uni/WeChat bridge and the live test server.
const assert = require('node:assert/strict')
const path = require('node:path')
const fs = require('node:fs')
const Module = require('node:module')
const { parse, compileScript } = require('@vue/compiler-sfc')
const { build } = require('esbuild')
const {createRenderer,h,nextTick} = require('vue')
const root = path.resolve(__dirname, '..')
const endpoint = new URL(process.argv[2])
assert.equal(endpoint.hostname, '127.0.0.1')
const storage = new Map()
let audience, show, load, offlineSession = false
const calls = []

global.uni = {
  getAccountInfoSync: () => ({ miniProgram: { envVersion: 'develop' } }),
  getStorageSync: key => storage.get(key),
  setStorageSync: (key,value) => storage.set(key,value),
  removeStorageSync: key => storage.delete(key),
  login: async () => ({code: audience === 'customer' ? 'local-customer' : 'local-owner'}),
  showToast: () => {},
  reLaunch: async ({url})=>{global.lastFixtureRoute=url},
  async request({url,method,data,header}) {
    const route = new URL(url)
    assert.equal(route.origin, endpoint.origin)
    calls.push([method,route.pathname,header['X-Miniapp-Client']])
    if (offlineSession && route.pathname.endsWith('/auth/session')) throw new Error('offline')
    const response = await fetch(url, {method,headers:{...header,'Content-Type':'application/json'},
      body: method==='GET' ? undefined : JSON.stringify(data)})
    return {statusCode:response.status,data:response.status===204?undefined:await response.json(),header:{
      [header['X-Miniapp-Client']==='staff'?'Link':'link']:response.headers.get('link'),
      'Content-Type':response.headers.get('content-type'),'x-request-id':response.headers.get('x-request-id')}}
  }
}
// Business scenarios use two people on separate simulated devices. Keep their *other-mode*
// slots distinct too; switching one person's app must not log a different person's device out.
global.k2Devices=Object.fromEntries(['staff','customer','same'].map(device=>[device,new Proxy({},{
  get(_,prop){const value=global.uni[prop]
    if(['getStorageSync','setStorageSync','removeStorageSync'].includes(prop))return (key,...args)=>{
      if(device!=='same' && key==='newpet:'+(device==='staff'?'customer':'staff')+':token')key='fixture:'+device+':'+key
      return value.call(global.uni,key,...args)
    }
    return typeof value==='function'?value.bind(global.uni):value
  }
})]))
let currentShare
global.captureK2Share = fn => { currentShare=fn }
global.captureK2Show = fn => { show=fn }

global.captureK3Load=fn=>{load=fn}

async function loadPageFile(role,name='index.vue',device=role==='staff'?'staff':'customer') {
  const file=['../../components/MessageCenter.vue','../../components/K2Login.vue'].includes(name)
    ?path.join(root,'apps/miniapp/src/components',path.basename(name))
    :path.join(root,'apps','miniapp','src',role==='customer'?'':'workbench','pages',role==='entry'?'entry':'index',name)
  const {descriptor}=parse(fs.readFileSync(file,'utf8'),{filename:file})
  const source=compileScript(descriptor,{id:role}).content
  const compiled=await build({
    stdin:{contents:source,sourcefile:file,loader:'ts',resolveDir:path.dirname(file)},absWorkingDir:root,
    define:{uni:'globalThis.k2Devices.'+device,'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(endpoint.href.replace(/\/$/,''))},
    bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    plugins:[{name:'wechat-page-harness', setup(ctx){
      ctx.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycle',namespace:'test'}))
      ctx.onResolve({filter:/\.vue$/},()=>({path:'component',namespace:'test'}))
      ctx.onLoad({filter:/.*/,namespace:'test'},obj=>({contents:obj.path==='lifecycle'
        ? 'export const onShow=globalThis.captureK2Show;export const onHide=()=>{};export const onUnload=()=>{};export const onLoad=globalThis.captureK3Load;export const onShareAppMessage=globalThis.captureK2Share' : 'export default {}'}))
    }}]
  })
  const mod=new Module(file,module)
  mod.paths=Module._nodeModulePaths(root)
  mod._compile(compiled.outputFiles[0].text,file+'.cjs')
  return mod.exports.default
}

// Shared route driver for every business fixture: a real customer exchange followed by
// member-checked rotation. It never creates a staff token or changes a response.
async function signInWorkbench(view,device='staff'){
  audience='staff'
  // Account switches now require explicitly ending the previous session.
  // Exercise its real logout, then the normal customer boot/login entry.
  if(global.k2Devices[device].getStorageSync('newpet:staff:token'))await view.api.logout()
  const root=mountCompiledSfc(await loadPageFile('customer','index.vue',device)),rootPage=root.setup
  try{
    await rootPage.api.boot()
    if(['ready','phone','rebind'].includes(rootPage.api.phase.value))await rootPage.api.logout()
    await rootPage.api.login()
    if(rootPage.api.phase.value!=='ready')throw Error('Use the enrollment page for an unverified person')
    await rootPage.enterWorkbench()
  }finally{root.unmount()}
  if(!storage.has('newpet:staff:token'))throw Error('Unable to enter workbench')
  if(view.refresh)await view.refresh();else await view.api.boot()
}
async function mount(role,options={},device=role==='staff'?'staff':'customer') {
  load=undefined;audience=role
  const component=await loadPageFile(role,'index.vue',device)
  const mounted=mountCompiledSfc(component),page=mounted.setup
  if(load)load(options)
  const onShow=show
  await onShow()
  // These existing journeys start at one known fixture shop. Select it through the real handler.
  if(role==='customer' && !page.shop.value && !page.storeBarrier.value && !Object.keys(options).length){
    const i=page.stores.value.findIndex(s=>s.store_id==='910001');if(i>=0)await page.chooseStore({detail:{value:i}})
  }
  if(role==='staff'){
    // Existing business regressions use two fixture people/devices. Log the workbench
    // person in through the real customer root and rotate; never mint or substitute a token.
    page.login=()=>signInWorkbench(page,device)
  }
  return {page,onShow,unmount:mounted.unmount}
}

// Call the compiled setup inside Vue's actual mount/effect scope: production page
// code captures its own renderer/proxy for $nextTick. A bare setup invocation
// cannot represent that contract. This narrow host tests setup, not native pixels.
function mountCompiledSfc(component,props={}) {
  const original=component.setup
  let bindings
  const wrapped={...component,setup(values,context){bindings=original(values,context);return bindings},render:()=>h('view')}
  const renderer=createRenderer({createElement:()=>({}),createText:()=>({}),createComment:()=>({}),
    insert(){},remove(){},patchProp(){},setText(){},setElementText(){},parentNode(){return null},nextSibling(){return null}})
  const app=renderer.createApp(wrapped,props)
  app.mount({})
  assert.ok(bindings,'compiled SFC setup did not run while mounted')
  return {setup:bindings,unmount:()=>app.unmount()}
}
async function mountComponent(role,name,props){
  audience=role
  const result=mountCompiledSfc(await loadPageFile(role,name),props)
  await nextTick()
  while(result.setup.busy?.value)await new Promise(resolve=>setTimeout(resolve,10))
  return result
}

// Drive both actual Vue setup functions. A native phone callback may arrive
// after confirmation, and device storage can fail independently of HTTP.
async function nativeLoginRecovery(){
  const original=global.uni,initial=new Map(storage),failures=[]
  try{
    const events=[]
    const gate=await mountComponent('customer','../../components/K2Login.vue',{
      phase:'phone',message:'',busy:false,prompt:17,cancelPending:false,
      onPhone:(...args)=>events.push(args)})
    gate.setup.nativePhone({detail:{errMsg:'getPhoneNumber:fail no permission'}})
    gate.setup.nativePhone({detail:{code:'synthetic-native-event',errMsg:'getPhoneNumber:ok'}})
    gate.unmount()
    assert.deepEqual(events,[[undefined,'getPhoneNumber:fail no permission',17],
      ['synthetic-native-event','getPhoneNumber:ok',17]])

    for(const role of ['customer','entry']){
      storage.clear()
      const check=(ok,reason)=>{if(!ok)failures.push(role+': '+reason)}
      const context={platform_user_id:'91',entry_mode:'customer',staff_context:null}
      const restricted={state:'wechat_authenticated',phone_bound:false}
      const session={state:'authenticated',token_type:'Bearer',access_token:'s'.repeat(43),context}
      const wxSession={state:'wechat_authenticated',token_type:'Bearer',access_token:'w'.repeat(43),context:restricted}
      const ok=data=>({statusCode:200,header:{},data:{data}})
      const error=(code,status=401)=>({statusCode:status,data:{code},header:{}})
      let fault='',bound=false,revoked=false,phones=0,wrongAuth=false
      const keys=[], cancels=[]
      global.uni={...original,
        getStorageSync(k){if(fault==='read')throw Error('transient device fault');return storage.get(k)},
        setStorageSync(k,v){if(fault==='write')throw Error('storage quota');storage.set(k,v)},
        async request({url,header,method,data}){
          const path=new URL(url).pathname
          if(path.endsWith('/stores'))return ok({items:[],next_cursor:null})
          if(path.endsWith('/auth/session')){
            if(method==='DELETE'){revoked=true;return {statusCode:204,header:{}}}
            if(header.Authorization==='Bearer '+wxSession.access_token)
              return revoked?error('SESSION_REVOKED'):ok(restricted)
            if(header.Authorization==='Bearer '+session.access_token && bound)return ok(context)
            return error('SESSION_REVOKED')
          }
          if(path.endsWith('/wechat/exchange')){revoked=false;return ok(bound?session:wxSession)}
          if(path.endsWith('/wechat/phone')){
            phones++
            if(header.Authorization!=='Bearer '+wxSession.access_token){
              wrongAuth=true
              return error('INVALID_AUTH_PROOF')
            }
            if(fault==='phone')return error('INVALID_AUTH_PROOF')
            return ok({state:'rebind_required',challenge_token:'r'.repeat(43)})
          }
          if(path.endsWith('/wechat/rebind/cancel')){
            if(header.Authorization!=='Bearer '+wxSession.access_token)wrongAuth=true
            cancels.push(data?.challenge_token)
            if(fault==='cancel-network')throw Error('lost cancellation receipt')
            if(fault==='cancel-unexpected')return ok({})
            return {statusCode:204,header:{}}
          }
          if(path.endsWith('/wechat/rebind')){
            if(header.Authorization!=='Bearer '+'r'.repeat(43))wrongAuth=true
            keys.push(header['Idempotency-Key'])
            if(fault==='network')throw Error('confirmation transport failure before commit')
            if(revoked)return error('INVALID_AUTH_PROOF')
            bound=true;revoked=true
            if(fault==='lost-success')throw Error('lost committed confirmation')
            return ok(session)
          }
          throw Error('Unexpected call in offline login fixture')
        }}
      const {page:{api}}=await mount(role)
      await api.login()
      check(api.phase.value==='phone' && !api.context.value &&
        storage.get('newpet:customer:token')===wxSession.access_token,'restricted login saved without granting User context')
      const prompt=api.authPrompt.value
      await api.phone(undefined,'getPhoneNumber:fail no permission',prompt)
      check(api.phase.value==='phone'&&api.message.value.includes('权限')&&phones===0,'native permission refusal leaves login unchanged')
      await api.phone(undefined,'getPhoneNumber:fail user deny',prompt)
      check(api.phase.value==='phone'&&phones===0,'native cancellation must not send a backend phone call')
      // Native callback while foreground revalidation is pending must follow
      // a newer verification, not wait forever on a superseded transport.
      const live=global.uni.request
      let oldResponse
      global.uni.request=()=>new Promise(resolve=>{oldResponse=resolve})
      const superseded=api.boot()
      const callback=api.phone(undefined,'getPhoneNumber:fail no permission',prompt)
      global.uni.request=live
      await api.boot();await callback
      check(api.phase.value==='phone'&&api.message.value.includes('权限')&&phones===0,
        'native callback must follow newest verified restricted session')
      oldResponse(ok(context));await superseded
      check(api.phase.value==='phone'&&!api.context.value,'stale session reply cannot promote restricted login')
      fault='phone';await api.phone('synthetic-bad-phone');fault=''
      check(api.phase.value==='phone'&&!api.context.value,'remote phone verification refusal preserves restricted login')
      fault='read';await api.boot()
      check(api.phase.value==='retry','storage read error has an explicit retry')
      fault='';await api.boot()
      check(api.phase.value==='phone','retry must recover the verified restricted login')
      await api.phone('synthetic-phone')
      check(api.phase.value==='rebind' && !bound,'explicit consent required')
      fault='read';await api.boot();fault='';await api.boot()
      check(api.phase.value==='rebind' && !bound,'retry restores pending consent, never auto-confirms it')
      fault='cancel-network';await api.cancelRebind();fault=''
      check(api.phase.value==='rebind' && api.cancelPending.value && !bound,'uncertain cancellation must block confirm')
      await api.rebind();check(keys.length===0,'a lost cancellation response cannot be followed by confirm')
      fault='cancel-unexpected';await api.cancelRebind();fault=''
      check(api.phase.value==='rebind' && api.cancelPending.value,'non-204 is not a verified cancellation')
      await api.cancelRebind()
      check(api.phase.value==='phone'&&!bound&&!api.cancelPending.value,'verified cancel leaves original binding and restricted login unchanged')
      check(cancels.length===3&&cancels.every(x=>x==='r'.repeat(43)),'cancel retry uses the same challenge')
      await api.rebind();check(keys.length===0,'cancelled challenge cannot be confirmed by old UI')
      await api.phone('synthetic-phone')
      fault='network';await api.rebind()
      check(api.phase.value==='rebind' && !api.context.value,'transport failure remains pending')
      fault='write';await api.rebind();fault=''
      check(keys.length===2 && !!keys[0] && keys[0]===keys[1],'uncertain confirmation must retain its original key')
      check(api.phase.value==='login' && !api.context.value && !storage.size &&
        api.message.value.includes('重新登录'),'confirmed rebind + storage error should offer login, not a dead confirm button')
      await api.rebind()
      check(keys.length===2,'a consumed confirmation cannot be repeated')
      await api.login()
      check(api.phase.value==='ready' && api.context.value?.platform_user_id==='91','fresh login after storage recovery')
      const count=phones
      await api.phone('late-callback',undefined,prompt);await api.phone()
      check(api.phase.value==='ready' && api.context.value?.platform_user_id==='91' &&
        phones===count && !wrongAuth && !api.message.value,'a late phone callback must not change the active session')

      // A response may fail after the server has committed a valid rebind. Its
      // challenge and restricted session must not be treated as reusable proof.
      await api.logout();bound=false;revoked=false
      await api.login()
      await api.phone('synthetic-phone')
      fault='lost-success';await api.rebind();fault=''
      check(api.phase.value==='rebind' && !api.context.value,'lost successful receipt grants no local User context')
      await api.rebind()
      check(api.phase.value==='login' && !storage.size,'spent restricted session is rejected on revalidation')
      check(keys.at(-1)===keys.at(-2),'lost successful confirmation repeated the original key')
      await api.login();check(api.phase.value==='ready','fresh exchange recovers confirmed account')
    }
    assert.deepEqual(failures,[])
    console.log('PASS login recovery: customer and enrollment Vue entry, restricted session, native denial/cancellation, remote refusal, transient storage, cancelled/lost rebind, explicit retry, late phone callback')
  }finally{global.uni=original;storage.clear();for(const [key,value] of initial)storage.set(key,value)}
}

async function main() {
  await nativeLoginRecovery()
  const customer=await mount('customer')
  assert.equal(customer.page.phase.value,'login')
  assert.equal(customer.page.shop.value.store_id,'910001')
  await customer.page.login()
  assert.equal(customer.page.phase.value,'ready')
  customer.page.petName.value='页面联调宠物';customer.page.breed.value='短毛猫';customer.page.petType.value='cat'
  await customer.page.savePet()
  assert.equal(customer.page.error.value,'')
  const pet=customer.page.pets.value.find(p=>p.pet_name==='页面联调宠物')
  customer.page.selected.value=[pet.pet_id]
  customer.page.choices.value[pet.pet_id]='910001'
  customer.page.day.value=new Date(Date.now()+3*86400000).toISOString().slice(0,10)
  customer.page.time.value='11:17'
  await customer.page.submit()
  assert.equal(customer.page.error.value,'')
  assert.equal(customer.page.appointment.value.appointment_status,'pending')
  const id=customer.page.appointment.value.appointment_id
  const staff=await mount('staff')
  assert.equal(staff.page.phase.value,'login')
  await staff.page.login()
  assert.ok(staff.page.appointments.value.some(a=>a.appointment_id===id))
  await staff.page.open(id);await staff.page.confirm()
  assert.equal(staff.page.error.value,'')
  assert.equal(staff.page.detail.value.appointment_status,'confirmed')
  const start=calls.length
  const cold=await mount('customer')
  assert.equal(cold.page.phase.value,'ready')
  assert.equal(cold.page.appointment.value.appointment_status,'confirmed')
  assert.ok(calls.slice(start).findIndex(x=>x[1].endsWith('/auth/session')) <
    calls.slice(start).findIndex(x=>x[1].endsWith('/customer/pets')))
  const token=storage.get('newpet:staff:token')
  offlineSession=true
  const retry=await mount('staff')
  assert.equal(retry.page.phase.value,'retry')
  assert.equal(retry.page.context.value,null)
  assert.equal(storage.get('newpet:staff:token'),token)
  offlineSession=false
  await retry.onShow()
  assert.equal(retry.page.phase.value,'ready')
  // A damaged 2xx and out-of-order lifecycle callbacks cannot manufacture a usable session.
  const original=global.uni.request,api=retry.page.api,good=retry.page.context.value
  const failures=[]
  const expect=(ok,reason)=>{if(!ok)failures.push(reason)}
  try{
    for(const broken of [null,{}, {...good,entry_mode:'unknown'}, {...good,staff_context:null},
                          {...good,platform_user_id:'18446744073709551616'}, {...good,staff_context:{...good.staff_context,role_key:'invalid'}},
                          {...good,staff_context:{...good.staff_context,store_id:''}}]){
      global.uni.request=async r=>new URL(r.url).pathname.endsWith('/auth/session')
        ?{statusCode:200,header:{},data:{data:broken}}:original(r)
      await api.boot()
      expect(api.phase.value==='retry'&&api.context.value===null&&storage.get('newpet:staff:token')===token,
        'damaged session must stay retryable')
    }
    let failLate
    global.uni.request=()=>new Promise((_,reject)=>{failLate=reject})
    const slow=api.boot()
    global.uni.request=original
    await api.boot()
    failLate(Error('old request failed'));await slow
    expect(api.phase.value==='ready'&&api.message.value===''&&api.context.value?.platform_user_id===good.platform_user_id,
      'stale failure must not cover an accepted session')
    let rejectOld
    global.uni.request=()=>new Promise(resolve=>{rejectOld=resolve})
    const stale401=api.boot()
    global.uni.request=original
    await api.boot()
    rejectOld({statusCode:401,data:{code:'SESSION_REVOKED'},header:{}})
    await stale401
    expect(api.phase.value==='ready'&&storage.get('newpet:staff:token')===token&&api.context.value?.platform_user_id===good.platform_user_id,
      'stale 401 from superseded same-token GET must not revoke newer verified UI')
    // Return a short cursor cycle. The test ceiling keeps the faulty version finite.
    let pages=0,aborted=false
    global.uni.request=async()=>{
      pages++
      if(pages>3)throw Error('unbounded list')
      return {statusCode:200,header:{},data:{data:{items:[],next_cursor:pages===2?'B':'A'}}}
    }
    try{await api.all('/staff/appointments')}catch{aborted=true}
    expect(aborted&&pages===3,'repeated page cursor must stop before the fourth request')
    global.uni.request=original
    const {getStorageSync:read,removeStorageSync:remove}=global.uni
    try{
      global.uni.getStorageSync=k=>{if(k==='newpet:staff:token')throw Error('synthetic token read failure');return read(k)}
      let unhandled=false
      try{await api.boot()}catch{unhandled=true}
      expect(!unhandled && api.phase.value==='retry'&&!api.context.value&&!!api.message.value,
        'storage failure on a foreground refresh must remain retryable')
      global.uni.getStorageSync=read
      await api.boot()
      expect(api.phase.value==='ready','a recovered read must restore the session')
      global.uni.removeStorageSync=k=>{if(k==='newpet:staff:token')throw Error('synthetic token removal failure');remove(k)}
      // A genuine expired credential must clear private state even on disk errors.
      storage.set('newpet:staff:token','X'.repeat(43))
      await api.boot()
      expect(api.phase.value==='login' && api.context.value===null,'expired on-disk credential cannot keep a live session')
      global.uni.removeStorageSync=remove
      storage.set('newpet:staff:token',token)
      await api.boot()
    }finally{global.uni.getStorageSync=read;global.uni.removeStorageSync=remove}
    assert.deepEqual(failures,[])
  }finally{global.uni.request=original}
  await retry.onShow();assert.equal(retry.page.phase.value,'ready')
  storage.set('newpet:staff:token','A'.repeat(43))
  await retry.onShow()
  assert.equal(retry.page.phase.value,'login')
  assert.equal(storage.has('newpet:staff:token'),false)
  assert.equal(retry.page.context.value,null)
  await invitationPreview()
  console.log('PASS both Vue pages: login, add pet, book, staff list/detail/confirm, customer cold readback, offline retry, expired credential')
}
async function invitationPreview(){
  // A user may edit an invitation code after reviewing another store, or while
  // its preview is still loading. Only the latest explicitly reviewed code counts.
  const login=global.uni.login,send=global.uni.request
  try{
    async function staff(code){
      global.uni.login=async()=>({code:'local-'+code})
      storage.clear()
      const e=(await mount('entry',{},'staff')).page
      await e.login()
      if(e.phase.value==='phone')await e.phone('local-'+code+'-phone')
      assert.equal(e.phase.value,'ready')
      if(e.context.value.staff_context){
        await e.api.rotate('staff')
        return (await mount('staff')).page
      }
      return {manage:e.team,context:e.context,signOut:async()=>{await e.api.logout();e.team.reset()},entry:e}
    }
    async function invite(page){
      const m=page.manage
      await m.run(m.createInvite);assert.equal(m.error.value,'')
      const token=m.invitation.value.invite_token
      const share=currentShare,button={from:'button',target:{id:'newpet-recruitment-share'}}
      const publicPath='/pages/index/index'
      page.selectStaffTab('me');page.staffPane.value='owner';page.openOwnerInvitation()
      assert.equal(share(button).path,publicPath,'the customer benefit-code gate may not share a staff invitation')
      page.panel.value='team';assert.equal(share(button).path,publicPath,'the team roster alone may not share an active invite')
      page.ownerTeamMode.value='invite'
      assert.equal(share(button).path,publicPath+'?invite_token='+encodeURIComponent(token))
      assert.equal(share({from:'menu'}).path,publicPath,'generic sharing must not include an invitation')
      assert.equal(share({from:'button',target:{id:'other'}}).path,publicPath)
      page.selectStaffTab('workbench')
      assert.equal(share(button).path,publicPath,'stale team button must not share from another tab')
      await page.signOut()
      assert.equal(share(button).path,publicPath)
      return token
    }
    const a=await invite(await staff('owner'))
    const founder=await staff('founder')
    founder.manage.storeName.value='第二家测试门店';founder.manage.storeAddress.value='合成地址'
    await founder.manage.run(founder.manage.register);assert.equal(founder.manage.error.value,'')
    await founder.entry.api.rotate('staff');const b=await invite((await mount('staff')).page)
    const joiner=await staff('join'),m=joiner.manage
    m.inviteToken.value=a;await m.run(m.readInvite);assert.ok(m.preview.value)
    m.inviteName.value='测试店员';m.inviteToken.value=b
    const count=()=>calls.filter(c=>c[1].endsWith('/staff-invitations/accept')).length
    const before=count()
    await m.run(m.join)
    assert.equal(count(),before,'changed token cannot use a prior store preview')
    assert.equal(m.preview.value,null)
    m.inviteToken.value=a
    global.uni.request=async args=>{
      const result=await send(args)
      if(args.url.endsWith('/staff-invitations/preview'))m.inviteToken.value=b
      return result
    }
    await m.run(m.readInvite);global.uni.request=send
    assert.equal(m.preview.value,null,'late preview cannot authorize a new code')
    await m.run(m.readInvite);assert.equal(m.preview.value.store_name,'第二家测试门店')
    m.inviteName.value='测试店员';await m.run(m.join)
    assert.equal(count(),before+1);assert.equal(m.error.value,'')
    await joiner.entry.api.rotate('staff');const joined=(await mount('staff')).page;assert.equal(joined.context.value.staff_context.staff_display_name,'测试店员')
    const drafts=['storeName','storeAddress','customerName','phone','wechat','petName','petBreed','arrivalDay','arrivalTime','closedDay','closedEndDay']
    for(const field of drafts)m[field].value='synthetic-'+field
    await joined.signOut();joiner.entry.team.reset()
    for(const field of drafts)assert.equal(m[field].value,'',field+' must be cleared on logout')
    console.log('PASS invitation edits before/after preview require reapproval; exactly one accepted join')
  }finally{global.uni.login=login;global.uni.request=send}
}
module.exports={mount,mountComponent,mountCompiledSfc,storage,calls,signInWorkbench,nativeLoginRecovery}
if(require.main===module){
  let settled=false
  // An unresolved promise by itself does not keep Node alive. Never let a
  // truncated test appear green just because its last Promise has no handles.
  const watchdog=setTimeout(()=>{console.error('FAIL K2 client suite timed out');process.exit(1)},300000)
  watchdog.unref()
  process.once('beforeExit',()=>{if(!settled){console.error('FAIL K2 client suite ended before completion');process.exitCode=1}})
  main().catch(e=>{console.error(e.stack||e.message);process.exitCode=1})
    .finally(()=>{settled=true;clearTimeout(watchdog)})
}
