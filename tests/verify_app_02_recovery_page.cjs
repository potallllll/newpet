'use strict'
// Compile and mount the actual customer home; only the native uni transport is replaced.
// All responses are local objects. There is no MySQL, live server, WeChat or network.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild'),Vue=require('vue')
const root=path.resolve(__dirname,'..'),home=path.join(root,'apps/miniapp/src/pages/index/index.vue')
const tags=new Set(['view','text','button','picker','input','textarea','checkbox','checkbox-group','switch','label'])
const origin='http://127.0.0.1:19027'
async function compileHome(){
  const compiled=await build({entryPoints:[home],bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(origin+'/api/v1')},
    plugins:[{name:'appointment-outcome-ui',setup(cx){
      cx.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycle',namespace:'stub'}))
      cx.onResolve({filter:/\.vue$/},a=>a.path.endsWith('index.vue')?
        {path:path.resolve(a.resolveDir,a.path),namespace:'actual-vue'}:{path:'other-child',namespace:'stub'})
      cx.onLoad({filter:/.*/,namespace:'stub'},a=>({contents:a.path==='lifecycle'?
        'export const onShow=f=>globalThis.appointmentFixtureShow=f;export const onLoad=()=>{};export const onHide=()=>{};export const onUnload=()=>{}':
        'export default {render(){return null}}'}))
      cx.onLoad({filter:/.*/,namespace:'actual-vue'},a=>{
        const parsed=parse(fs.readFileSync(a.path,'utf8'),{filename:a.path})
        assert.deepEqual(parsed.errors,[])
        return {contents:compileScript(parsed.descriptor,{id:'app-02-home',inlineTemplate:true,
          templateOptions:{compilerOptions:{hoistStatic:false,isCustomElement:k=>tags.has(k)}}}).content,resolveDir:path.dirname(a.path),loader:'ts'}
      })
    }}]})
  const mod=new Module(home,module);mod.paths=Module._nodeModulePaths(root)
  mod._compile(compiled.outputFiles[0].text,home+'.local.cjs');return mod.exports.default
}

if(!global.document)global.document={activeElement:null}
global.fetch=async()=>{assert.fail('Network is not used by this fixture')}
const n=(type,text='')=>({type,text,props:{},children:[],parent:null,style:{},value:'',addEventListener(){},removeEventListener(){}})
const detach=v=>{if(v.parent){const a=v.parent.children;a.splice(a.indexOf(v),1);v.parent=null}}
const renderer=Vue.createRenderer({createElement:n,createText:t=>n('#text',t),createComment:t=>n('#comment',t),
  setText:(v,t)=>{v.text=t},setElementText:(v,t)=>{v.text=t;v.children=[]},
  insert:(v,p,anchor)=>{detach(v);v.parent=p;const i=anchor?p.children.indexOf(anchor):-1;p.children.splice(i<0?p.children.length:i,0,v)},
  remove:detach,parentNode:v=>v.parent,nextSibling:v=>v.parent?.children[v.parent.children.indexOf(v)+1]||null,
  patchProp:(v,k,_old,x)=>v.props[k]=x})
const flatten=v=>[v,...v.children.flatMap(flatten)]
const content=v=>[typeof v.text==='string'?v.text:'',...v.children.map(content)].join('')
const tick=async()=>{for(let i=0;i<10;i++){await Promise.resolve();await Vue.nextTick()}}
const A='41',B='42',firstUser='51',secondUser='52',pet='29'
const TOKEN='newpet:customer:token',RECEIPT='newpet:customer:last-appointment:'
const NORMAL='提交给门店确认',CHECK='查看本店预约核对',RETRY='按原申请重试'
const REOPEN='重新查看这笔预约',SUBMITTED='预约申请已提交，等待门店确认；实际到店时间以门店确认结果为准'
const date='2032-02-10',time='10:45',starts=date+'T02:45:00Z'
const note='仅供合成测试的预约备注'
const stores=[{store_id:A,store_name:'甲店',store_address:'甲'},{store_id:B,store_name:'乙店',store_address:'乙'}]
const svc={service_item_id:'17',service_item_name:'测试洗护',service_category:'wash',reference_price:'20.00'}
const page=(items,next_cursor=null)=>({items,next_cursor})
const row=(id,store=A,when=starts,status='pending')=>({appointment_id:id,store_id:store,appointment_type:'wash',
  appointment_status:status,appointment_version:status==='pending'?'1':'2',requested_start_at:when,
  confirmed_start_at:status==='pending'?null:when,boarding_checkout_at:null,items:[{pet_id:pet,service_item_id:'17'}],
  active_proposal:null,store_response_reason:null,appointment_cancel_reason:null,special_request:null})
// The successful POST returns a summary, not the private special_request in GET detail.
function summary(id,overrides={}){
  const {special_request:_,...item}=row(id)
  return {...item,...overrides}
}
const proposal={reschedule_proposal_id:'94',reschedule_proposed_by_actor_type:'staff',
  reschedule_proposal_expires_at:'2032-02-10T00:00:00Z',requested_start_at:'2032-02-10T04:45:00Z',
  boarding_checkout_at:null,items:[{pet_id:pet,service_item_id:'17'}],store_response_reason:null}
const actions=['接受新时间','保留原预约','撤回申请','修改预约','取消预约','提交修改']
const requestId='11111111-1111-4111-8111-111111111111'
const ok=(data,statusCode=200)=>({statusCode,data:{data,request_id:requestId},header:{'Content-Type':'application/json','X-Request-ID':requestId}})
const problem=(statusCode,code,verified=true)=>({statusCode,data:verified?
  {type:'about:blank',title:'Known test Problem',status:statusCode,code,request_id:requestId}:
  {code,detail:'untrusted mock detail'},header:verified?{'Content-Type':'application/problem+json','X-Request-ID':requestId}:{}})
