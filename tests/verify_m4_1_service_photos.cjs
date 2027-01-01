'use strict'
// Executes the real customer home + photo component through Vue. Transport and all frames are synthetic.
// No live service, file paths, credentials, or WeChat host are required.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {createHash}=require('node:crypto'),{PNG}=require('pngjs')
const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild'),Vue=require('vue')
const root=path.resolve(__dirname,'..'),dir=path.join(root,'apps/miniapp/src/pages/index')
const custom=new Set('view text button picker input textarea checkbox checkbox-group label image slider switch'.split(' '))
async function load(){
  const r=await build({stdin:{contents:"export {default as Home} from './index.vue'; export * from './service-photos'; export * from './authorized-service-photo-reader'",resolveDir:dir},bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env.VITE_NEWPET_API_BASE':'"http://127.0.0.1:9090/api/v1"'},
    plugins:[{name:'fixture',setup(b){
      b.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'events',namespace:'fixture'}))
      b.onResolve({filter:/\.vue$/},a=>['index.vue','ServicePhotos.vue'].includes(path.basename(a.path))?
        {path:path.resolve(a.resolveDir,a.path),namespace:'sfc'}:{path:'unused',namespace:'fixture'})
      b.onLoad({filter:/.*/,namespace:'fixture'},a=>({contents:a.path==='events'?
        ['Show','Load','Hide','Unload'].map(k=>'export const on'+k+'=f=>global.__photoEvents.'+k+'=f;').join(''):
        'export default {render(){return null}}'}))
      b.onLoad({filter:/.*/,namespace:'sfc'},a=>{
        const p=parse(fs.readFileSync(a.path,'utf8'),{filename:a.path,templateParseOptions:{isCustomElement:k=>custom.has(k)}});assert.deepEqual(p.errors,[])
        return {contents:compileScript(p.descriptor,{id:path.basename(a.path),inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false,isCustomElement:k=>custom.has(k)}}}).content,loader:'ts',resolveDir:path.dirname(a.path)}
      })
    }}]})
  const m=new Module(__filename,module);m.paths=Module._nodeModulePaths(root);m._compile(r.outputFiles[0].text,__filename+'.out');return m.exports
}
if(!global.document)global.document={activeElement:null}
const node=(type,text='')=>({type,text,props:{},children:[],parent:null,style:{},value:'',addEventListener(){},removeEventListener(){}})
function detach(v){if(v.parent){const a=v.parent.children;a.splice(a.indexOf(v),1);v.parent=null}}
const renderer=Vue.createRenderer({createElement:node,createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(v,t)=>v.text=t,setElementText:(v,t)=>{v.text=t;v.children=[]},
 insert:(v,p,anchor)=>{detach(v);v.parent=p;const i=anchor?p.children.indexOf(anchor):-1;p.children.splice(i<0?p.children.length:i,0,v)},remove:detach,parentNode:v=>v.parent,
 nextSibling:v=>v.parent?.children[v.parent.children.indexOf(v)+1]||null,patchProp:(v,k,_p,x)=>v.props[k]=x})
const flatten=v=>[v,...v.children.flatMap(flatten)],content=v=>[typeof v.text==='string'?v.text:'',...v.children.map(content)].join('')
// The UI may use a title + scope subtitle. Keep an exact title/accessible name;
 // never accept a substring, a generic photo action, or a label from another pet.
const named=(v,label)=>v.type==='button'&&(content(v).trim()===label||v.props['aria-label']===label||
 flatten(v).some(c=>String(c.props?.class||'').split(/\s+/).includes('fd-menu-name')&&content(c).trim()===label))
