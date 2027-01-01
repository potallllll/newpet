'use strict'
// Existing serviceWork entry points and miniapp transport; all native calls are in-memory fixtures.
// No network, real files, object storage, developer accounts, or live permission changes.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {build}=require('esbuild'),{effectScope}=require('vue'),{parse,compileScript}=require('@vue/compiler-sfc')
const root=path.resolve(__dirname,'..'),apiBase='https://api.fixture.invalid/api/v1'
const TOKEN='newpet:staff:token',photoBytes=Uint8Array.of(0xff,0xd8,0xff,0x01).buffer
const A='71',B='72',T='test-staff-a'
const scopeUser={platform_user_id:'51',entry_mode:'staff',staff_context:{store_id:'41',staff_id:'61',role_key:'store_staff'}}
const view=(id,status='in_progress')=>({service_record_id:id,order_id:'81',order_item_id:'91',pet_id:'101',
  service_type:'wash',service_internal_status:status,service_record_version:'2',service_started_at:'2032-02-10T02:45:00Z',
  service_completed_at:null,service_summary:null,media:[],order_amount_version:'1'})
const idFor=n=>String(901+n)
const resource=(id)=>'/staff/service-records/'+id
const intentRoute='/media/upload-intents', confirmRoute=id=>'/media/'+id+'/complete'
const syntheticURL=id=>'https://objects.fixture.invalid/fixture-'+id+'?synthetic=1'
const ack={acknowledged:true}
const deferred=()=>{let release;const wait=new Promise(r=>{release=r});return {wait,release}}
const tick=async()=>{for(let i=0;i<12;i++)await Promise.resolve()}
const payload=(kind,side,id)=>({comparison_group:kind,media_stage:side,media_asset_ref:id})
const networkSentinel=async()=>assert.fail('no underlying network expected')

async function compile(){
  // Lift the actual button callback from the parsed SFC; only its checkout collaborator is a spy.
  const home=path.join(root,'apps/miniapp/src/workbench/pages/index/index.vue')
  const parsed=parse(fs.readFileSync(home,'utf8'),{filename:home})
  assert.deepEqual(parsed.errors,[])
  assert.match(parsed.descriptor.template.content,/@click="completeSelected"/)
  const component=compileScript(parsed.descriptor,{id:'staff-recovery-callback'})
  assert.match(parsed.descriptor.template.content,/@click="serviceEdit\('result'\)"/)
  const source=['completeSelected','serviceEdit','clearPrivate','refresh'].map(name=>{
    const callback=component.scriptSetupAst.find(n=>n.type==='FunctionDeclaration'&&n.id.name===name)
    assert.ok(callback,'the actual page handler must exist: '+name)
    return parsed.descriptor.scriptSetup.content.slice(callback.start,callback.end)
  }).join('\n')
  const phaseWatch=component.scriptSetupAst.find(node=>node.type==='ExpressionStatement'
    &&node.expression.callee?.name==='watch'&&node.expression.arguments?.[0]?.name==='phase')
  assert.ok(phaseWatch,'the actual page auth observer must exist')
  const observer=parsed.descriptor.scriptSetup.content.slice(phaseWatch.start,phaseWatch.end)
  // clearPrivate() clears the personal-report return target. Lift the actual
  // initializer, not a stand-in that silently keeps or ignores private context.
  const origin=component.scriptSetupAst.find(n=>n.type==='VariableDeclaration'&&n.declarations.length===1&&n.declarations[0].id.name==='storeListOrigin')
  assert.ok(origin,'actual per-employee report return target must exist')
  const originSource=parsed.descriptor.scriptSetup.content.slice(origin.start,origin.end)
  const out=await build({stdin:{contents:
    "import {ref,watch} from 'vue';export {serviceWork} from './apps/miniapp/src/workbench/pages/index/service';export {miniapp} from './apps/shared/k2';"+
    "export function callbacks(service,work,cashier,api){const serviceReason=ref(''),settlement=ref(null),serviceError=work.error;"+
    "const {context,phase}=api,noop=()=>{},resettable={reset:noop};const load=noop,closeStock=noop,closeProductOrders=noop,closeQuick=noop;"+
    "const businessLoaded=ref(false),business={reset:noop,load(){throw Error('fixture must not request unrelated history')}};"+
    "const couponCustomerId=ref(''),walletReceipts=ref({}),walletOpen=ref(false),walletCustomer=ref(null),boardPanel=ref(false),"+
    "panel=ref(''),staffTab=ref('workbench'),appointments=ref([]),detail=ref(null),proposalPetNames=ref({}),serviceNames=ref({}),"+
    "stockPanel=ref(false),productOrderPanel=ref(false),error=ref(''),inviteToken=ref('');"+
    "const servicePane=ref('detail'),quickMemberTarget=ref(''),directoryFace=ref('list'),directoryPetId=ref(''),directoryContact=ref(false),directoryWallet=ref(null),addingPet=ref(false),addingCustomer=ref(false),reportOrigin=ref(null),cashAttributionOpen=ref(false),cashActive=ref(false),priceReviewed=ref(null),cashPane=ref('detail'),careDisplayOwner=ref(null),serviceSurface=ref(false),lookupMode=ref('customer'),admissionLookup=ref(false),businessPane=ref('overview'),businessTitle=ref(''),staffPane=ref('overview'),deskStore=ref(''),deskAddress=ref('');"+
    "let serviceCashReturn=null,cashOriginService=null,deskTitleRevision=0;const refreshDesk=()=>Promise.resolve();"+
    "const boarding=resettable,inbox=resettable,manage=resettable;let revision=0,detailRequest=0,inviteRoute='';"+
    originSource+';\n'+source+'\n'+observer+";\nreturn {storeListOrigin,completeSelected,saveResult:()=>serviceEdit('result'),pageRefresh:refresh}}",
    resolveDir:root,loader:'ts'},bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(apiBase)}})
  const file=path.join(root,'tests','staff-photo-recovery-virtual.cjs'),mod=new Module(file,module)
  mod.paths=Module._nodeModulePaths(root);mod._compile(out.outputFiles[0].text,file);return mod.exports
}