const deferred=()=>{let release,fail;const wait=new Promise((r,j)=>{release=r;fail=j});return {wait,release,fail}}
let component
async function fixture(options={}){
  let user=firstUser,token='fixture-a',sessionOutage=false,closed=false,selectedStore=null
  const storage=new Map([[TOKEN,token],['newpet:customer:last-store:'+firstUser,A],['newpet:customer:last-store:'+secondUser,A]]),writes=[],reads=[],requests=[],toasts=[],storageWrites=[],unexpected=[],replies=[]
  const own=new Map([[A,page([])],[B,page([])]]),details=new Map(options.details),rootNode=n('root'),decisions=[]
  if(options.stored)storage.set(RECEIPT+user,options.stored)
  global.uni={
    getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),getStorageSync:k=>storage.get(k),
    setStorageSync:(k,v)=>{
      if(k==='newpet:customer:last-store:'+user){
        assert.ok(selectedStore && selectedStore.id===v && selectedStore.user===user && [A,B].includes(v),'only this explicit authenticated store preference may persist')
        storage.set(k,v);return
      }
      assert.ok(k===TOKEN || k.startsWith(RECEIPT),'unexpected persistent content')
      if(k.startsWith(RECEIPT)){
        assert.deepEqual(Object.keys(v).sort(),['id','store'])
        if(options.failReceiptStorage)throw Error('mock optional reference storage failure')
      }
      storageWrites.push([k,JSON.parse(JSON.stringify(v))]);storage.set(k,v)
    },
    removeStorageSync:k=>storage.delete(k),showToast:x=>toasts.push(x.title),
    async request(request){
      const url=new URL(request.url),route=url.pathname.slice('/api/v1'.length)
      assert.equal(url.origin,origin);assert.equal(request.header['X-Miniapp-Client'],'customer')
      requests.push([request.method,route])
      if(route==='/stores' && request.method==='GET')return ok(page(stores))
      if(/^\/stores\/(41|42)$/.test(route))return ok(stores.find(s=>s.store_id===route.split('/').at(-1)))
      if(/^\/stores\/(41|42)\/business-hours$/.test(route))return ok({store_business_hours:[],store_temporary_closures:[]})
      if(/^\/stores\/(41|42)\/appointment-services$/.test(route))return ok(page(options.services || [svc]))
      if(/^\/stores\/(41|42)\/products$/.test(route))return ok(page([]))
      if(route==='/auth/session' && request.method==='GET'){
        if(sessionOutage)throw Error('synthetic session check timeout')
        assert.equal(request.header.Authorization,'Bearer '+token);return ok({entry_mode:'customer',platform_user_id:user,staff_context:null})
      }
      if(route==='/auth/session' && request.method==='DELETE')return ok(undefined,204)
      if(route==='/customer/pets')return ok(page(options.pets || [{pet_id:pet,pet_name:'测试宠物',pet_type:'cat'}]))
      // Initial home discovery is a separate, strictly scoped read-only flow.
      // Do not count it as the caller's explicit booking recovery/list/detail.
      if(request.method==='GET'&&/^\/customer\/stores\/(41|42)\/(orders|boardings|appointments)$/.test(route)&&url.search==='?limit=50'){
        assert.equal(request.header.Authorization,'Bearer '+token);assert.equal(request.data,undefined);assert.equal(request.header['Idempotency-Key'],undefined);return ok(page([]))
      }
      const decision=route.match(/^\/customer\/stores\/(41|42)\/appointments\/([1-9][0-9]*)\/reschedule-proposals\/([1-9][0-9]*)\/decide$/)
      if(decision && options.onDecision){
        assert.equal(request.method,'POST');assert.ok(request.header['Idempotency-Key'])
        assert.equal(request.header.Authorization,'Bearer '+token)
        const [,store,id,proposalId]=decision
        const attempt={store,id,proposalId,body:JSON.parse(JSON.stringify(request.data))}
        decisions.push(attempt);return ok(options.onDecision(attempt,details),200)
      }
      const appointment=route.match(/^\/customer\/stores\/(41|42)\/appointments(?:\/([1-9][0-9]*))?$/)
      if(appointment){
        const [,store,id]=appointment
        assert.equal(request.header.Authorization,'Bearer '+token)
        if(request.method==='POST' && !id){
          assert.ok(request.header['Idempotency-Key'])
          writes.push({store,key:request.header['Idempotency-Key'],body:JSON.parse(JSON.stringify(request.data)),token})
          const reply=replies.shift()
          assert.ok(reply,'unexpected extra booking POST')
          if(reply instanceof Error)throw reply
          return typeof reply==='function'?await reply():reply
        }
        assert.equal(request.method,'GET');assert.equal(request.data,undefined);assert.equal(request.header['Idempotency-Key'],undefined)
        reads.push([store,id || null,url.searchParams.get('cursor')])
        if(!id)return ok(own.get(store))
        assert.ok(details.has(store+':'+id),'unexpected appointment ID from customer page')
        const value=details.get(store+':'+id)
        return typeof value==='function'?await value():ok(value)
      }
      unexpected.push(route);throw Error('Unexpected fixture route: '+route)
    }
  }
  const app=renderer.createApp(component),warnings=[],vueErrors=[]
  app.config.warnHandler=m=>{if(!/^Failed to resolve component: (picker|checkbox|checkbox-group)\n/.test(m))warnings.push(m)}
  app.config.errorHandler=e=>vueErrors.push(e)
  app.mount(rootNode)
  const onShow=globalThis.appointmentFixtureShow
  await onShow();await tick()
  function all(){return flatten(rootNode)}
  const flag=(v,c)=>flatten(v).find(n=>String(n.props.class||'').split(/\s+/).includes(c))
  const button=label=>all().find(v=>v.type==='button' && (content(v).trim()===label||v.props['aria-label']===label||
    (String(v.props.class||'').split(/\s+/).includes('fd-appt-row')&&flag(v,'fd-detail-title')&&flag(v,'fd-flag')&&
     content(flag(v,'fd-detail-title')).trim()+' · '+content(flag(v,'fd-flag')).trim()===label)))
  const say=()=>content(rootNode)
  function press(label){
    const b=button(label);assert.ok(b,'Missing button: '+label);assert.equal(typeof b.props.onClick,'function')
    return b.props.onClick()
  }
  async function tap(label){await press(label);await tick()}
  function change(v,value){assert.ok(v);assert.equal(typeof v.props.onChange,'function');return v.props.onChange({detail:{value}})}
  function noteField(value){
    const field=all().find(v=>v.type==='textarea' && v.props.placeholder==='本次特殊要求（选填）')
    assert.ok(field);assert.equal(typeof field.props['onUpdate:modelValue'],'function');field.props['onUpdate:modelValue'](value)
  }
  async function fill({when=date,remark=note,ids=[pet],boarding=false}={}){
    await tap('预约')
    if(boarding){
      change(all().find(v=>v.type==='picker' && v.props.range?.[2]==='寄养'),2);await tick()
    }
    change(all().find(v=>v.type==='checkbox-group' && String(v.props.class||'').split(/\s+/).includes('fd-pets')),ids);await tick()
    const services=all().filter(v=>v.type==='picker' && v.props['range-key']==='service_item_name')
    assert.equal(services.length,boarding?0:ids.length)
    services.forEach((v,i)=>change(v,i))
    const days=all().filter(v=>v.type==='picker' && v.props.mode==='date')
    const times=all().filter(v=>v.type==='picker' && v.props.mode==='time')
    change(days[0],when);change(times[0],time)
    if(boarding){change(days[1],'2032-02-11');change(times[1],'08:30')}
    noteField(remark);await tick()
  }
  async function choose(store){
    selectedStore={user,id:store};try{await change(all().find(v=>v.type==='picker' && v.props['range-key']==='store_name'),store===A?0:1);await tick()}finally{selectedStore=null}
  }
  const awaiting=()=>{assert.ok(button(CHECK));assert.ok(button(RETRY));assert.equal(button(NORMAL),undefined)
    assert.match(say(),/提交结果待核对/)}
  const noAck=()=>{assert.deepEqual(toasts,[]);assert.deepEqual(storageWrites,[])}
  return {storage,writes,reads,requests,toasts,storageWrites,button,fill,tap,press,noteField,choose,awaiting,noAck,say,detailLabel:()=>content(all().find(v=>v.props.id==='own-appointment')),own,details,decisions,
    reply:val=>replies.push(val),scopeOutage:flag=>{sessionOutage=flag},
    async refresh(){await onShow();await tick()},
    async switchIdentity(id,access){
      user=id;token=access;storage.set(TOKEN,token);await onShow();await tick()
    },
    close(){if(!closed){closed=true;app.unmount()}assert.deepEqual(vueErrors,[]);assert.deepEqual(warnings,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(replies,[])}
  }
}