const petAncestor=v=>{for(let p=v.parent;p;p=p.parent)if(String(p.props?.class||'').split(/\s+/).includes('fd-owned-pet'))return p;return null}
const tick=async()=>{for(let i=0;i<10;i++){await Promise.resolve();await Vue.nextTick()}}
const data=(v,header={})=>({statusCode:200,data:{data:v},header}),denied=()=>({statusCode:404,data:{code:'NOT_FOUND',detail:'DO-NOT-SHOW'},header:{}})
const page=items=>({items,next_cursor:null}),stamp='2026-12-01T05:00:00Z'
const photo=(part,side,id)=>({comparison_group:part,media_stage:side,media_asset_ref:id})
const base=(id='201',pet='301',media=[])=>({service_record_id:id,order_id:'901',pet_id:pet,service_type:'wash',service_customer_status:'completed',service_result_version:'1',service_result_viewed:false,service_summary:'普通服务完成',media})
const two=[photo('coat','after','4'),photo('skin','after','2'),photo('coat','before','3'),photo('skin','before','1')]
const resultLink=(store,id)=>'</api/v1/customer/stores/'+store+'/service-records/'+id+'>; rel="related"'
let mod,groups=0,openedFrames=0,disposedFrames=0,totalCalls=0
const adapterTotals={authorizations:0,byteLeases:0,localImages:0}
// This is the full allowlist for app writes observed by the photo-page host, not
// a prefix allowlist. A store preference exists only for the exact picker event;
// a last-appointment reference must match a completed authorized original read.
function verifyPhotoStorage(saves,expectedPreferences){
  const actualPreferences=[]
  for(const {key,value,subject,authenticated,selection,confirmed} of saves){
    assert.equal(authenticated,true,'anonymous application storage write')
    if(key==='newpet:customer:last-appointment:'+subject){
      assert.ok(confirmed,'unverified appointment reference persisted')
      assert.deepEqual(value,{store:value?.store,id:'71'},'unexpected data in appointment reference')
      assert.ok(['41','42'].includes(value.store))
    }else{
      assert.equal(key,'newpet:customer:last-store:'+subject,'unexpected or cross-subject storage key')
      assert.deepEqual(selection,{subject,store:value},'no matching explicit customer store selection')
      assert.ok(['41','42'].includes(value),'store preference must be only a known public ID')
      actualPreferences.push({subject,store:value})
    }
  }
  assert.deepEqual(actualPreferences,expectedPreferences,'store preference missing, repeated or out of order')
}
async function setup({reader=true,role='customer',staffSurface=false,target=null,recent=true}={}){
  const calls=[],reads=[],frames=[],unknown=[],saves=[],keys=new Map([['newpet:customer:token','synthetic-A']])
  let user='501',token='synthetic-A',epoch=1;let initialTarget=target
  // Most photo scenarios reopen a previously chosen shop; group 18 explicitly starts without one.
  if(recent)for(const who of ['501','502'])keys.set('newpet:customer:last-store:'+who,'41')
  const expectedPreferences=[],confirmedAppointments=new Set();let selection=null,failNextCatalog=false
  const authLog=[],bytesLog=[],tmpLog=[],held=[]
  const sourcePixels=PNG.sync.write({width:1,height:1,data:Buffer.from([10,130,70,255])})
  const digest=data=>createHash('sha256').update(data).digest('hex')
  let withdraw='',hold=''
  function receipt(){keys.set('newpet:customer:last-appointment:'+user,{store:'41',id:'71'})}
  receipt()
  const shop=i=>({store_id:i,store_name:'门店'+i,store_address:'示例'}),pets=()=>['301','302'].map((id,i)=>({pet_id:id,pet_name:['甲宠','乙宠'][i],pet_type:'dog',pet_breed:null}))
  global.__photoEvents={}
  global.uni={getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),getStorageSync:k=>keys.get(k),
    setStorageSync:(key,value)=>{
      // Capture even an uncloneable value. Assertions run outside app try/catch.
      const item={key,subject:user,authenticated:keys.get('newpet:customer:token')===token,
        selection:selection&&{...selection},confirmed:confirmedAppointments.has(user+'/'+value?.store+'/'+value?.id)}
      saves.push(item);item.value=structuredClone(value);keys.set(key,value)
    },removeStorageSync:k=>keys.delete(k),pageScrollTo(){},
    request:async r=>{
      const u=new URL(r.url),p=u.pathname.replace(/^\/api\/v1/,'');assert.equal(u.origin,'http://127.0.0.1:9090');assert.equal(r.header['X-Miniapp-Client'],'customer')
      const method=r.method;calls.push([method,p]);totalCalls++
      if(p==='/auth/session')return data(method==='GET'?{platform_user_id:user,entry_mode:role,staff_context:role==='staff'?{
        staff_id:'701',store_id:'42',role_key:'store_staff',...(staffSurface?{row_version:'1',staff_display_name:'本店店员'}:{})}:null}:{})
      if(p==='/stores'){
        if(failNextCatalog){failNextCatalog=false;return {statusCode:503,data:{code:'UPSTREAM_UNAVAILABLE'},header:{}}}
        return data(page([shop('41'),shop('42')]))
      }
      if(/^\/stores\/\d+$/.test(p))return data(shop(p.split('/')[2]))
      if(p.endsWith('/business-hours'))return data({store_business_hours:[],store_temporary_closures:[]})
      if(p.endsWith('/appointment-services')||p.endsWith('/products'))return data(page([]))
      if(p==='/customer/pets')return data(page(pets()))
      if(p.endsWith('/appointments/71')){const store=p.split('/')[3]
        assert.equal(method,'GET');assert.equal(r.header.Authorization,'Bearer '+token)
        confirmedAppointments.add(user+'/'+store+'/71')
        return data({appointment_id:'71',store_id:store,appointment_type:'wash',
        appointment_status:'completed',appointment_version:'2',requested_start_at:stamp,confirmed_start_at:stamp,
        boarding_checkout_at:null,items:[{pet_id:'301',service_item_id:'17'},{pet_id:'302',service_item_id:'17'}],
        active_proposal:null,store_response_reason:null,appointment_cancel_reason:null,special_request:null},
        {Link:['201','202'].map(id=>resultLink(store,id)).join(',')})}
      // The home now discovers current services while this isolated component
      // exercise deep-links to a specific result. These three empty lists are
      // closed to the two fixture stores, currently authenticated token and GET.
      // All service/detail/media/write assertions below remain independent.
      if(/^\/customer\/stores\/(?:41|42)\/(?:orders|boardings|appointments)$/.test(p)){
        assert.equal(method,'GET');assert.equal(r.header.Authorization,'Bearer '+token);assert.equal(u.searchParams.get('limit'),'50')
        return data(page([]))
      }
      if(p.endsWith('/viewed')){assert.equal(method,'POST');assert.ok(r.header['Idempotency-Key']);assert.equal(r.header.Authorization,'Bearer '+token);return data({acknowledged:true})}
      if(/^\/customer\/stores\/\d+\/service-records\/\d+$/.test(p)){assert.equal(method,'GET');assert.equal(r.header.Authorization,'Bearer '+token)
        if(initialTarget){const d=initialTarget;initialTarget=null;return data(d.row)}
        return new Promise(resolve=>reads.push({p,resolve}))}
      unknown.push(p);throw Error('unexpected request')
    }}
  const app=renderer.createApp(mod.Home),host=node('root')
  if(reader==='adapter'){
    const source={
      async authorize(req){
        authLog.push(req)
        if(req.slot.side===withdraw||req.viewer.user!==user||req.viewer.epoch!==epoch)return null
        return {...req,purpose:'service_photo',status:'completed',serviceType:'wash',active:true,attachmentId:req.slot.asset,objectId:'obj-'+req.slot.asset,objectVersion:'v-'+req.slot.version,type:'image/png',size:sourcePixels.length,sha256:digest(sourcePixels)}
      },
      async read(photo){
        const item={photo,bytes:new Uint8Array(sourcePixels),released:0,release(){item.released++;item.bytes.fill(0)}}
        bytesLog.push(item)
        if(photo.slot.side===hold)return new Promise(resolve=>held.push(()=>resolve(item)))
        return item
      }
    }
    app.provide(mod.photoReaderKey,mod.createAuthorizedPhotoReader(source,{
      async hash(bytes){return digest(bytes)},
      async image(bytes){assert.equal(digest(bytes),digest(sourcePixels))
        const item={src:'wxfile://tmp_gallery_'+(tmpLog.length+1)+'.png',released:0,release(){item.released++}}
        tmpLog.push(item);return item
      }
    },()=>({audience:'customer',user,epoch})))
  }else if(reader)app.provide(mod.photoReaderKey,{open:slot=>{
    let resolve,reject;const result=new Promise((ok,bad)=>{resolve=ok;reject=bad})
    const item={slot,resolve,reject,cancelled:0,released:0};frames.push(item)
    return {result,cancel:()=>item.cancelled++}
  }})
  const warnings=[];app.config.warnHandler=m=>warnings.push(m);app.mount(host)
  const life=global.__photoEvents
  life.Load(target?{store_id:target.store,service_record_id:target.row.service_record_id}:{})
  await life.Show();await tick()
  const all=()=>flatten(host),find=label=>all().find(v=>named(v,label))
  function click(label){const v=find(label);assert.ok(v,'missing '+label);v.props.onClick()}
  const ok=async(i,row)=>{reads[i].resolve(data(row));await tick()}
  const frame=async(i,changes={})=>{const f=frames[i];openedFrames++;f.resolve({slot:f.slot,src:'wxfile://tmp_synthetic_'+i,release:()=>{f.released++;disposedFrames++;assert.equal(f.released,1)},...changes});await tick()}
  const img=()=>all().filter(v=>v.type==='image'),slider=()=>all().find(v=>v.type==='slider')
  return {calls,reads,frames,unknown,all,find,click,ok,frame,img,slider,text:()=>content(host),viewed:()=>calls.filter(c=>c[1].endsWith('/viewed')).length,
    bad:async i=>{reads[i].resolve(denied());await tick()},
    failNextCatalog:()=>{failNextCatalog=true},
    preferences:()=>[...keys].filter(([k])=>k.startsWith('newpet:customer:last-store:')),
    storeLabel:()=>content(all().find(v=>String(v.props?.class||'').split(/\s+/).includes('np-store-name'))).trim(),
    store:async i=>{
      const id=['41','42'][i],signedIn=keys.get('newpet:customer:token')===token
      assert.equal(selection,null)
      if(signedIn&&id){selection={subject:user,store:id};expectedPreferences.push({...selection})}
      try{await all().find(v=>v.type==='picker'&&v.props['range-key']==='store_name').props.onChange({detail:{value:i}});await tick()}
      finally{selection=null}
    },
    account:async(id,t)=>{user=id;token=t;epoch++;keys.set('newpet:customer:token',token);receipt();await life.Show();await tick()},hide:async()=>{life.Hide();await tick()},life,
    adapter:{authLog,bytesLog,tmpLog,withdraw:s=>withdraw=s,hold:s=>hold=s,held},
    close:()=>{app.unmount();if(reader==='adapter'){
      adapterTotals.authorizations+=authLog.length;adapterTotals.byteLeases+=bytesLog.length;adapterTotals.localImages+=tmpLog.length
      assert.ok(bytesLog.every(x=>x.released===1));assert.ok(tmpLog.every(x=>x.released===1))
    }assert.deepEqual(warnings,[]);assert.deepEqual(unknown,[]);verifyPhotoStorage(saves,expectedPreferences);assert.ok(!calls.some(([,p])=>/ai|grant|ads|upload|\/media\/|album/.test(p)))}
  }
}
async function group(name,work,options){const h=await setup(options);try{await work(h)}finally{h.close()}groups++;console.log('PASS '+name)}
async function compiledBindings(){
  const dist=path.join(process.env.UNI_OUTPUT_DIR||path.join(root,'apps/miniapp/dist/build/mp-weixin'),'pages/index')
  const files=ext=>fs.readFileSync(path.join(dist,'ServicePhotos.'+ext),'utf8')
  assert.equal(JSON.parse(fs.readFileSync(path.join(dist,'index.json'))).usingComponents['service-photos'],'./ServicePhotos')
  let def,cleanup,freed=0
  const source={open:slot=>({cancel(){},result:Promise.resolve({slot,src:'wxfile://tmp_compiled_'+slot.side,release:()=>freed++})})}
  const uni={...Vue,inject:()=>source,onBeforeUnmount:f=>cleanup=f,defineComponent:x=>x,_export_sfc:x=>x,
    t:x=>String(x),n:Vue.normalizeClass,s:x=>x,e:Object.assign,o:x=>x,f:(a,fn)=>a.map(fn)}
  require('node:vm').runInNewContext(files('js'),{require:n=>n.endsWith('vendor.js')?uni:mod,wx:{createComponent:c=>def=c}})
  const wxml=files('wxml')
  const use=(label)=>{const match=wxml.match(new RegExp('<button\\b[^>]*bindtap="{{(\\w+)}}"[^>]*>'+label+'</button>'));assert.ok(match,label);return match[1]}
  const slider=wxml.match(/<slider\b[^>]+>/)[0]
  const prop=name=>slider.match(new RegExp(name+'="{{(\\w+)}}"'))[1]
  const scope={store:'41',user:'501',pet:'301',service:'201',version:'1'}
  const props={row:base('201','301',two),scope,mode:'result',current:()=>true}
  const render=def.setup(props),out=()=>render(props,[]);out()[use('查看本组照片')]();await tick()
  assert.equal(out()[prop('value')],50);out()[prop('bindchanging')]({detail:{value:23}});assert.equal(out()[prop('value')],23)
  out()[prop('bindchange')]({detail:{value:67}});assert.equal(out()[prop('value')],67)
  out()[use('查看护理前')]();assert.equal(out()[prop('value')],100);out()[use('查看护理后')]();assert.equal(out()[prop('value')],0)
  out()[use('收起本组照片')]();cleanup();assert.equal(freed,2)
  console.log('PASS built mp-weixin component registration, four taps and two slider bindings (mocked host)')
}
async function run(){
  assert.equal(process.versions.node.split('.')[0],'22');mod=await load()
  await group('01 zero and two different original services from real home',async h=>{
    h.click('查看服务 1');await h.ok(0,base());assert.ok(h.text().includes('本次服务未记录照片'));assert.equal(h.frames.length,0);assert.equal(h.viewed(),1)
    h.click('查看服务 2');await h.ok(1,base('202','302',[photo('full_body','after','9')]));assert.ok(h.text().includes('乙宠 · 洗护'));assert.ok(h.text().includes('仅护理后'));assert.equal(h.viewed(),2)
  })
  await group('02 two unordered pairs, independent drag and click alternatives',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));assert.equal(h.frames.length,0);h.click('查看本组照片');await tick()
    assert.deepEqual(h.frames.map(f=>[f.slot.part,f.slot.side,f.slot.asset]),[['skin','before','1'],['skin','after','2']])
    await h.frame(1);assert.equal(h.slider(),undefined);assert.equal(h.img().length,1);await h.frame(0);assert.equal(h.img().length,2)
    const oldImageError=h.img()[0].props.onError;assert.equal(h.slider().props.value,50);h.slider().props.onChanging({detail:{value:27}});await tick();assert.equal(h.slider().props.value,27)
    h.click('毛发');await tick();assert.ok(h.frames.slice(0,2).every(f=>f.released===1));h.click('查看本组照片');await h.frame(2);await h.frame(3)
    assert.equal(h.slider().props.value,50);oldImageError();await tick();assert.equal(h.img().length,2);h.click('查看护理前');await tick();assert.equal(h.slider().props.value,100);h.click('查看护理后');await tick();assert.equal(h.slider().props.value,0)
    h.click('皮肤');await tick();h.click('查看本组照片');await h.frame(4);await h.frame(5);assert.equal(h.slider().props.value,27)
  })
  await group('03 single-side before/after never form a comparison across groups',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',[photo('ears','after','2'),photo('eyes','before','1')]))
    h.click('查看本组照片');await h.frame(0);assert.equal(h.img()[0].props['aria-label'],'护理后单图');assert.ok(!h.slider())
    h.click('眼睛');await tick();h.click('查看本组照片');await h.frame(1);assert.equal(h.img()[0].props['aria-label'],'护理前单图');assert.ok(!h.slider())
  })
  await group('04 current pet album rechecks exact parent; no viewed write or AI',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));const count=h.viewed()
    h.click('查看本次服务的宠物档案');await tick()
    const buttons=h.all().filter(v=>named(v,'本次服务照片'));assert.equal(buttons.length,1)
    const correct=petAncestor(buttons[0]);assert.ok(correct&&content(correct).includes('甲宠')&&!content(correct).includes('乙宠'),'album entry must belong to exactly the original pet profile')
    h.click('本次服务照片');await tick();assert.equal(h.reads[1].p,'/customer/stores/41/service-records/201');assert.equal(h.img().length,0)
    await h.ok(1,{...base('201','301',two),service_result_version:'2'});assert.ok(h.text().includes('不是宠物的全部历史照片'))
    h.click('查看本组照片');await tick();assert.deepEqual(h.frames.map(f=>[f.slot.store,f.slot.user,f.slot.pet,f.slot.service,f.slot.version]),[0,1].map(()=>['41','501','301','201','2']))
    await h.frame(0);await h.frame(1);h.click('收起本次服务照片');await tick();assert.ok(h.frames.every(f=>f.released===1));assert.equal(h.viewed(),count)
  })
  await group('05 pet switch, late successful bytes and late failed read isolated',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));h.click('查看本组照片');await tick();h.click('查看服务 2');await tick()
    assert.ok(h.frames.every(f=>f.cancelled===1));await h.ok(1,base('202','302',[photo('mouth','before','6')]))
    await h.frame(0);h.frames[1].reject(Error('private'));await tick();assert.equal(h.frames[0].released,1);assert.ok(!h.text().includes('private'));assert.equal(h.img().length,0)
    h.click('查看服务 1');h.click('查看服务 2');await h.ok(3,base('202','302'));await h.bad(2);assert.ok(!h.text().includes('请重试'));assert.ok(h.text().includes('乙宠 · 洗护'))
  })
  await group('06 store switch cancels, drops late service; no old photo or error',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));h.click('查看本组照片');await h.frame(1);h.click('本次服务照片');await tick()
    await h.store(1);await h.ok(1,base('201','301',two));await h.frame(0);assert.equal(h.img().length,0);assert.ok(h.frames.every(f=>f.released===1));assert.ok(!h.find('本次服务照片'));assert.equal(h.viewed(),1)
  })
  await group('07 account and same-user token rotation, hide, logout and late parent',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));h.click('查看本组照片');await h.frame(0)
    await h.account('501','synthetic-B');await h.frame(1);assert.ok(h.frames.every(f=>f.released===1));assert.equal(h.img().length,0);assert.ok(!h.find('本次服务照片'))
    h.click('查看服务 1');await h.account('502','synthetic-C');await h.ok(1,base('201','301',two));assert.ok(!h.find('本次服务照片'))
    h.click('查看服务 2');await h.hide();await h.ok(2,base('202','302',two));assert.ok(!h.find('本次服务照片'))
    await h.life.Show();await tick();h.click('查看服务 1');h.click('退出登录');await tick();await h.ok(3,base('201','301',two));assert.equal(h.viewed(),1);assert.equal(h.img().length,0)
  })
  await group('08 wrong service/pet and denied, reopened or interrupted parent fail closed',async h=>{
    h.click('查看服务 1');await h.ok(0,base('202','302',two));assert.equal(h.viewed(),0);assert.ok(!h.find('本次服务照片'))
    h.click('查看服务 1');await h.ok(1,base('201','999',two));assert.equal(h.viewed(),0)
    h.click('查看服务 1');await h.ok(2,base('201','301',two));h.click('本次服务照片');await h.ok(3,base('201','302',two));assert.ok(!h.find('查看本组照片'))
    h.click('查看服务 1');await h.ok(4,base('201','301',two));h.click('本次服务照片');await h.bad(5);assert.ok(!h.find('查看本组照片'));assert.ok(!h.text().includes('DO-NOT-SHOW'))
    h.click('查看服务 1');await h.ok(6,{...base('201','301',[]),service_customer_status:'interrupted',service_result_version:null,service_summary:null});assert.ok(!h.find('本次服务照片'))
    h.click('查看服务 1');await h.ok(7,{...base('201','301',two),service_customer_status:'interrupted'});assert.ok(!h.find('查看本组照片'))
    h.click('查看服务 1');await h.ok(8,{...base('201','301',[photo('ears','before','7')]),service_customer_status:'in_progress',service_result_version:null,service_summary:null});assert.ok(h.text().includes('洗前'));assert.ok(!h.find('查看本组照片'));assert.equal(h.frames.length,0)
    h.click('查看服务 1');await h.ok(9,{...base('201','301',[photo('skin','after','7')]),service_type:'other'});assert.ok(h.text().includes('洗后'));assert.ok(!h.find('本次服务照片'))
  })
  await group('09 invalid duplicate slot/asset rejected; seven legal groups supported',async h=>{
    const invalid=[[photo('skin','before','1'),photo('skin','before','2')],[photo('skin','before','1'),photo('skin','after','1')],[photo('not-real','before','1')],[photo('coat','x','9')]]
    for(let i=0;i<invalid.length;i++){h.click('查看服务 1');await h.ok(i,base('201','301',invalid[i]));assert.ok(h.text().includes('无法核对'));assert.ok(!h.find('查看本组照片'))}
    const all=mod.parts.flatMap(([g],i)=>[photo(g,'after','a'+i),photo(g,'before','b'+i)]);h.click('查看服务 1');await h.ok(4,base('201','301',all));for(const [,label] of mod.parts)assert.ok(h.find(label));assert.equal(h.frames.length,0)
  })
  await group('10 failed side, retry only that side, binding proof and local frame only',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));h.click('查看本组照片');await tick();await h.frame(0)
    await h.frame(1,{src:'https://example.invalid/not-rendered'});assert.ok(!h.slider());assert.equal(h.img().length,1);assert.equal(h.frames[1].released,1)
    h.click('重试不可用照片');await h.frame(2,{slot:{...h.frames[2].slot,asset:'other'}});assert.equal(h.frames[2].released,1)
    h.click('重试不可用照片');await h.frame(3);assert.ok(h.slider());assert.deepEqual(h.frames.map(f=>f.slot.side),['before','after','after','after'])
    h.img()[0].props.onError();await tick();assert.ok(h.find('重试不可用照片'));assert.equal(h.img().length,1);assert.ok(!h.slider())
  })
  await group('11 default configuration has no transport and makes no media requests',async h=>{
    h.click('查看服务 1');await h.ok(0,base('201','301',two));assert.ok(h.text().includes('暂不支持预览'));assert.ok(!h.find('查看本组照片'));assert.equal(h.img().length,0)
  },{reader:false})
  await group('12 staff-only session projection must not request private original or media',async h=>{
    h.click('查看服务 1');await tick();assert.equal(h.reads.length,0);assert.ok(!h.find('本次服务照片'));assert.equal(h.viewed(),0)
  },{role:'staff',staffSurface:true})
  await group('13 explicit deep link uses its actual catalog store, current pet and parent',async h=>{
    assert.ok(h.text().includes('乙宠 · 洗护'));assert.ok(h.calls.some(c=>c[1]==='/customer/stores/42/service-records/202'));h.click('本次服务照片');await tick();assert.equal(h.reads[0].p,'/customer/stores/42/service-records/202');await h.bad(0)
  },{target:{store:'42',row:base('202','302',two)}})
  await group('14 actual home uses isolated authorized byte adapter, with a missing side and explicit retry',async h=>{
    const {authLog,bytesLog,tmpLog,withdraw}=h.adapter
    h.click('查看服务 1');await h.ok(0,base('201','301',two));withdraw('after');h.click('查看本组照片');await tick()
    assert.ok(h.find('重试不可用照片'));assert.equal(h.img().length,1);assert.equal(h.img()[0].props['aria-label'],'护理前单图')
    assert.equal(bytesLog.length,1);assert.equal(tmpLog.length,1);assert.equal(authLog.length,4)
    withdraw('');h.click('重试不可用照片');await tick();assert.equal(h.img().length,2);assert.ok(h.slider())
    assert.deepEqual(bytesLog.map(x=>[x.photo.slot.part,x.photo.slot.side,x.photo.objectVersion]),[['skin','before','v-1'],['skin','after','v-1']])
    assert.equal(authLog.length,7);assert.ok(bytesLog.every(x=>x.released===1));h.click('收起本组照片');await tick();assert.ok(tmpLog.every(x=>x.released===1))
  },{reader:'adapter'})
  await group('15 actual home switches account with one materialized side and delayed old byte lease',async h=>{
    const {authLog,bytesLog,tmpLog,hold,held}=h.adapter
    h.click('查看服务 1');await h.ok(0,base('201','301',two));hold('after');h.click('查看本组照片');await tick()
    assert.equal(h.img().length,1);assert.equal(tmpLog.length,1);assert.equal(held.length,1)
    await h.account('502','synthetic-B');held[0]();await tick()
    assert.equal(h.img().length,0);assert.equal(tmpLog.length,1);assert.ok(bytesLog.every(x=>x.released===1));assert.ok(tmpLog.every(x=>x.released===1))
    hold('');h.click('查看服务 1');await h.ok(1,{...base('201','301',two),service_result_version:'2'});h.click('查看本组照片');await tick()
    assert.equal(h.img().length,2);assert.deepEqual(authLog.slice(-6).map(r=>[r.viewer.user,r.viewer.epoch,r.slot.version]),Array(6).fill(['502',2,'2']))
    assert.deepEqual(bytesLog.slice(-2).map(x=>x.photo.objectVersion),['v-2','v-2']);h.click('收起本组照片');await tick();assert.ok(tmpLog.every(x=>x.released===1))
  },{reader:'adapter'})
  await group('16 customer with staff membership in another store can view only her own result',async h=>{
    h.click('查看服务 1');await tick()
    assert.equal(h.reads[0]?.p,'/customer/stores/41/service-records/201','a membership hint does not change the customer audience')
    await h.ok(0,base('201','301',two));assert.equal(h.viewed(),1)
    h.click('本次服务照片');await tick();assert.equal(h.reads[1].p,h.reads[0].p)
    await h.ok(1,base('201','301',two));h.click('查看本组照片');await tick()
    assert.equal(h.viewed(),1);assert.equal(h.img().length,2)
    assert.ok(h.adapter.authLog.length>0)
    assert.ok(h.adapter.authLog.every(r=>r.viewer.audience==='customer'&&r.viewer.user==='501'&&r.slot.store==='41'&&r.slot.pet==='301'))
    h.click('查看服务 2');await h.ok(2,base('202','999',two))
    assert.equal(h.viewed(),1);assert.equal(h.img().length,0);assert.ok(!h.find('本次服务照片'))
    assert.equal(h.calls.filter(([,p])=>p.startsWith('/staff/')).length,0)
  },{role:'staff',reader:'adapter'})
  await group('17 actual audience rejection clears customer credential before a photo can open',async h=>{
    h.click('查看服务 1');await tick()
    h.reads[0].resolve({statusCode:403,data:{code:'APP_AUDIENCE_MISMATCH'},header:{}});await tick()
    assert.ok(!h.find('查看服务 1'));assert.ok(!h.find('本次服务照片'));assert.equal(h.viewed(),0);assert.equal(h.frames.length,0)
  },{role:'staff'})
  await group('18 authenticated store preference is just the chosen public ID, never copied to another viewer or written for guests',async h=>{
    assert.deepEqual(h.preferences(),[]);await h.store(1)
    assert.deepEqual(h.preferences(),[['newpet:customer:last-store:501','42']])
    await h.account('502','synthetic-C');assert.equal(h.storeLabel(),'选择门店')
    await h.store(0);const pair=[['newpet:customer:last-store:501','42'],['newpet:customer:last-store:502','41']]
    assert.deepEqual(h.preferences(),pair)
    await h.account('501','synthetic-D');assert.equal(h.storeLabel(),'门店42')
    await h.account('502','synthetic-E');assert.equal(h.storeLabel(),'门店41')
    h.click('退出登录');await tick();await h.store(1)
    assert.deepEqual(h.preferences(),pair);assert.equal(h.img().length,0)
    h.failNextCatalog();await h.account('502','synthetic-F')
    assert.equal(h.storeLabel(),'选择门店','a failed handoff must not display another context')
    await h.life.Show();await tick();assert.equal(h.storeLabel(),'门店42','the explicit guest target survives a failed lookup and belongs only to this login')
    assert.deepEqual(h.preferences(),pair)
    h.click('退出登录');await tick();await h.store(0)
    h.failNextCatalog();await h.account('502','synthetic-G')
    await h.account('501','synthetic-H');assert.equal(h.storeLabel(),'门店42','a pending guest target for 502 must not carry into 501')
    assert.deepEqual(h.preferences(),pair)
  },{recent:false})
  // Prove this guard still rejects secret payloads, wrong owners and store
  // writes on passive paths, not just a renamed set of allowed prefixes.
  const subject='501',selection={subject,store:'42'},pref={key:'newpet:customer:last-store:501',value:'42',subject,authenticated:true,selection}
  const receipt={key:'newpet:customer:last-appointment:501',value:{store:'41',id:'71'},subject,authenticated:true,confirmed:true}
  verifyPhotoStorage([receipt,pref],[selection])
  for(const [writes,expected] of [
    [[{...pref,authenticated:false}],[selection]],[[{...pref,key:'newpet:customer:last-store:502'}],[selection]],
    [[{...pref,selection:null}],[selection]],[[{...pref,value:{store:'42',image:'synthetic-photo'}}],[selection]],
    [[{...pref,value:'41'}],[selection]],[[pref,pref],[selection]],[[],[selection]],
    [[{...receipt,value:{store:'41',id:'71',photo:'synthetic-photo'}}],[]],
    [[{...receipt,confirmed:false}],[]],[[{...receipt,key:'newpet:customer:last-appointment:502'}],[]],
    [[{...pref,key:'newpet:customer:photo'}],[]]
  ])assert.throws(()=>verifyPhotoStorage(writes,expected),{name:'AssertionError'})
  await compiledBindings();assert.equal(disposedFrames,openedFrames)
  console.log(JSON.stringify({vueHomeGroups:groups,syntheticUniCalls:totalCalls,syntheticFramesReturned:openedFrames,framesReleasedExactlyOnce:disposedFrames,unexpectedOrAiOrGrantCalls:0,defaultPrivateTransport:false,adapterFixture:adapterTotals}))
}
run().catch(e=>{console.error(e);process.exitCode=1})
