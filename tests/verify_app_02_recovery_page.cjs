'use strict'
// Compile and mount the actual customer home; only the native uni transport is replaced.
// All responses are local objects. There is no MySQL, live server, WeChat or network.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild'),Vue=require('vue')
const root=path.resolve(__dirname,'..'),home=path.join(root,'apps/customer-miniapp/src/pages/index/index.vue')
const tags=new Set(['view','text','button','picker','input','textarea','checkbox','checkbox-group','label'])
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
          templateOptions:{compilerOptions:{isCustomElement:k=>tags.has(k)}}}).content,resolveDir:path.dirname(a.path),loader:'ts'}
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
const date='2032-02-10',time='10:45',starts=date+'T02:45:00Z'
const note='仅供合成测试的预约备注'
const stores=[{store_id:A,store_name:'甲店',store_address:'甲'},{store_id:B,store_name:'乙店',store_address:'乙'}]
const svc={service_item_id:'17',service_item_name:'测试洗护',service_category:'wash',reference_price:'20.00'}
const page=(items,next_cursor=null)=>({items,next_cursor})
const row=(id,store=A,when=starts,status='pending')=>({appointment_id:id,store_id:store,appointment_type:'wash',
  appointment_status:status,appointment_version:status==='pending'?'1':'2',requested_start_at:when,
  confirmed_start_at:status==='pending'?null:when,boarding_checkout_at:null,items:[{pet_id:pet,service_item_id:'17'}],
  active_proposal:null,store_response_reason:null,appointment_cancel_reason:null,special_request:null})
const requestId='11111111-1111-4111-8111-111111111111'
const ok=(data,statusCode=200)=>({statusCode,data:{data,request_id:requestId},header:{'Content-Type':'application/json','X-Request-ID':requestId}})
const problem=(statusCode,code,verified=true)=>({statusCode,data:verified?
  {type:'about:blank',title:'Known test Problem',status:statusCode,code,request_id:requestId}:
  {code,detail:'untrusted mock detail'},header:verified?{'Content-Type':'application/problem+json','X-Request-ID':requestId}:{}})
const deferred=()=>{let release,fail;const wait=new Promise((r,j)=>{release=r;fail=j});return {wait,release,fail}}
let component
async function fixture(options={}){
  let user=firstUser,token='fixture-a',sessionOutage=false,closed=false
  const storage=new Map([[TOKEN,token]]),writes=[],reads=[],requests=[],toasts=[],storageWrites=[],unexpected=[],replies=[]
  const own=new Map([[A,page([])],[B,page([])]]),details=new Map(),rootNode=n('root')
  global.uni={
    getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),getStorageSync:k=>storage.get(k),
    setStorageSync:(k,v)=>{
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
      if(/^\/stores\/(41|42)\/appointment-services$/.test(route))return ok(page([svc]))
      if(/^\/stores\/(41|42)\/products$/.test(route))return ok(page([]))
      if(route==='/auth/session' && request.method==='GET'){
        if(sessionOutage)throw Error('synthetic session check timeout')
        assert.equal(request.header.Authorization,'Bearer '+token);return ok({entry_mode:'customer',platform_user_id:user})
      }
      if(route==='/auth/session' && request.method==='DELETE')return ok(undefined,204)
      if(route==='/customer/pets')return ok(page([{pet_id:pet,pet_name:'测试宠物',pet_type:'cat'}]))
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
        return ok(details.get(store+':'+id))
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
  const button=label=>all().find(v=>v.type==='button' && content(v).trim()===label)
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
  async function fill({when=date,remark=note}={}){
    change(all().find(v=>v.type==='checkbox-group'),[pet]);await tick()
    change(all().find(v=>v.type==='picker' && v.props['range-key']==='service_item_name'),0)
    change(all().find(v=>v.type==='picker' && v.props.mode==='date'),when)
    change(all().find(v=>v.type==='picker' && v.props.mode==='time'),time)
    noteField(remark);await tick()
  }
  async function choose(store){
    await change(all().find(v=>v.type==='picker' && v.props['range-key']==='store_name'),store===A?0:1);await tick()
  }
  const awaiting=()=>{assert.ok(button(CHECK));assert.ok(button(RETRY));assert.equal(button(NORMAL),undefined)
    assert.match(say(),/提交结果待核对/)}
  const noAck=()=>{assert.deepEqual(toasts,[]);assert.deepEqual(storageWrites,[])}
  return {storage,writes,reads,requests,toasts,storageWrites,button,fill,tap,press,noteField,choose,awaiting,noAck,say,own,details,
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
    assert.deepEqual(f.storage.get(RECEIPT+firstUser),{store:A,id:'71'})
    assert.ok(f.button(NORMAL));assert.equal(f.button(CHECK),undefined)
  })
  await group('02 timeout, edited form, empty/fuzzy list and manually selected history are never proof',async f=>{
    await f.fill();const stall=deferred();f.reply(()=>stall.wait)
    const initial=f.press(NORMAL);await tick();f.noteField('修改中，不是原申请内容');await tick()
    stall.fail(Error('simulated client-side timeout only'))
    await initial;await tick();f.awaiting();f.noAck();assert.equal(f.writes.length,1)
    assert.equal(f.writes[0].body.special_request,note);assert.deepEqual(f.reads,[])
    await f.tap(CHECK);f.awaiting();assert.deepEqual(f.reads,[[A,null,null]]);f.noAck()
    f.own.set(A,page([row('89')],'fixture/page+2'));await f.tap(CHECK)
    f.awaiting();assert.deepEqual(f.reads,[[A,null,null],[A,null,null]])
    assert.equal(f.writes.length,1);f.noAck()
    f.own.set(A,page([]));await f.tap('更多预约')
    assert.deepEqual(f.reads.at(-1),[A,null,'fixture/page+2'])
    assert.equal(f.writes.length,1);f.noAck()
    f.details.set(A+':89',row('89'));await f.tap('2032-02-10 10:45 · 待门店确认')
    f.awaiting();assert.deepEqual(f.toasts,[]);assert.equal(f.reads.at(-1)[1],'89')
    f.details.set(A+':72',row('72',A,starts,'confirmed'));f.reply(ok(row('72'),201));await f.tap(RETRY)
    assert.deepEqual(f.writes[0],f.writes[1]);assert.equal(f.reads.at(-1)[1],'72')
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
    await f.fill();f.reply(problem(503,'DEPENDENCY_UNAVAILABLE'));await f.tap(NORMAL);f.own.set(A,page([row('77')]))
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
  assert.equal(checks,17)
  console.log('APP-02 Vue recovery: 17/17 deterministic groups, mocked uni only; no backend or concurrency/failure reproduction')
}
main().catch(e=>{console.error(e);process.exitCode=1})