let checks=0
async function group(name,run,options){
  const f=await fixture(options)
  try{await run(f)}catch(e){try{f.close()}catch{/* preserve the primary assertion */}throw e}
  f.close()
  checks++;console.log('PASS '+name)
}

async function main(){
  assert.equal(process.versions.node.split('.')[0],'22','use locked Node 22')
  component=await compileHome()
  await group('01 ordinary 201 confirms exactly one request, exact-ID detail and only existing receipt reference',async f=>{
    await f.fill();f.details.set(A+':71',row('71'));f.reply(ok(row('71'),201));await f.tap(NORMAL)
    assert.equal(f.writes.length,1);assert.match(f.writes[0].key,/^k2-[a-z0-9-]+$/)
    assert.deepEqual(f.reads,[[A,'71',null]])
    assert.deepEqual(f.toasts,['已提交，等待门店确认'])
    assert.ok(f.say().includes(SUBMITTED));assert.doesNotMatch(f.say(),/预约成功/)
    assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'71'})
    assert.ok(f.button(NORMAL));assert.equal(f.button(CHECK),undefined)
  })
  await group('02 timeout, edited form, empty/fuzzy list and manually selected history are never proof',async f=>{
    await f.fill();const stall=deferred();f.reply(()=>stall.wait)
    const initial=f.press(NORMAL);await tick();f.noteField('修改中，不是原申请内容');await tick()
    stall.fail(Error('simulated client-side timeout only'))
    await initial;await tick();f.awaiting();f.noAck();assert.equal(f.writes.length,1)
    const frozen=JSON.stringify(f.writes[0].body)
    assert.equal(f.writes[0].body.special_request,note);assert.deepEqual(f.reads,[])
    await f.tap(CHECK);f.awaiting();assert.deepEqual(f.reads,[[A,null,null]]);f.noAck()
    f.own.set(A,page([summary('89')],'fixture/page+2'));await f.tap(CHECK)
    f.awaiting();assert.deepEqual(f.reads,[[A,null,null],[A,null,null]])
    assert.equal(f.writes.length,1);f.noAck()
    f.own.set(A,page([]));await f.tap('更多预约')
    assert.deepEqual(f.reads.at(-1),[A,null,'fixture/page+2'])
    assert.equal(f.writes.length,1);f.noAck()
    f.details.set(A+':89',row('89'));await f.tap('2032-02-10 10:45 · 待门店确认')
    f.awaiting();assert.deepEqual(f.toasts,[]);assert.equal(f.reads.at(-1)[1],'89')
    f.details.set(A+':72',row('72',A,starts,'confirmed'));f.reply(ok(row('72'),201));await f.tap(RETRY)
    assert.deepEqual(f.writes[0],f.writes[1]);assert.equal(f.reads.at(-1)[1],'72')
    assert.equal(JSON.stringify(f.writes[1].body),frozen)
    assert.ok(!f.say().includes(SUBMITTED));assert.match(f.say(),/原申请当前状态：已确认/)
    assert.deepEqual(f.toasts,['已核实原申请，请查看当前状态'])
    assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'72'})
    assert.ok(f.button(NORMAL));assert.equal(f.button(RETRY),undefined)
    assert.ok(!JSON.stringify([...f.storage]).includes(note))
  })
  for(const [code,status,verified] of [['DEPENDENCY_UNAVAILABLE',503,true],['INTERNAL_ERROR',500,true],
    ['REQUEST_FAILED',408,false],['INVALID_REQUEST',400,false]]){
    await group('unknown '+status+(verified?' application':' gateway')+' stays pending and never resubmits',async f=>{
      await f.fill();f.reply(problem(status,code,verified));await f.tap(NORMAL)
      f.awaiting();f.noAck();assert.equal(f.writes.length,1);assert.deepEqual(f.reads,[])
      assert.doesNotMatch(f.say(),/untrusted mock detail/)
    })
  }
  await group('07 trusted first 422 remains an ordinary refusal; correction is a new deliberate request',async f=>{
    await f.fill();f.reply(problem(422,'STORE_NOT_OPEN'));await f.tap(NORMAL)
    assert.ok(f.button(NORMAL));assert.equal(f.button(RETRY),undefined);assert.match(f.say(),/门店休息/)
    f.noAck();f.details.set(A+':75',row('75',A,'2032-02-12T02:45:00Z'))
    f.reply(ok(row('75',A,'2032-02-12T02:45:00Z'),201));await f.fill({when:'2032-02-12'});await f.tap(NORMAL)
    assert.equal(f.writes.length,2);assert.notEqual(f.writes[0].key,f.writes[1].key)
    assert.notEqual(f.writes[0].body.requested_start_at,f.writes[1].body.requested_start_at)
  })
  await group('08 initial 503 and later 422/409 leave original key/body, no success or unlock',async f=>{
    await f.fill();f.reply(problem(503,'DEPENDENCY_UNAVAILABLE'));await f.tap(NORMAL)
    f.reply(problem(422,'STORE_NOT_OPEN'));await f.tap(RETRY);f.awaiting();f.noAck()
    f.reply(problem(409,'IDEMPOTENCY_CONFLICT'));await f.tap(RETRY);f.awaiting();f.noAck()
    assert.equal(f.writes.length,3);assert.deepEqual(f.writes[0],f.writes[1]);assert.deepEqual(f.writes[0],f.writes[2])
  })
  await group('09 malformed direct success, a wrong store or invalid ID are not original acknowledgments',async f=>{
    await f.fill();f.reply(ok(row('91',B),201));await f.tap(NORMAL)
    f.awaiting();f.noAck()
    f.reply(ok({appointment_id:'91',store_id:A},201));await f.tap(RETRY);f.awaiting();f.noAck()
    f.reply(ok(row('18446744073709551616'),201));await f.tap(RETRY);f.awaiting();f.noAck()
    f.reply(ok(row('93'),201));f.details.set(A+':93',row('93'));await f.tap(RETRY)
    assert.equal(f.writes.length,4);assert.ok(f.writes.every(x=>JSON.stringify(x)===JSON.stringify(f.writes[0])))
    assert.deepEqual(f.reads,[[A,'93',null]])
  })
  await group('10 repeat tap while waiting never sends a second write',async f=>{
    await f.fill();const stall=deferred();f.reply(()=>stall.wait)
    const first=f.press(NORMAL);const second=f.press(NORMAL);await tick()
    assert.equal(f.writes.length,1);stall.release(problem(503,'DEPENDENCY_UNAVAILABLE'))
    await Promise.all([first,second]);await tick();f.awaiting();f.noAck()
  })
  await group('11 old store completion cannot write receipt or toast; returning keeps old request separate',async f=>{
    await f.fill();const stall=deferred();f.reply(()=>stall.wait)
    const pending=f.press(NORMAL);await tick();await f.choose(B);assert.equal(f.button(RETRY),undefined)
    stall.release(ok(row('79'),201));await pending;await tick()
    f.noAck();assert.deepEqual(f.reads,[]);assert.ok(f.button(NORMAL))
    await f.choose(A);f.awaiting();assert.equal(f.writes.length,1)
    f.reply(ok(row('79'),201));f.details.set(A+':79',row('79'));await f.tap(RETRY)
    assert.deepEqual(f.writes[0],f.writes[1]);assert.deepEqual(f.reads,[[A,'79',null]])
  })
  await group('12 old account completion is discarded even when store unchanged',async f=>{
    await f.fill();const stall=deferred();f.reply(()=>stall.wait)
    const waiting=f.press(NORMAL);await tick();await f.switchIdentity(secondUser,'fixture-b')
    stall.release(ok(row('80'),201));await waiting;await tick()
    f.noAck();assert.ok(f.button(NORMAL));assert.equal(f.button(RETRY),undefined);assert.deepEqual(f.reads,[])
    await f.switchIdentity(firstUser,'fixture-a-new')
    assert.equal(f.button(RETRY),undefined);assert.equal(f.writes.length,1)
  })
  await group('13 same authenticated account after a transient session read outage regains the original key without sending',async f=>{
    await f.fill();f.reply(problem(503,'DEPENDENCY_UNAVAILABLE'));await f.tap(NORMAL)
    f.scopeOutage(true);await f.refresh();assert.equal(f.button(RETRY),undefined);f.noAck()
    f.scopeOutage(false);await f.switchIdentity(firstUser,'fixture-same-user-new-session');f.awaiting()
    assert.equal(f.writes.length,1);f.details.set(A+':82',row('82'));f.reply(ok(row('82'),201));await f.tap(RETRY)
    assert.equal(f.writes[1].token,'fixture-same-user-new-session')
    const {token:_token,...first}=f.writes[0],{token:_new,...retried}=f.writes[1];assert.deepEqual(first,retried)
  })
  await group('14 sign-out discards pending in memory, only authorized current account may act',async f=>{
    await f.fill();f.reply(problem(503,'DEPENDENCY_UNAVAILABLE'));await f.tap(NORMAL)
    f.awaiting();await f.tap('退出登录');assert.equal(f.button(RETRY),undefined);assert.equal(f.storage.get(TOKEN),undefined)
    await f.switchIdentity(firstUser,'fixture-a-another-login')
    assert.ok(f.button(NORMAL));assert.equal(f.button(RETRY),undefined);assert.equal(f.writes.length,1);f.noAck()
  })
  await group('15 exact receipt remains valid if optional last-viewed storage fails',async f=>{
    await f.fill();f.reply(ok(row('85'),201));f.details.set(A+':85',row('85'));await f.tap(NORMAL)
    assert.deepEqual(f.toasts,['已提交，等待门店确认']);assert.deepEqual(f.reads,[[A,'85',null]])
    assert.equal(f.storage.has(RECEIPT+firstUser),false);assert.ok(f.button(NORMAL))
  },{failReceiptStorage:true})
  await group('16 authorized manual row click does not accept same-store wrong ID detail as its original',async f=>{
    await f.fill();f.reply(problem(503,'DEPENDENCY_UNAVAILABLE'));await f.tap(NORMAL);f.own.set(A,page([summary('77')]))
    await f.tap(CHECK);f.details.set(A+':77',row('78'))
    await f.tap('2032-02-10 10:45 · 待门店确认')
    f.awaiting();f.noAck();assert.deepEqual(f.reads,[[A,null,null],[A,'77',null]])
    assert.doesNotMatch(f.say(),/预约详情/)
  })
  await group('17 unmount cannot persist, expose or claim a late original response',async f=>{
    await f.fill();const stall=deferred();f.reply(()=>stall.wait)
    const waiting=f.press(NORMAL);await tick();f.close()
    stall.release(ok(row('98'),201));await waiting;await tick()
    f.noAck();assert.deepEqual(f.reads,[])
  })
  await group('18 same-store receipts must match the frozen time, type, pet, service and pending state',async f=>{
    await f.fill()
    const mismatches=[
      {requested_start_at:'2032-02-11T02:45:00Z'},{requested_start_at:'2032-02-10T02:45:00'},
      {requested_start_at:'2032-02-10T02:45:00.000001Z'},{appointment_type:'groom'},
      {items:[{pet_id:'30',service_item_id:'17'}]},{items:[{pet_id:pet,service_item_id:'18'}]},
      {items:[null]},{items:[{pet_id:pet}]},{boarding_checkout_at:starts},{appointment_status:'confirmed'},{appointment_status:'expired'},
      {confirmed_start_at:starts},{active_proposal:{}},{store_response_reason:'changed'},{appointment_cancel_reason:'no_show'}
    ]
    for(const [index,fields] of mismatches.entries()){
      f.reply(ok(summary('101',fields),201));await f.tap(index?RETRY:NORMAL)
      f.awaiting();f.noAck();assert.deepEqual(f.reads,[]);assert.equal(f.writes.length,index+1)
      assert.deepEqual(f.writes[index],f.writes[0])
    }
    f.reply(ok(summary('102',{requested_start_at:'2032-02-10T10:45:00.000+08:00'}),201))
    f.details.set(A+':102',row('102'));await f.tap(RETRY)
    assert.deepEqual(f.reads,[[A,'102',null]]);assert.equal(f.button(RETRY),undefined)
    assert.deepEqual(f.writes.at(-1),f.writes[0]);assert.ok(f.say().includes(SUBMITTED))
  })
  const pets=[{pet_id:pet,pet_name:'甲',pet_type:'dog'},{pet_id:'30',pet_name:'乙',pet_type:'cat'}]
  await group('19 multi-pet receipt may reorder complete pairs, not drop, duplicate, or swap assignments',async f=>{
    await f.fill({ids:[pet,'30']})
    const one={pet_id:pet,service_item_id:'17'},two={pet_id:'30',service_item_id:'18'}
    for(const items of [[one],[one,one],[{...one,service_item_id:'18'},{...two,service_item_id:'17'}]]){
      f.reply(ok(summary('103',{items}),201));await f.tap(f.writes.length?RETRY:NORMAL)
      f.awaiting();f.noAck();assert.deepEqual(f.reads,[])
    }
    const items=[two,one]
    f.reply(ok(summary('104',{items}),201));f.details.set(A+':104',{...row('104'),items});await f.tap(RETRY)
    assert.deepEqual(f.writes[0].body.items,[one,two]);assert.equal(f.writes.length,4)
    for(const write of f.writes)assert.deepEqual(write,f.writes[0])
    assert.deepEqual(f.reads,[[A,'104',null]]);assert.ok(f.say().includes(SUBMITTED))
  },{pets,services:[svc,{...svc,service_item_id:'18',service_item_name:'测试洗护二'}]})
  await group('20 boarding receipt matches exact checkout instant and pets without service IDs',async f=>{
    await f.fill({ids:[pet,'30'],boarding:true})
    const fields={appointment_type:'boarding',boarding_checkout_at:'2032-02-11T00:30:00Z',items:[{pet_id:pet},{pet_id:'30'}]}
    for(const changes of [{boarding_checkout_at:null},{boarding_checkout_at:'2032-02-11T00:31:00Z'},
      {items:[{pet_id:pet,service_item_id:'17'},{pet_id:'30'}]}]){
      f.reply(ok(summary('105',{...fields,...changes}),201));await f.tap(f.writes.length?RETRY:NORMAL)
      f.awaiting();f.noAck();assert.deepEqual(f.reads,[])
    }
    f.reply(ok(summary('106',fields),201));f.details.set(A+':106',{...row('106'),...fields});await f.tap(RETRY)
    assert.equal(f.writes[0].body.boarding_checkout_at,'2032-02-11T08:30:00+08:00')
    assert.deepEqual(f.writes[0].body.items,fields.items);assert.equal(f.writes.length,4)
    for(const write of f.writes)assert.deepEqual(write,f.writes[0])
    assert.deepEqual(f.reads,[[A,'106',null]]);assert.ok(f.say().includes(SUBMITTED))
  },{pets})
  await group('21 verified POST and failed GET remove stale detail; exact-ID retry is read only even without storage',async f=>{
    f.own.set(A,page([summary('107')]));await f.tap('查看本店预约')
    f.details.set(A+':107',{...row('107'),store_response_reason:'上一笔预约的信息'})
    await f.tap('2032-02-10 10:45 · 待门店确认');assert.match(f.say(),/上一笔预约的信息/)
    await f.fill();f.reply(ok(summary('108'),201))
    f.details.set(A+':108',()=>problem(502,'BAD_GATEWAY',false));await f.tap(NORMAL)
    assert.match(f.say(),/不要重复提交/);assert.doesNotMatch(f.say(),/预约详情|上一笔预约的信息|untrusted mock detail/)
    assert.deepEqual(f.toasts,[]);assert.ok(f.button(REOPEN));assert.equal(f.button(RETRY),undefined)
    assert.equal(f.storage.has(RECEIPT+firstUser),false)
    f.details.set(A+':108',row('108',A,starts,'confirmed'));await f.tap(REOPEN)
    assert.deepEqual(f.reads.slice(-2),[[A,'108',null],[A,'108',null]]);assert.equal(f.writes.length,1)
    assert.equal(f.button(REOPEN),undefined);assert.match(f.say(),/原申请当前状态：已确认/)
    assert.ok(!f.say().includes(SUBMITTED))
  },{failReceiptStorage:true})
  await group('22 a malformed, wrong store, or wrong ID detail does not undo a verified original receipt',async f=>{
    await f.fill();f.reply(ok(summary('109'),201))
    for(const value of [row('110'),row('109',B),row('109',A,'invalid'),{...row('109'),appointment_status:'bogus'}]){
      f.details.set(A+':109',value);await f.tap(f.writes.length?REOPEN:NORMAL)
      assert.ok(f.button(REOPEN));assert.equal(f.button(RETRY),undefined);assert.doesNotMatch(f.say(),/预约详情|bogus/)
      assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'109'});assert.deepEqual(f.toasts,[])
    }
    f.details.set(A+':109',row('109'));await f.tap(REOPEN)
    assert.equal(f.writes.length,1);assert.equal(f.reads.length,5);assert.ok(f.say().includes(SUBMITTED))
    for(const read of f.reads)assert.deepEqual(read,[A,'109',null])
  })
  await group('23 a fast decision or amendment is live detail, not the pending replay snapshot',async f=>{
    await f.fill();f.reply(ok(summary('111'),201))
    f.details.set(A+':111',row('111',A,'2032-02-11T02:45:00Z','confirmed'));await f.tap(NORMAL)
    assert.ok(!f.say().includes(SUBMITTED));assert.match(f.say(),/原申请当前状态：已确认/)
    assert.match(f.say(),/2032-02-11 10:45/)
    assert.deepEqual(f.toasts,['已核实原申请，请查看当前状态'])
    assert.equal(f.writes.length,1)
  })
  await group('24 a late detail from the previous store cannot leak its receipt or status',async f=>{
    await f.fill();f.reply(ok(summary('112'),201));const stall=deferred()
    f.details.set(A+':112',()=>stall.wait);const submit=f.press(NORMAL);await tick()
    assert.deepEqual(f.reads,[[A,'112',null]]);await f.choose(B)
    stall.release(ok(row('112')));await submit;await tick()
    assert.equal(f.button(REOPEN),undefined);assert.doesNotMatch(f.say(),/预约详情|原申请当前状态|预约申请已提交/)
    assert.deepEqual(f.toasts,[]);assert.equal(f.writes.length,1)
  })
  await group('25 an account change cannot inherit an original receipt read retry',async f=>{
    await f.fill();f.reply(ok(summary('113'),201));f.details.set(A+':113',()=>problem(502,'BAD_GATEWAY',false))
    await f.tap(NORMAL);assert.ok(f.button(REOPEN));await f.switchIdentity(secondUser,'fixture-b')
    assert.equal(f.button(REOPEN),undefined);assert.doesNotMatch(f.say(),/预约详情|原申请当前状态|预约申请已提交/)
    assert.deepEqual(f.reads,[[A,'113',null]]);assert.equal(f.writes.length,1)
  })
  await group('26 refresh after confirmed detail cannot keep a stale action panel if the new detail is malformed',async f=>{
    await f.fill();f.reply(ok(summary('114'),201));f.details.set(A+':114',row('114'));await f.tap(NORMAL)
    assert.ok(f.say().includes(SUBMITTED));assert.ok(f.button('取消预约'))
    f.details.set(A+':114',{...row('114'),requested_start_at:'bad-time'});await f.tap('查看最新状态')
    assert.ok(!f.say().includes(SUBMITTED));assert.equal(f.button('取消预约'),undefined);assert.ok(f.button(REOPEN))
    assert.deepEqual(f.reads,[[A,'114',null],[A,'114',null]]);assert.equal(f.writes.length,1)
  })
  await group('27 unmount between verified receipt and detail prevents late storage or feedback',async f=>{
    await f.fill();f.reply(ok(summary('115'),201));const stall=deferred()
    f.details.set(A+':115',()=>stall.wait);const submit=f.press(NORMAL);await tick()
    assert.deepEqual(f.reads,[[A,'115',null]]);assert.equal(f.storageWrites.length,1);f.close()
    stall.release(ok(row('115')));await submit;await tick()
    assert.deepEqual(f.toasts,[]);assert.equal(f.storageWrites.length,1);assert.equal(f.writes.length,1)
  })
  function rejectDetail(f,confirmedReceipt=true){
    assert.ok(f.button(REOPEN));for(const label of actions)assert.equal(f.button(label),undefined)
    assert.doesNotMatch(f.say(),/预约详情|原申请当前状态|bogus/)
    assert.equal(f.say().includes('预约申请已提交'),confirmedReceipt)
  }
  await group('28 frozen projection rejects inconsistent status, proposer, no-show or malformed proposal',async f=>{
    await f.fill();f.reply(ok(summary('150'),201))
    const invalid=[
      {appointment_status:'awaiting_customer',active_proposal:null},
      {appointment_status:'awaiting_store',active_proposal:null},
      {appointment_status:'awaiting_customer',active_proposal:{...proposal,reschedule_proposed_by_actor_type:'customer'}},
      {appointment_status:'awaiting_store',active_proposal:proposal},
      {appointment_status:'awaiting_customer',active_proposal:{...proposal,reschedule_proposed_by_actor_type:'owner'}},
      {active_proposal:proposal},
      {appointment_status:'confirmed',active_proposal:proposal},
      {appointment_status:'pending',appointment_cancel_reason:'no_show'},
      {appointment_status:'cancelled',appointment_cancel_reason:'arbitrary'},
      ...[
        {reschedule_proposal_id:''},{reschedule_proposal_id:'18446744073709551616'},{items:[]},
        {items:[{pet_id:pet},{pet_id:pet,service_item_id:'17'}]},{items:[{pet_id:pet,service_item_id:null}]},
        {reschedule_proposal_expires_at:'2032-02-10T00:00:00'},{boarding_checkout_at:'2032-02-11'},
      ].map(fields=>({appointment_status:'awaiting_customer',active_proposal:{...proposal,...fields}}))
    ]
    for(const [i,overrides] of invalid.entries()){
      f.details.set(A+':150',{...row('150'),...overrides});await f.tap(i?REOPEN:NORMAL)
      rejectDetail(f);assert.equal(f.writes.length,1);assert.deepEqual(f.toasts,[]);assert.deepEqual(f.decisions,[])
    }
    assert.equal(f.reads.length,invalid.length);assert.ok(f.reads.every(x=>x[0]===A&&x[1]==='150'))
    f.details.set(A+':150',{...row('150',A,starts,'cancelled'),appointment_cancel_reason:'no_show'})
    await f.tap(REOPEN);assert.match(f.say(),/未到店/);assert.equal(f.button(REOPEN),undefined)
    for(const label of actions)assert.equal(f.button(label),undefined)
  })
  for(const [status,actor,label,decision] of [['awaiting_customer','staff','接受新时间','accept'],
    ['awaiting_store','customer','撤回申请','withdraw']]){
    await group('lawful '+actor+' proposal remains actionable through its existing exact-ID route',async f=>{
      await f.fill();f.reply(ok(summary('151'),201))
      f.details.set(A+':151',{...row('151'),appointment_status:status,appointment_version:'2',
        active_proposal:{...proposal,reschedule_proposed_by_actor_type:actor}})
      await f.tap(NORMAL);assert.ok(f.button(label));assert.equal(f.button(REOPEN),undefined)
      assert.equal(f.button(decision==='accept'?'撤回申请':'接受新时间'),undefined)
      assert.equal(!!f.button('保留原预约'),decision==='accept');assert.equal(f.button('修改预约'),undefined)
      await f.tap(label)
      assert.deepEqual(f.decisions,[{store:A,id:'151',proposalId:'94',body:{appointment_version:'2',decision}}])
      assert.deepEqual(f.reads,[[A,'151',null],[A,'151',null],[A,null,null]])
      assert.equal(f.writes.length,1);assert.equal(f.button(REOPEN),undefined)
      assert.equal(f.button('接受新时间'),undefined);assert.equal(f.button('撤回申请'),undefined)
      assert.match(f.say(),/原申请当前状态：已确认/)
    },{onDecision(attempt,details){const updated={...row(attempt.id,A,starts,'confirmed'),appointment_version:'3'}
      details.set(attempt.store+':'+attempt.id,updated);return updated}})
  }
  await group('31 current and proposed boarding checkout must be usable and later than the effective start',async f=>{
    await f.fill({boarding:true})
    const end='2032-02-11T00:30:00Z'
    const fields={appointment_type:'boarding',boarding_checkout_at:end,items:[{pet_id:pet}]}
    f.reply(ok(summary('152',fields),201))
    const valid={...row('152'),...fields}
    const bad=[
      {...valid,boarding_checkout_at:null},{...valid,boarding_checkout_at:'not-a-date'},
      {...valid,boarding_checkout_at:starts},
      {...valid,appointment_status:'awaiting_customer',active_proposal:{...proposal,items:[{pet_id:pet}],boarding_checkout_at:null}},
      {...valid,appointment_status:'awaiting_customer',active_proposal:{...proposal,items:[{pet_id:pet}],boarding_checkout_at:proposal.requested_start_at}},
    ]
    for(const [i,detail] of bad.entries()){
      f.details.set(A+':152',detail);await f.tap(i?REOPEN:NORMAL);rejectDetail(f)
      assert.equal(f.writes.length,1);assert.deepEqual(f.toasts,[])
    }
    // A previous arrival may be later than the accepted one; compare with confirmed_start_at.
    f.details.set(A+':152',{...valid,appointment_status:'confirmed',confirmed_start_at:'2032-02-09T02:45:00Z',
      boarding_checkout_at:'2032-02-09T05:00:00Z',appointment_version:'2'})
    await f.tap(REOPEN);assert.match(f.say(),/原申请当前状态：已确认/);assert.ok(f.button('修改预约'))
    await f.tap('修改预约');assert.match(f.say(),/新离店日期/);assert.match(f.say(),/2032-02-09/)
    assert.equal(f.writes.length,1);assert.ok(f.reads.every(x=>x[0]===A&&x[1]==='152'))
  })
  await group('32 invalid hand-selected history hides stale actions; recovery rereads the selected ID only',async f=>{
    f.own.set(A,page([summary('153'),summary('154',{requested_start_at:'2032-02-11T02:45:00Z'})]));await f.tap('查看本店预约')
    f.details.set(A+':153',row('153'));await f.tap('2032-02-10 10:45 · 待门店确认');assert.ok(f.button('修改预约'))
    f.details.set(A+':154',{...row('154',A,'2032-02-11T02:45:00Z'),active_proposal:proposal})
    await f.tap('2032-02-11 10:45 · 待门店确认');rejectDetail(f,false)
    assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'153'})
    f.details.set(A+':154',row('154',A,'2032-02-11T02:45:00Z'));await f.tap(REOPEN)
    assert.deepEqual(f.reads,[[A,null,null],[A,'153',null],[A,'154',null],[A,'154',null]])
    assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'154'})
    assert.ok(f.button('修改预约'));assert.equal(f.button(REOPEN),undefined);assert.equal(f.writes.length,0)
  })
  await group('33 cached reference is not proof and has the same read-only guard after relaunch',async f=>{
    rejectDetail(f,false);f.noAck()
    f.details.set(A+':155',row('155'));await f.tap(REOPEN)
    assert.deepEqual(f.reads,[[A,'155',null],[A,'155',null]]);assert.equal(f.button(REOPEN),undefined)
    assert.ok(f.button('修改预约'));assert.equal(f.writes.length,0);assert.deepEqual(f.decisions,[])
  },{stored:{store:A,id:'155'},details:[[A+':155',{...row('155'),appointment_status:'awaiting_customer'}]]})
  await group('34 exact stale retry cannot be invoked after a store switch',async f=>{
    await f.fill();f.reply(ok(summary('156'),201));f.details.set(A+':156',{...row('156'),items:[]})
    await f.tap(NORMAL);rejectDetail(f)
    const clicked=f.button(REOPEN).props.onClick
    await f.choose(B);await clicked();await tick()
    assert.equal(f.button(REOPEN),undefined);assert.equal(f.writes.length,1);assert.deepEqual(f.reads,[[A,'156',null]])
    assert.doesNotMatch(f.say(),/预约申请已提交|预约详情/)
  })
  await group('35 ambiguous submission survives malformed list dates, scope, state, IDs, and cursor',async f=>{
    await f.fill();f.reply(Error('synthetic client-side timeout'));await f.tap(NORMAL)
    const bad=[
      page([summary('251',{requested_start_at:'invalid-time'})]),
      page([summary('251',{confirmed_start_at:'2032-02-10T02:45:00'})]),
      page([summary('251',{store_id:B})]),
      page([summary('251',{appointment_status:'awaiting_customer',active_proposal:null})]),
      page([summary('18446744073709551616')]),
      page([summary('251'),summary('251')]),
      page([],{}),page([],'x'.repeat(2049)),{next_cursor:null,items:null},
    ]
    for(const data of bad){
      f.own.set(A,data);await f.tap(CHECK);f.awaiting();f.noAck()
      assert.match(f.say(),/暂时无法核对本店预约/);assert.equal(f.button('2032-02-10 10:45 · 待门店确认'),undefined)
      assert.equal(f.writes.length,1);assert.equal(f.button('更多预约'),undefined)
    }
    f.own.set(A,page([summary('251')]));await f.tap(CHECK);f.awaiting();f.noAck()
    assert.doesNotMatch(f.say(),/暂时无法核对本店预约/)
    assert.ok(f.button('2032-02-10 10:45 · 待门店确认'))
    f.reply(ok(summary('252'),201));f.details.set(A+':252',row('252'));await f.tap(RETRY)
    assert.deepEqual(f.writes[0],f.writes[1]);assert.deepEqual(f.reads.at(-1),[A,'252',null])
  })
  await group('36 invalid next page keeps last good rows and opaque cursor until a user retries',async f=>{
    const cursor='page/token+2=value'
    f.own.set(A,page([summary('253')],cursor));await f.tap('查看本店预约')
    f.own.set(A,page([summary('254',{requested_start_at:'2032-02-12T02:45:00Z'})],cursor));await f.tap('更多预约')
    assert.ok(f.button('2032-02-10 10:45 · 待门店确认'));assert.ok(f.button('更多预约'))
    assert.equal(f.button('2032-02-12 10:45 · 待门店确认'),undefined);assert.match(f.say(),/暂时无法核对本店预约/)
    f.own.set(A,page([summary('253')]));await f.tap('更多预约')
    assert.ok(f.button('更多预约'));assert.match(f.say(),/暂时无法核对本店预约/)
    f.own.set(A,page([summary('254',{requested_start_at:'2032-02-12T02:45:00Z'})]));await f.tap('更多预约')
    assert.ok(f.button('2032-02-10 10:45 · 待门店确认'));assert.ok(f.button('2032-02-12 10:45 · 待门店确认'))
    assert.equal(f.button('更多预约'),undefined);assert.doesNotMatch(f.say(),/暂时无法核对本店预约/)
    assert.deepEqual(f.reads,[[A,null,null],[A,null,cursor],[A,null,cursor],[A,null,cursor]])
    assert.equal(f.writes.length,0);f.noAck()
  })
  await group('37 a manually reopened appointment stays selected after acceptance even when local reference storage fails',async f=>{
    const a={...row('255'),appointment_status:'awaiting_customer',appointment_version:'2',active_proposal:proposal}
    f.details.set(A+':255',a);f.own.set(A,page([summary('255')]))
    await f.tap('查看本店预约');await f.tap('2032-02-10 10:45 · 待门店确认')
    await f.tap('接受新时间')
    assert.deepEqual(f.decisions,[{store:A,id:'255',proposalId:'94',body:{appointment_version:'2',decision:'accept'}}])
    assert.deepEqual(f.reads.slice(-2),[[A,'255',null],[A,null,null]])
    assert.equal(f.button('接受新时间'),undefined)
    assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'254'})
    assert.equal(f.writes.length,0)
  },{stored:{store:A,id:'254'},details:[[A+':254',row('254')]],failReceiptStorage:true,
     onDecision(attempt,details){const updated={...row(attempt.id,A,starts,'confirmed'),appointment_version:'3'}
       details.set(A+':255',updated);return updated}})
  await group('38 a late proposal success does not refresh or clear the next open detail',async f=>{
    const gate=deferred(),send=global.uni.request
    global.uni.request=async req=>{
      const result=await send(req)
      if(req.url.endsWith('/decide'))await gate.wait
      return result
    }
    f.details.set(A+':256',{...row('256'),appointment_status:'awaiting_customer',appointment_version:'2',active_proposal:proposal})
    f.details.set(A+':257',row('257',A,'2032-02-12T02:45:00Z'))
    f.own.set(A,page([summary('256'),summary('257',{requested_start_at:'2032-02-12T02:45:00Z'})]))
    await f.tap('查看本店预约');await f.tap('2032-02-10 10:45 · 待门店确认')
    const old=f.press('接受新时间');await tick()
    await f.tap('2032-02-12 10:45 · 待门店确认')
    const afterSelect=f.reads.length
    gate.release();await old;await tick()
    assert.equal(f.decisions.length,1)
    assert.deepEqual(f.reads.slice(afterSelect).filter(([,id])=>id),[])
    assert.match(f.detailLabel(),/期望到店时间\s*2032-02-12 10:45/)
    assert.equal(f.writes.length,0)
  },{onDecision(attempt,details){const updated={...row(attempt.id,A,starts,'confirmed'),appointment_version:'3'}
       details.set(A+':256',updated);return updated}})
  await group('39 a delayed cancel confirmation never applies to a different appointment',async f=>{
    const modal=deferred()
    global.uni.showModal=()=>modal.wait
    f.details.set(A+':258',row('258'))
    f.details.set(A+':259',row('259',A,'2032-02-12T02:45:00Z'))
    f.own.set(A,page([summary('258'),summary('259',{requested_start_at:'2032-02-12T02:45:00Z'})]))
    await f.tap('预约');await f.tap('我的预约');await f.tap('查看本店预约');await f.tap('2032-02-10 10:45 · 待门店确认')
    await f.tap('取消预约');assert.deepEqual(f.requests.filter(([verb])=>verb==='POST'),[])
    const old=f.press('确认取消');await tick()
    await f.tap('2032-02-12 10:45 · 待门店确认')
    modal.release({confirm:true});await old;await tick()
    assert.deepEqual(f.requests.filter(([verb])=>verb==='POST'),[])
    assert.match(f.detailLabel(),/期望到店时间\s*2032-02-12 10:45/)
  })
  assert.equal(checks,39)
  console.log('APP-02 Vue recovery: 39/39 deterministic groups, mocked uni only; no backend or concurrency/failure reproduction')
}
main().catch(e=>{console.error(e);process.exitCode=1})