let compiled
async function setup({status='in_progress'}={}){
  const calls=[],writes=[],assetCommits=[],storageReads=[],fileReads=[],chosen=[],unexpected=[]
  const queues={offer:[],put:[],verify:[],attach:[],image:[],read:[],choose:[]}
  let credential=T,appId='stub-staff-app',identity=structuredClone(scopeUser)
  const entries=new Map(),found=new Map(),actions=new Map(),mediaOwner=new Map()
  const records=new Map([[A,view(A,status)],[B,view(B)]])
  const sessionScope=()=>JSON.stringify([identity.platform_user_id,identity.staff_context.store_id,
    identity.staff_context.staff_id,identity.staff_context.role_key,appId,credential])
  const packed=(data,statusCode=200)=>({statusCode,data:{data}})
  const conflict=()=>({statusCode:409,data:{code:'STATE_CONFLICT'}})
  function inject(step,normal,info){
    const hook=queues[step].shift()
    return hook?hook(normal,info):normal()
  }
  global.fetch=networkSentinel
  global.uni={
    getAccountInfoSync:()=>({miniProgram:{appId,envVersion:'develop'}}),
    getStorageSync(key){assert.equal(key,TOKEN);storageReads.push(key);return credential},
    setStorageSync(){assert.fail('photo state must never be persisted')},
    removeStorageSync(key){assert.equal(key,TOKEN);credential=''},
    getFileSystemManager:()=>({readFile({filePath,success,fail}){
      assert.ok(chosen.includes(filePath));fileReads.push(filePath)
      inject('image',()=>success({data:photoBytes.slice(0)}),{success,fail})
    }}),
    async chooseImage(args){
      assert.deepEqual(args,{count:1,sourceType:['album','camera'],sizeType:['compressed']})
      const f='fixture-image-'+(chosen.length+1);chosen.push(f);return inject('choose',()=>({tempFilePaths:[f]}),{path:f})
    },
    async request(req){
      const url=new URL(req.url)
      if(url.origin==='https://objects.fixture.invalid'){
        assert.equal(req.method,'PUT')
        const mediaId=url.pathname.slice('/fixture-'.length),file=found.get(mediaId)
        assert.ok(file,'unknown synthetic object')
        assert.equal(req.url,syntheticURL(mediaId));assert.deepEqual(req.header,{'Content-Type':'image/jpeg'})
        assert.deepEqual(new Uint8Array(req.data),new Uint8Array(photoBytes))
        assert.equal(file.owner,sessionScope());assert.equal(file.verifiedKey,undefined,'no PUT after confirmation')
        calls.push({type:'put',id:mediaId})
        return inject('put',()=>{file.staged=true;return {statusCode:204}},{id:mediaId,file})
      }
      assert.equal(url.origin,'https://api.fixture.invalid')
      const route=url.pathname.slice('/api/v1'.length),k=req.header['Idempotency-Key']
      assert.equal(req.header.Authorization,'Bearer '+credential);assert.equal(req.header['X-Miniapp-Client'],'staff')
      if(route==='/auth/session' && req.method==='GET')return packed(structuredClone(identity))
      if(route===intentRoute){
        assert.equal(req.method,'POST');assert.ok(k)
        assert.deepEqual(req.data,{media_purpose:'service_photo',mime_type:'image/jpeg',size_bytes:photoBytes.byteLength})
        calls.push({type:'offer',key:k})
        return inject('offer',()=>{
          let f=entries.get(k)
          if(!f){const id=idFor(found.size);f={id,owner:sessionScope()};entries.set(k,f);found.set(id,f)}
          if(f.verifiedKey)return conflict()
          assert.equal(f.owner,sessionScope())
          return packed({media_id:f.id,upload_url:syntheticURL(f.id),expires_at:'2032-02-10T02:55:00Z'},201)
        },{key:k})
      }
      if(/^\/media\/\d+\/complete$/.test(route)){
        const mediaId=route.split('/')[2],file=found.get(mediaId)
        assert.equal(req.method,'POST');assert.equal(req.data,undefined);assert.ok(k)
        assert.ok(file,'original media must be known');assert.equal(file.owner,sessionScope())
        calls.push({type:'verify',id:mediaId,key:k})
        return inject('verify',()=>{
          if(!file.staged || (file.verifiedKey && file.verifiedKey!==k))return conflict()
          if(!file.verifiedKey){file.verifiedKey=k;assetCommits.push(mediaId)}
          return packed(ack)
        },{id:mediaId,file,key:k})
      }
      const routeService=route.match(/^\/staff\/service-records\/(\d+)(?:\/(complete|result))?$/)
      if(routeService){
        const [,id,action]=routeService
        assert.ok(records.has(id),'service not recognized')
        if(!action){
          assert.equal(req.method,'GET');calls.push({type:'read',id});return inject('read',()=>packed(structuredClone(records.get(id))),{id})
        }
        assert.equal(req.method,'POST');assert.ok(k)
        assert.equal(req.header['X-HTTP-Method-Override'],action==='result'?'PATCH':undefined)
        const post={type:'attach',id,action,key:k,body:structuredClone(req.data)}
        calls.push(post)
        return inject('attach',()=>{
          if(actions.has(k)){
            const replay=actions.get(k);assert.deepEqual(post,replay.post)
            return packed(structuredClone(replay.row))
          }
          const row=records.get(id)
          assert.equal(req.data.service_record_version,row.service_record_version)
          const media=req.data.media||[]
          const sameSlots=new Set()
          for(const p of media){
            const slot=p.comparison_group+':'+p.media_stage
            assert.ok(!sameSlots.has(slot));sameSlots.add(slot)
            assert.ok(found.get(p.media_asset_ref)?.verifiedKey,'unverified image must not enter service body')
            assert.equal(found.get(p.media_asset_ref).owner,sessionScope(),'no cross-scope asset')
            assert.ok(!mediaOwner.has(p.media_asset_ref) || mediaOwner.get(p.media_asset_ref)===id)
            mediaOwner.set(p.media_asset_ref,id)
          }
          const updated={...row,service_internal_status:'completed',service_record_version:'3',media}
          writes.push(post);actions.set(k,{post,row:updated})
          records.set(id,updated)
          return packed(structuredClone(updated))
        },post)
      }
      unexpected.push({method:req.method,route})
      throw Error('unexpected fixture route')
    }
  }
  const scope=effectScope()
  const {api,work}=scope.run(()=>{const api=compiled.miniapp('staff');return {api,work:compiled.serviceWork(api)}})
  await api.boot();await work.openService(A);work.abnormal.value=false
  const cashierReads=[]
  const handlers=scope.run(()=>compiled.callbacks(work.record,work,{reset(){},async open(id){cashierReads.push(id)}},api))
  return {
    work,api,calls,writes,assetCommits,fileReads,queues,records,found,chosen,...handlers,cashierReads,
    stages:()=>calls.filter(c=>c.type!=='read').map(c=>c.type),
    steps:type=>calls.filter(c=>c.type===type),
    draft:(id=A,kind='skin',side='before')=>work.photoDrafts.value[id]?.[kind+':'+side]?.attempt,
    scopedRefresh:()=>api.boot(),
    async select(id=A){await work.openService(id);work.abnormal.value=false},
    async scopeChange({token=credential,app=appId,user=identity.platform_user_id,role=identity.staff_context.role_key,
        store=identity.staff_context.store_id,staff=identity.staff_context.staff_id}={}){
      credential=token;appId=app;identity={platform_user_id:user,entry_mode:'staff',staff_context:{store_id:store,staff_id:staff,role_key:role}}
      await api.boot();await tick()
    },
    dispose:()=>scope.stop(),
    close(){scope.stop();assert.deepEqual(unexpected,[]);assert.ok(storageReads.every(k=>k===TOKEN))
      for(const q of Object.values(queues))assert.deepEqual(q,[])}
  }
}
function verifyOnly(f,id=idFor(0)){
  const draft=f.draft()
  assert.deepEqual(draft,{phase:'confirm',mediaId:id,confirmKey:f.steps('offer')[0].key+'-verify'})
  assert.doesNotMatch(JSON.stringify(f.work.photoDrafts.value),/fixture-image|fixture\.invalid|test-staff/)
}
function sameConfirmation(f){
  const [first,second]=f.steps('verify')
  assert.deepEqual(first,second);assert.equal(first.id,idFor(0));assert.equal(first.key,f.steps('offer')[0].key+'-verify')
}
let checks=0
async function group(name,run,opts){
  const f=await setup(opts)
  try{await run(f)}catch(e){try{f.dispose()}catch{}throw e}
  f.close();checks++;console.log('PASS '+name)
}
async function main(){
  assert.equal(process.versions.node.split('.')[0],'22')
  compiled=await compile()
  await group('01 old confirmation posted then response lost: explicit click rechecks original verification only',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.verify.push(normal=>{normal();throw Error('synthetic confirmation response lost after recorded')})
    await f.work.change(false)
    assert.deepEqual(f.stages(),['offer','put','verify']);assert.deepEqual(f.assetCommits,[idFor(0)]);verifyOnly(f)
    assert.equal(f.writes.length,0);assert.match(f.work.error.value,/已保留所选照片/)
    await f.scopedRefresh()
    await tick();assert.deepEqual(f.stages(),['offer','put','verify'])
    await f.work.change(false)
    assert.deepEqual(f.stages(),['offer','put','verify','verify','attach']);sameConfirmation(f)
    assert.deepEqual(f.writes[0].body.media,[payload('skin','before',idFor(0))])
    assert.equal(f.assetCommits.length,1);assert.equal(f.fileReads.length,1)
    assert.deepEqual(f.work.photoDrafts.value,{});assert.equal(f.work.record.value.service_internal_status,'completed')
  })
  await group('02 ambiguous PUT with no object cannot become a confirmed photo; optional no-photo flow stays usable',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.put.push(()=>{throw Error('synthetic timeout before any object is staged')})
    await f.work.change(false);assert.deepEqual(f.stages(),['offer','put']);verifyOnly(f)
    await f.work.change(false);assert.deepEqual(f.stages(),['offer','put','verify']);assert.deepEqual(f.assetCommits,[])
    assert.deepEqual(f.writes,[]);verifyOnly(f)
    f.work.removePhoto('skin','before');await f.work.change(false)
    assert.deepEqual(f.stages(),['offer','put','verify','attach']);assert.deepEqual(f.writes[0].body.media,[])
  })
  await group('03 unconfirmed bytes after a failed PUT receipt use only the same original confirmation',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.put.push(normal=>{normal();return {statusCode:503}})
    await f.work.change(false);assert.deepEqual(f.stages(),['offer','put']);verifyOnly(f)
    await f.work.change(false);assert.deepEqual(f.stages(),['offer','put','verify','attach'])
    assert.equal(f.steps('verify')[0].key,f.steps('offer')[0].key+'-verify')
    assert.equal(f.assetCommits.length,1);assert.equal(f.fileReads.length,1);assert.equal(f.writes.length,1)
  })
  await group('04 lost upload-intent reply before any PUT may replay original intent key only',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.offer.push(normal=>{normal();throw Error('synthetic response lost before any client byte upload')})
    await f.work.change(false);assert.deepEqual(f.stages(),['offer']);assert.equal(f.draft().phase,'selected')
    await f.work.change(false);assert.deepEqual(f.stages(),['offer','offer','put','verify','attach'])
    assert.deepEqual(f.steps('offer')[0],f.steps('offer')[1]);assert.equal(f.found.size,1)
    assert.equal(f.writes.length,1)
  })
  await group('05 only boolean true acknowledges verification in original result PATCH; other payloads do not link',async f=>{
    await f.work.choosePhoto('skin','before')
    for(const data of [{acknowledged:'true'},null,{acknowledged:false},{}]){
      f.queues.verify.push(()=>({statusCode:200,data:{data}}))
      assert.equal(await f.work.edit('result'),undefined);verifyOnly(f);assert.deepEqual(f.writes,[])
    }
    assert.equal(await f.work.edit('result'),true)
    assert.deepEqual(f.stages(),['offer','put','verify','verify','verify','verify','verify','attach'])
    const checks=f.steps('verify');assert.ok(checks.every(v=>v.key===checks[0].key&&v.id===checks[0].id))
    assert.equal(f.writes[0].action,'result');assert.deepEqual(f.writes[0].body.media,[payload('skin','before',idFor(0))])
    assert.equal(f.assetCommits.length,1);assert.deepEqual(f.work.photoDrafts.value,{})
  },{status:'completed'})
  await group('06 a verified sibling keeps its asset while another awaits the original confirmation',async f=>{
    await f.work.choosePhoto('skin','before');await f.work.choosePhoto('skin','after')
    f.queues.verify.push(normal=>normal(),normal=>{normal();throw Error('synthetic second acknowledgement lost')})
    await f.work.change(false)
    assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)})
    const sibling=f.draft(A,'skin','after');assert.equal(sibling.phase,'confirm')
    assert.equal(sibling.mediaId,idFor(1));assert.deepEqual(f.writes,[])
    await f.work.change(false)
    assert.deepEqual(f.steps('verify').map(s=>s.id),[idFor(0),idFor(1),idFor(1)])
    assert.equal(f.steps('put').length,2);assert.equal(f.steps('offer').length,2)
    assert.deepEqual(f.writes[0].body.media,[payload('skin','before',idFor(0)),payload('skin','after',idFor(1))])
    assert.deepEqual(f.assetCommits,[idFor(0),idFor(1)])
  })
  for(const action of ['complete','result']){
    await group('original '+action+' acknowledgement lost retains verified photo and retries body/key without another attachment',async f=>{
      await f.work.choosePhoto('skin','before')
      const submit=action==='complete'?()=>f.work.change(false):()=>f.work.edit('result')
      f.queues.attach.push(normal=>{normal();throw Error('synthetic service write acknowledgement lost')})
      await submit()
      assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)});assert.equal(f.writes.length,1)
      await submit()
      assert.deepEqual(f.stages(),['offer','put','verify','attach','attach'])
      assert.deepEqual(f.steps('attach')[0],f.steps('attach')[1])
      assert.equal(f.writes.length,1);assert.equal(f.assetCommits.length,1);assert.deepEqual(f.work.photoDrafts.value,{})
    },{status:action==='complete'?'in_progress':'completed'})
  }
  for(const [name,diff] of [['same user new session',{token:'test-staff-b'}],['different store',{store:'42'}],
    ['different user',{user:'52'}],['different position',{staff:'62'}],['different AppID',{app:'stub-other-app'}]]){
    await group('old confirmation cannot cross '+name,async f=>{
      await f.work.choosePhoto('skin','before')
      const stall=deferred()
      f.queues.verify.push(async normal=>{const recorded=normal();await stall.wait;return recorded})
      const outgoing=f.completeSelected();await tick();assert.deepEqual(f.stages(),['offer','put','verify'])
      await f.scopeChange(diff);stall.release();await outgoing
      assert.deepEqual(f.work.photoDrafts.value,{});assert.equal(f.writes.length,0);assert.deepEqual(f.cashierReads,[])
      await f.completeSelected();assert.deepEqual(f.stages(),['offer','put','verify']);assert.deepEqual(f.cashierReads,[])
      await f.select();await f.work.choosePhoto('skin','before');await f.completeSelected()
      assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,['81'])
      assert.deepEqual(f.writes[0].body.media,[payload('skin','before',idFor(1))])
      assert.deepEqual(f.assetCommits,[idFor(0),idFor(1)])
    })
  }
  await group('service switch away and back invalidates late write; next attempt belongs only to original service',async f=>{
    await f.work.choosePhoto('skin','before')
    const stall=deferred()
    f.queues.verify.push(async normal=>{const recorded=normal();await stall.wait;return recorded})
    const first=f.completeSelected();await tick();assert.deepEqual(f.stages(),['offer','put','verify'])
    await f.select(B);assert.equal(f.draft(B),undefined);await f.select(A)
    stall.release();await first;assert.deepEqual(f.writes,[]);assert.deepEqual(f.cashierReads,[]);verifyOnly(f)
    await f.completeSelected();sameConfirmation(f);assert.deepEqual(f.cashierReads,['81'])
    assert.deepEqual(f.writes.map(w=>w.id),[A]);assert.equal(f.steps('offer').length,1);assert.equal(f.steps('put').length,1)
  })
  await group('page exit drops verify-only metadata rather than trying to recover it under another page',async f=>{
    await f.work.choosePhoto('skin','before')
    const stall=deferred()
    f.queues.verify.push(async normal=>{const recorded=normal();await stall.wait;return recorded})
    const first=f.work.change(false);await tick();assert.deepEqual(f.stages(),['offer','put','verify'])
    f.dispose();stall.release();await first;assert.deepEqual(f.work.photoDrafts.value,{})
    assert.deepEqual(f.writes,[]);assert.deepEqual(f.assetCommits,[idFor(0)])
  })
  await group('changing scope during byte read does not request intent, upload, or write',async f=>{
    await f.work.choosePhoto('skin','before')
    let deliver;f.queues.image.push(normal=>{deliver=normal})
    const first=f.work.change(false);await tick()
    await f.scopeChange({token:'test-staff-b'});deliver();await first
    assert.deepEqual(f.stages(),[]);assert.deepEqual(f.writes,[]);assert.deepEqual(f.work.photoDrafts.value,{})
  })
  await group('explicit discard then choose a different new draft; only the verified replacement attaches',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.verify.push(normal=>{normal();throw Error('synthetic lost response')})
    await f.work.change(false);verifyOnly(f)
    await f.work.choosePhoto('skin','before');verifyOnly(f);assert.equal(f.chosen.length,1)
    assert.match(f.work.error.value,/先移除/)
    f.work.removePhoto('skin','before');await f.work.choosePhoto('skin','before');await f.work.change(false)
    assert.deepEqual(f.stages(),['offer','put','verify','offer','put','verify','attach'])
    const [p,q]=f.steps('offer');assert.notEqual(p.key,q.key)
    assert.deepEqual(f.writes[0].body.media,[payload('skin','before',idFor(1))]);assert.equal(f.writes.length,1)
  })
  await group('double click during verification does not mint a second capability or repeat a write',async f=>{
    await f.work.choosePhoto('skin','before')
    const stall=deferred();f.queues.verify.push(async normal=>{await stall.wait;return normal()})
    const first=f.completeSelected();await tick();const second=f.completeSelected();await second
    assert.deepEqual(f.cashierReads,[])
    assert.deepEqual(f.stages(),['offer','put','verify']);stall.release();await first
    assert.deepEqual(f.cashierReads,['81'])
    assert.deepEqual(f.stages(),['offer','put','verify','attach'])
    assert.equal(f.writes.length,1)
  })
  await group('19 malformed 2xx attachment verification cannot clear a verified media draft or mark completion',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.attach.push(normal=>{const receipt=normal();receipt.data.data.media=[];return receipt})
    assert.equal(await f.work.change(false),undefined)
    assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)});assert.match(f.work.error.value,/结果待核对/)
    assert.equal(f.writes.length,1);assert.equal(f.steps('read').length,1)
    assert.equal(await f.work.change(false),true)
    assert.deepEqual(f.steps('attach')[0],f.steps('attach')[1]);assert.equal(f.writes.length,1)
    assert.equal(f.assetCommits.length,1);assert.equal(f.steps('put').length,1);assert.deepEqual(f.work.photoDrafts.value,{})
  })
  await group('20 authoritative attachment receipt clears photos, but failed detail read does not signal follow-up success',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.read.push(()=>{throw Error('synthetic read outage after service ACK')})
    await f.completeSelected();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,[])
    assert.deepEqual(f.work.photoDrafts.value,{});assert.match(f.work.error.value,/操作已提交，暂时无法核对原服务/)
    await f.select();assert.equal(f.work.record.value.service_internal_status,'completed')
    assert.deepEqual(f.work.record.value.media,[payload('skin','before',idFor(0))])
    assert.equal(f.steps('attach').length,1);assert.equal(f.steps('verify').length,1)
  })
  await group('21 actual completion callback opens only its original order after a normal no-photo finish',async f=>{
    await f.completeSelected()
    assert.deepEqual(f.stages(),['attach'])
    assert.deepEqual(f.writes[0].body.media,[]);assert.deepEqual(f.cashierReads,['81'])
    assert.equal(f.work.record.value.service_internal_status,'completed');assert.deepEqual(f.assetCommits,[])
  })
  await group('22 an outstanding picker cannot replace a photo after verification becomes uncertain',async f=>{
    await f.work.choosePhoto('skin','before')
    const gate=deferred();f.queues.choose.push(async normal=>{await gate.wait;return normal()})
    const picking=f.work.choosePhoto('skin','before');await tick()
    f.queues.verify.push(normal=>{normal();throw Error('synthetic confirm acknowledgement lost')})
    await f.completeSelected();verifyOnly(f)
    gate.release();await picking;verifyOnly(f)
    await f.completeSelected();assert.equal(f.writes.length,1);sameConfirmation(f)
    assert.deepEqual(f.stages(),['offer','put','verify','verify','attach'])
  })
  await group('23 explicit removal cancels the old slot selection, even if the picker returns later',async f=>{
    await f.work.choosePhoto('skin','before')
    const gate=deferred();f.queues.choose.push(async normal=>{await gate.wait;return normal()})
    const picking=f.work.choosePhoto('skin','before');await tick()
    f.work.removePhoto('skin','before');assert.equal(f.draft(),undefined)
    gate.release();await picking;assert.equal(f.draft(),undefined)
    await f.completeSelected();assert.deepEqual(f.stages(),['attach']);assert.deepEqual(f.cashierReads,['81'])
  })
  await group('24 latest explicit picker wins the slot; an earlier delayed selection is not uploaded',async f=>{
    const gate=deferred();f.queues.choose.push(async normal=>{await gate.wait;return normal()})
    const first=f.work.choosePhoto('skin','before');await tick()
    await f.work.choosePhoto('skin','before')
    const latest=f.draft().path;assert.equal(latest,f.chosen.at(-1))
    gate.release();await first;assert.equal(f.draft().path,latest)
    await f.completeSelected()
    assert.deepEqual(f.fileReads,[latest]);assert.deepEqual(f.stages(),['offer','put','verify','attach'])
  })
  await group('25 unusable upload capabilities cannot advance the slot or attempt a PUT',async f=>{
    await f.work.choosePhoto('skin','before')
    const request=global.uni.request,attempted=[]
    global.uni.request=async req=>{if(req.method==='PUT')attempted.push(req.url);return request(req)}
    const bad=[
      ...['https://','http://objects.fixture.invalid/a','https://me@objects.fixture.invalid/a','https://objects.fixture.invalid:0/a',
        'https://objects.fixture.invalid:65536/a','https://objects..fixture.invalid/a','https://objects.fixture.invalid/a%QG',
        'https://objects.fixture.invalid/a#fragment','https://objects.fixture.invalid/with space'].map(upload_url=>({upload_url})),
      ...[undefined,'2032-02-31T02:45:00Z','2032-02-10T02:45:00','no date'].map(expires_at=>({expires_at})),
    ]
    for(const fields of bad){
      f.queues.offer.push(normal=>{const r=normal();Object.assign(r.data.data,fields);return r})
      await f.completeSelected();assert.equal(f.draft().phase,'selected');assert.deepEqual(f.cashierReads,[])
    }
    assert.deepEqual(attempted,[]);assert.ok(f.steps('offer').every(step=>step.key===f.steps('offer')[0].key))
    await f.completeSelected();assert.equal(f.writes.length,1);assert.equal(attempted.length,1);assert.deepEqual(f.cashierReads,['81'])
  })
  await group('26 malformed completion projections fail closed without dropping the original verified slots',async f=>{
    await f.work.choosePhoto('skin','before')
    const mutators=[
      x=>delete x.service_record_version,x=>{x.service_record_version='18446744073709551616'},
      x=>{x.service_completed_at='invalid-time'},x=>delete x.service_started_at,x=>{x.order_item_id='92'},
      x=>{x.media.push(payload('skin','before','999'))},
      x=>{x.media.push(payload('skin','after',idFor(0)))},
      x=>{x.media.push(payload('undefined-group','before','999'))},
    ]
    for(const mutate of mutators){
      f.queues.attach.push(normal=>{const r=normal();mutate(r.data.data);return r})
      await f.completeSelected();assert.deepEqual(f.cashierReads,[])
      assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)})
    }
    await f.completeSelected();assert.equal(f.writes.length,1);assert.equal(f.steps('verify').length,1)
    const writes=f.steps('attach');assert.ok(writes.every(p=>JSON.stringify(p)===JSON.stringify(writes[0])))
    assert.deepEqual(f.cashierReads,['81'])
  })
  await group('27 result PATCH requires the exact original service tuple in the attachment receipt',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.attach.push(normal=>{const r=normal();r.data.data.pet_id='102';return r})
    await f.saveResult();assert.deepEqual(f.cashierReads,[])
    assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)})
    await f.saveResult();assert.equal(f.writes.length,1);assert.equal(f.steps('verify').length,1)
    assert.deepEqual(f.steps('attach')[0],f.steps('attach')[1]);assert.deepEqual(f.cashierReads,['81'])
  },{status:'completed'})
  await group('28 valid attachment ACK but wrong pet in post-write detail cannot authorize original checkout',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.read.push(normal=>{const r=normal();r.data.data.pet_id='102';return r})
    await f.completeSelected();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,[])
    assert.deepEqual(f.work.photoDrafts.value,{});assert.equal(f.work.record.value,null)
    assert.match(f.work.error.value,/暂时无法核对原服务/)
  })
  await group('29 same-token loss of staff assignment clears old record and drafts across the next valid boot',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.verify.push(normal=>{normal();throw Error('synthetic lost response')})
    await f.completeSelected();verifyOnly(f)
    const request=global.uni.request
    global.uni.request=async req=>req.url.endsWith('/auth/session')?{statusCode:200,data:{data:{
      platform_user_id:'51',entry_mode:'customer',staff_context:null}}}:request(req)
    await f.scopedRefresh();assert.deepEqual(f.work.photoDrafts.value,{});assert.equal(f.work.record.value,null)
    await f.completeSelected();assert.deepEqual(f.cashierReads,[]);assert.deepEqual(f.writes,[])
    global.uni.request=request;await f.scopedRefresh();await f.select();assert.equal(f.draft(),undefined)
    await f.completeSelected();assert.deepEqual(f.writes[0].body.media,[]);assert.deepEqual(f.cashierReads,['81'])
  })
  await group('30 actual save-result callback cannot navigate after a legitimate reopen seen in the latest detail',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.read.push(normal=>{const r=normal();Object.assign(r.data.data,{service_internal_status:'in_progress',
      service_record_version:'5',service_completed_at:null});return r})
    await f.saveResult();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,[])
    assert.equal(f.work.record.value.service_internal_status,'in_progress');assert.deepEqual(f.work.photoDrafts.value,{})
  },{status:'completed'})
  await group('31 stale read-back version cannot authorize a completed result even with the same service identity',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.read.push(normal=>{const r=normal();r.data.data.service_record_version='2';return r})
    await f.saveResult();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,[]);assert.equal(f.work.record.value,null)
    assert.match(f.work.error.value,/暂时无法核对原服务/)
  },{status:'completed'})
  await group('32 malformed optional inspection detail may not navigate; a valid frozen precheck still renders',async f=>{
    await f.work.choosePhoto('skin','before')
    const check={result:'no_obvious_issue',tags:['观察正常']}
    const pre={check_kind:'wash_groom',skin:check,ears:check,eyes:check,mouth:check,nails:check,coat:check}
    f.queues.read.push(normal=>{const r=normal();r.data.data.pre_service_check_items={...pre,skin:{...check,tags:'bad-tags-field'}};return r})
    await f.completeSelected();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,[])
    assert.equal(f.work.record.value,null)
    f.queues.read.push(normal=>{const r=normal();r.data.data.pre_service_check_items=pre;return r})
    await f.select();assert.equal(f.work.record.value.service_internal_status,'completed')
    assert.deepEqual(f.work.checks.value.skin,check);assert.deepEqual(f.cashierReads,[])
  })
  await group('33 native chooser cancellation is neutral and an obsolete failure cannot override the latest selection',async f=>{
    await f.work.choosePhoto('skin','before');const saved=f.draft().path
    f.queues.choose.push(()=>Promise.reject({errMsg:'chooseImage:fail cancel'}))
    await f.work.choosePhoto('skin','before');assert.equal(f.draft().path,saved);assert.equal(f.work.error.value,'')
    const gate=deferred()
    f.queues.choose.push(async ()=>{await gate.wait;throw {errMsg:'chooseImage:fail from older chooser'}})
    const first=f.work.choosePhoto('skin','before');await tick()
    await f.work.choosePhoto('skin','before');const newest=f.draft().path
    gate.release();await first;assert.equal(f.draft().path,newest);assert.equal(f.work.error.value,'')
    await f.completeSelected();assert.deepEqual(f.fileReads,[newest]);assert.deepEqual(f.cashierReads,['81'])
  })
  function disruptSession(verifiedRevocation=false){
    const origin=global.uni.request
    global.uni.request=async req=>{
      if(!req.url.endsWith('/auth/session'))return origin(req)
      if(verifiedRevocation)return {statusCode:401,data:{code:'SESSION_REVOKED'}}
      throw Error('synthetic temporary read failure')
    }
    return ()=>{global.uni.request=origin}
  }
  async function pending(f){
    await f.work.choosePhoto('skin','before')
    f.queues.verify.push(normal=>{normal();throw Error('synthetic confirm acknowledgement lost')})
    await f.completeSelected();verifyOnly(f)
    return JSON.parse(JSON.stringify(f.draft()))
  }
  await group('34 actual staff page retains exact photo confirmation through a transient session timeout only on valid same return',async f=>{
    const original=await pending(f),restore=disruptSession()
    await f.pageRefresh();assert.equal(f.api.phase.value,'retry');assert.deepEqual(f.draft(),original)
    await f.completeSelected();assert.deepEqual(f.stages(),['offer','put','verify']);assert.deepEqual(f.cashierReads,[])
    restore();await f.pageRefresh();assert.equal(f.api.phase.value,'ready');assert.deepEqual(f.draft(),original)
    await f.completeSelected();sameConfirmation(f);assert.deepEqual(f.stages(),['offer','put','verify','verify','attach'])
    assert.deepEqual(f.cashierReads,['81'])
  })
  await group('35 late confirmation spanning an auth outage cannot auto-resume even after the same session returns',async f=>{
    await f.work.choosePhoto('skin','before');const gate=deferred()
    f.queues.verify.push(async normal=>{const recorded=normal();await gate.wait;return recorded})
    const first=f.completeSelected();await tick();assert.deepEqual(f.stages(),['offer','put','verify'])
    const restore=disruptSession();await f.pageRefresh();assert.equal(f.api.phase.value,'retry')
    restore();await f.pageRefresh();assert.equal(f.api.phase.value,'ready')
    gate.release();await first;verifyOnly(f);assert.deepEqual(f.stages(),['offer','put','verify'])
    assert.deepEqual(f.cashierReads,[])
    await f.completeSelected();sameConfirmation(f);assert.deepEqual(f.cashierReads,['81'])
  })
  await group('36 confirmed revocation is not a transient pause and clears the original service and its photo draft',async f=>{
    await pending(f);f.storeListOrigin.value={actor:'previous employee',criteria:{}};const restore=disruptSession(true);await f.pageRefresh();restore()
    assert.equal(f.storeListOrigin.value,null,'revocation must erase the old performance return target')
    assert.equal(f.api.phase.value,'login');assert.equal(f.work.record.value,null);assert.deepEqual(f.work.photoDrafts.value,{})
    await f.completeSelected();assert.deepEqual(f.stages(),['offer','put','verify']);assert.deepEqual(f.cashierReads,[])
  })
  await group('37 completion receipt with the unchanged original service version cannot release the draft',async f=>{
    await f.work.choosePhoto('skin','before');const before=f.work.record.value.service_record_version
    f.queues.attach.push(normal=>{const r=normal();r.data.data.service_record_version=before;return r})
    await f.completeSelected();assert.deepEqual(f.cashierReads,[]);assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)})
    assert.equal(f.steps('read').length,1)
    await f.completeSelected();assert.deepEqual(f.steps('attach')[0],f.steps('attach')[1]);assert.equal(f.writes.length,1)
    assert.deepEqual(f.cashierReads,['81'])
  })
  for(const action of ['complete','result']){
    await group('same-version '+action+' photo contradiction keeps the original write key and blocks checkout',async f=>{
      await f.work.choosePhoto('skin','before')
      const submit=action==='complete'?f.completeSelected:f.saveResult
      const want=Object.assign({},f.work.record.value)
      f.queues.read.push(normal=>{const r=normal();r.data.data.media=[];return r})
      await submit();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,[])
      assert.deepEqual(f.draft(),{phase:'verified',mediaId:idFor(0)})
      assert.equal(f.work.record.value.service_record_version,want.service_record_version)
      assert.match(f.work.error.value,/同版服务详情与挂接回执不一致/)
      await submit();assert.deepEqual(f.steps('attach')[0],f.steps('attach')[1])
      assert.equal(f.writes.length,1);assert.equal(f.steps('verify').length,1);assert.deepEqual(f.cashierReads,['81'])
      assert.deepEqual(f.work.photoDrafts.value,{})
    },{status:action==='complete'?'in_progress':'completed'})
  }
  await group('40 real PATCH no-op may show the same service version and still open the original checkout',async f=>{
    const before=f.work.record.value.service_record_version
    f.queues.attach.push(normal=>{
      const r=normal();r.data.data.service_record_version=before;f.records.set(A,structuredClone(r.data.data));return r
    })
    await f.saveResult();assert.equal(f.writes.length,1);assert.deepEqual(f.stages(),['attach'])
    assert.equal(f.work.record.value.service_record_version,before);assert.deepEqual(f.cashierReads,['81'])
  },{status:'completed'})
  await group('41 a legitimate strictly newer completed detail can carry a newer photo mapping',async f=>{
    await f.work.choosePhoto('skin','before')
    f.queues.read.push(normal=>{
      const r=normal()
      Object.assign(r.data.data,{service_record_version:'4',media:[payload('skin','before','997'),payload('eyes','after','998')]})
      return r
    })
    await f.completeSelected();assert.equal(f.writes.length,1);assert.deepEqual(f.cashierReads,['81'])
    assert.equal(f.work.record.value.service_record_version,'4')
    assert.equal(f.work.record.value.media[0].media_asset_ref,'997');assert.deepEqual(f.work.photoDrafts.value,{})
  })
  assert.equal(checks,41)
  console.log('Staff service-photo recovery: 41/41 groups, in-memory uni only; no real files or calls')
}
main().catch(e=>{console.error(e);process.exitCode=1})
