// Real Vue SFC setup and template checks against the isolated localhost backend.
// Only the transport is fault-injected; the single delayed write and receipt are actual HTTP.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const Module=require('node:module')
const {parse,compileScript,compileTemplate}=require('@vue/compiler-sfc')
const {build}=require('esbuild')
const {signInWorkbench,mount,mountCompiledSfc,storage}=require('./verify_k2_clients.cjs')
const base=new URL(process.argv[2]);assert.equal(base.hostname,'127.0.0.1')
const {store,order,settlement,amount,voucher,fact,occurredAt,correctable}=JSON.parse(process.argv[3])
for(const id of [store,order,settlement,voucher])assert.match(id,/^[1-9]\d{0,19}$/)
assert.match(amount,/^\d+\.\d{2}$/);assert.ok(fact&&Number.isFinite(Date.parse(occurredAt)))
assert.equal(correctable.store,store)
assert.notEqual(correctable.order,order)
for(const id of [correctable.order,correctable.settlement,correctable.voucher,correctable.tooLargeVoucher,correctable.targetStaff])
  assert.match(id,/^[1-9]\d{0,19}$/)
for(const value of [correctable.amount,correctable.tooLargeAmount])assert.match(value,/^\d+\.\d{2}$/)
assert.ok(correctable.fact&&Number.isFinite(Date.parse(correctable.occurredAt)))
const root=path.join(__dirname,'..'), target='/staff/orders/'+order+'/settlements/'+settlement
function sfc(role,name){
  const f=path.join(root,'apps','miniapp','src',role==='staff'?'workbench':'','pages/index',name+'.vue')
  const parsed=parse(fs.readFileSync(f,'utf8'),{filename:f});assert.deepEqual(parsed.errors,[])
  const source=parsed.descriptor.template.content
  assert.deepEqual(compileTemplate({filename:f,id:'c2-test',source}).errors,[])
  return {f,parsed,source}
}
async function loadStaff(flag,endpoint=base.href.replace(/\/$/,'')){
  const {f,parsed}=sfc('staff','index')
  const compiled=await build({stdin:{contents:compileScript(parsed.descriptor,{id:'c2-staff'}).content,
    sourcefile:f,loader:'ts',resolveDir:path.dirname(f)},absWorkingDir:root,
    define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(endpoint),
      'import.meta.env.VITE_NEWPET_LOCAL_SUPPLEMENT_POSTING':flag===undefined?'undefined':JSON.stringify(flag)},
    bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    plugins:[{name:'c2-wechat-runtime',setup(ctx){
      ctx.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycle',namespace:'test'}))
      ctx.onResolve({filter:/\.vue$/},()=>({path:'component',namespace:'test'}))
      ctx.onLoad({filter:/.*/,namespace:'test'},o=>({contents:o.path==='lifecycle'
        ? 'export const onUnload=()=>{};export const onShow=()=>{};export const onLoad=()=>{};export const onShareAppMessage=()=>{}'
        : 'export default {}'}))
    }}]})
  const m=new Module(f,module);m.paths=Module._nodeModulePaths(root)
  m._compile(compiled.outputFiles[0].text,f+'.cjs')
  const p=mountCompiledSfc(m.exports.default).setup;p.login=()=>signInWorkbench(p);return p
}
const cents=s=>{const [a,b]=s.split('.');return BigInt(a)*100n+BigInt(b)}
async function real(r){
  const url=new URL(r.url)
  assert.equal(url.origin,base.origin)
  const result=await fetch(url,{method:r.method,headers:{...r.header,'Content-Type':'application/json'},
    body:r.method==='GET'?undefined:JSON.stringify(r.data)})
  return {statusCode:result.status,data:result.status===204?undefined:await result.json(),
    header:Object.fromEntries(result.headers.entries())}
}
async function rejectUntrusted(auth,original,batch){
  // Isolated composable tests only: no synthetic rejection or fake original is used
  // to certify the live writes below. Neither status+code alone nor a plausible retry
  // packet can override a missing/mismatched Problem envelope on the first POST.
  const id='1fdb15ac-79f2-4773-9c78-fd8d020f9784'
  const headers={'content-type':'application/problem+json','x-request-id':id}
  const problem={type:'about:blank',title:'Conflict',status:409,code:'STATE_CONFLICT',request_id:id}
  const cases=[
    [{statusCode:409,data:problem,header:{...headers,'x-request-id':'unrelated'}}],
    [{statusCode:409,data:{...problem,status:400},header:headers}],
    [{statusCode:409,data:{code:'STATE_CONFLICT'},header:headers}],
    [{statusCode:409,data:problem,header:{...headers,'content-type':'text/html'}}],
    [{statusCode:503,data:{...problem,status:503},header:headers}],
    [{statusCode:400,data:{...problem,status:400,code:'VERSION_CONFLICT'},header:headers}],
    // Same order and batch with a plausible success envelope are not enough.
    // Isolate stale version, wrong total, changed receivable and incompatible state.
    [{stale:{order_amount_version:batch.order_amount_version}}],
    [{stale:{paid_amount:batch.paid_amount}}],
    [{stale:{final_receivable_amount:'0.00'}}],
    [{stale:{settlement_status:'pending'}}],
    [{stale:{order_amount_version:String(BigInt(batch.order_amount_version)+2n)}}],
    [{checkLarge:true,stale:{}}],
    [{storageLoss:true}]
  ]
  const saved=global.uni.request
  try{
    for(let i=0;i<cases.length;i++){
      const syntheticOrder='98999990'+i,syntheticBatch='98999991'+i
      const p=await loadStaff('true')
      const scoped={...batch,order_id:syntheticOrder,settlement_id:syntheticBatch}
      const stimulus=cases[i][0]
      if(stimulus.checkLarge)Object.assign(scoped,{order_amount_version:'9007199254740999',paid_amount:'900719925474099.99'})
      p.api.context.value=auth;p.api.phase.value='ready'
      p.cashier.order.value={...original,order:{...original.order,order_id:syntheticOrder}}
      p.cashier.current.value=scoped
      const w=p.supplement
      let requested=0
      global.uni.request=async req=>{
        const fixturePath='/staff/orders/'+syntheticOrder+'/settlements/'+syntheticBatch
        if(req.method==='GET'&&req.url.endsWith(fixturePath))return {statusCode:200,data:{data:scoped}}
        if(req.method==='POST'&&req.url.endsWith(fixturePath+'/supplements')){
          requested++
          const fixture=cases[i][0]
          if(!fixture.stale)return fixture
          const sum=cents(scoped.paid_amount)+cents(amount)
          const value={payment_record_id:'900002',settlement:{...scoped,
              order_amount_version:String(BigInt(scoped.order_amount_version)+1n),
              paid_amount:String(sum/100n)+'.'+String(sum%100n).padStart(2,'0'),...fixture.stale}}
          return {statusCode:201,data:{request_id:id,data:value},header:{'x-request-id':id,'content-type':'application/json'}}
        }
        throw Error('unexpected outbound path in local Problem classifier test')
      }
      w.begin();w.fact.value=fact;w.voucher.value=voucher;w.amount.value=amount
      const at=new Date(Date.parse(occurredAt)+8*3600000).toISOString()
      w.day.value=at.slice(0,10);w.time.value=at.slice(11,23)
      if(stimulus.storageLoss){
        const save=global.uni.setStorageSync
        global.uni.setStorageSync=(key,value)=>{if(!key.startsWith('newpet:c2:local:'))save(key,value)}
        try{await w.submit()}finally{global.uni.setStorageSync=save}
        assert.equal(requested,0);assert.match(w.error.value,/未完整保存/)
        assert.equal(w.pending.value,null);assert.equal(w.form.value,true)
        continue
      }
      await w.submit()
      if(stimulus.checkLarge){
        assert.equal(requested,1);assert.equal(w.pending.value,null)
        assert.equal(w.receipt.value.settlement.order_amount_version,'9007199254741000')
        assert.equal(cents(w.receipt.value.settlement.paid_amount),cents(scoped.paid_amount)+cents(amount))
        continue
      }
      assert.equal(requested,1);assert.ok(w.pending.value,'inconclusive receipt '+i+' released original intent')
      assert.equal(w.receipt.value,null);assert.equal(w.form.value,false)
      assert.doesNotMatch(w.error.value,/本次未入账/)
      const marker=[...storage.keys()].find(k=>k.startsWith('newpet:c2:local:')&&k.endsWith(':'+syntheticOrder+':'+syntheticBatch))
      assert.ok(marker)
      storage.delete(marker) // remove only this synthetic test's isolated storage partition
    }
  }finally{global.uni.request=saved}
}
async function run(){
  assert.match(sfc('staff','index').source,/<LocalSupplement v-if="supplementVisible" :work="supplement"/)
  const form=sfc('staff','LocalSupplement').source
  assert.match(form,/一张收据全额归本次原批/);assert.match(form,/@click="w.verify\(\)"/)
  assert.match(sfc('customer','index').source,/ownBill\.order\.paid_amount/)

  const savedRequest=global.uni.request,savedLogin=global.uni.login,savedEnv=global.uni.getAccountInfoSync,realNow=Date.now
  global.uni.login=async()=>({code:'local-owner'})
  global.uni.request=real
  try{
    const staff=await loadStaff('true')
    await staff.login();assert.equal(staff.context.value.staff_context.store_id,store)
    await staff.cashier.open(order,settlement)
    assert.equal(staff.bill.value.order.order_id,order);assert.equal(staff.settlement.value.settlement_status,'paid')
    assert.equal(staff.supplement.visible.value,true)
    const first=staff.settlement.value, auth=staff.context.value
    for(const [flag,endpoint] of [[undefined,base.href],['false',base.href],['true',''],['true','https://example.invalid/api/v1'],
                                  ['true','https://127.0.0.1.example.invalid/api/v1']]){
      const gated=await loadStaff(flag,endpoint)
      gated.api.context.value=auth;gated.api.phase.value='ready'
      gated.cashier.order.value=staff.bill.value;gated.cashier.current.value=first
      assert.equal(gated.supplement.visible.value,false);gated.supplement.begin();assert.equal(gated.supplement.form.value,false)
    }
    for(const version of ['trial','release']){
      global.uni.getAccountInfoSync=()=>({miniProgram:{envVersion:version}})
      const gated=await loadStaff('true')
      gated.api.context.value=auth;gated.api.phase.value='ready'
      gated.cashier.order.value=staff.bill.value;gated.cashier.current.value=first
      assert.equal(gated.supplement.visible.value,false)
    }
    global.uni.getAccountInfoSync=savedEnv
    await rejectUntrusted(auth,staff.bill.value,first)
    const w=staff.supplement,seen=[],bCalls=[]
    let mode='delay',queued,actual,post=false, balanceFails=0,revocationSeen=false
    global.uni.request=async r=>{
      const uri=new URL(r.url).pathname
      if(uri.endsWith('/wallet')&&r.method==='GET'){balanceFails++;throw Error('simulated balance read failure')}
      if(uri.endsWith(target)&&r.method==='GET'){
        bCalls.push(uri)
        if(mode==='original-offline')throw Error('simulated original read failure')
        if(mode==='revoke-after-get'){
          const original=await real(r)
          assert.equal(original.statusCode,200)
          // The actual authoritative GET just succeeded. Revoke the bearer on the
          // server without locally logging out, so the ensuing proof POST sees a real 401.
          mode='observe-revoked'
          const token=storage.get('newpet:staff:token')
          assert.ok(token)
          await staff.api.call('/auth/session','DELETE')
          assert.equal(staff.phase.value,'ready')
          assert.equal(storage.get('newpet:staff:token'),token)
          return original
        }
      }
      if(uri.endsWith(target+'/supplements')&&r.method==='POST'){
        seen.push([r.header['Idempotency-Key'],JSON.parse(JSON.stringify(r.data))])
        if(mode==='delay'){queued=r;throw Error('client timeout; original write still in flight')}
        if(mode==='observe-revoked'){
          const forbidden=await real(r)
          assert.equal(forbidden.statusCode,401)
          assert.equal(forbidden.data.code,'SESSION_REVOKED')
          revocationSeen=true;mode='normal'
          return forbidden
        }
        if(mode==='429'){mode='normal';return {statusCode:429,data:{code:'TOO_MANY_REQUESTS'},header:{'retry-after':'5'}}}
        post=true
      }
      return real(r)
    }
    const actualChina=new Date(Date.parse(occurredAt)+8*3600000).toISOString()
    w.begin();w.fact.value=fact;w.voucher.value=voucher;w.amount.value=amount
    w.day.value=actualChina.slice(0,10);w.time.value=actualChina.slice(11,23)
    await w.submit();assert.ok(w.pending.value);assert.equal(w.receipt.value,null);assert.equal(seen.length,1)
    const body=seen[0][1]
    assert.deepEqual(body.payment_splits,[{payment_method:'cash',payment_amount:amount,external_collection_id:voucher}])
    assert.equal(body.order_amount_version,first.order_amount_version)
    assert.equal(Date.parse(body.payment_occurred_at),Date.parse(occurredAt))
    const stable=bCalls.length
    await w.verify();assert.equal(bCalls.length,stable+1);assert.equal(seen.length,1)
    assert.match(w.error.value,/版本尚未推进/)
    actual=await real(queued)
    assert.equal(actual.statusCode,201,JSON.stringify(actual.data))
    const receipt=actual.data.data
    assert.match(receipt.payment_record_id,/^[1-9]\d{0,19}$/)
    assert.equal(receipt.settlement.settlement_id,settlement)
    assert.equal(receipt.settlement.final_receivable_amount,first.final_receivable_amount)
    assert.equal(cents(receipt.settlement.paid_amount),cents(first.paid_amount)+cents(amount))
    await assert.rejects(staff.api.call('/staff/customers/'+staff.bill.value.customer_id+'/wallet'))
    assert.equal(balanceFails,1)
    mode='original-offline'
    await w.verify();assert.equal(seen.length,1);assert.ok(w.pending.value)
    mode='revoke-after-get';await w.verify()
    assert.equal(revocationSeen,true);assert.equal(seen.length,2);assert.deepEqual(seen[1],seen[0]);assert.equal(staff.phase.value,'login')
    assert.equal(w.pending.value,null);assert.equal(w.visible.value,false)
    await w.verify();assert.equal(seen.length,2)
    // Recovery after an upgrade: older pending entries do not have the pre-write paid amount.
    const pendingKey=[...storage.keys()].find(k=>k.startsWith('newpet:c2:local:')&&k.endsWith(':'+order+':'+settlement))
    const legacy={...storage.get(pendingKey)}
    assert.equal(legacy.priorPaid,first.paid_amount);delete legacy.priorPaid;storage.set(pendingKey,legacy)
    await staff.login();assert.equal(staff.context.value.platform_user_id,auth.platform_user_id)
    await staff.cashier.open(order,settlement)
    assert.ok(w.pending.value);assert.equal(w.pending.value.key,seen[0][0])

    const current=staff.settlement.value
    staff.cashier.current.value={...current,settlement_id:'999999999'}
    assert.equal(w.pending.value,null)
    await w.verify();assert.equal(seen.length,2)
    staff.cashier.current.value=current
    assert.ok(w.pending.value)
    mode='429';await w.verify();assert.equal(seen.length,3)
    assert.match(w.error.value,/等候/)
    const before=bCalls.length
    await w.verify();assert.equal(bCalls.length,before);assert.equal(seen.length,3)
    Date.now=()=>realNow()+6000
    await w.verify()
    Date.now=realNow
    assert.ok(post);assert.equal(seen.length,4)
    for(const capture of seen)assert.deepEqual(capture,seen[0])
    assert.deepEqual(w.receipt.value,receipt);assert.equal(w.pending.value,null)
    assert.equal(staff.settlement.value.paid_amount,receipt.settlement.paid_amount)
    assert.ok(![...storage.keys()].some(s=>s.startsWith('newpet:c2:local:')))

    // A distinct real original: race the first POST with an independent attribution
    // update, then use an otherwise valid receipt above the approved difference.
    // Both server rejections must release only the exact just-created attempt.
    const fixed='/staff/orders/'+correctable.order
    const correctedPath=fixed+'/settlements/'+correctable.settlement
    await staff.cashier.open(correctable.order,correctable.settlement)
    const paid=staff.settlement.value
    assert.equal(paid.settlement_status,'paid');assert.equal(staff.bill.value.order.store_id,store)
    assert.notEqual(staff.bill.value.order_performance_staff_id,correctable.targetStaff)
    let raceVersion=true
    const attempts=[]
    global.uni.request=async r=>{
      const uri=new URL(r.url).pathname
      if(raceVersion&&r.method==='GET'&&uri.endsWith(correctedPath)){
        raceVersion=false
        const beforeRace=await real(r)
        assert.equal(beforeRace.statusCode,200)
        const changed=await staff.api.call(fixed+'/performance-attribution','PATCH',{
          order_amount_version:beforeRace.data.data.order_amount_version,
          order_performance_staff_id:correctable.targetStaff,audit_reason:null},'c2vue-real-version-race')
        assert.equal(BigInt(changed.order_amount_version),BigInt(paid.order_amount_version)+1n)
        return beforeRace
      }
      const response=await real(r)
      if(r.method==='POST'&&uri.endsWith(correctedPath+'/supplements'))
        attempts.push({status:response.statusCode,code:response.data.code,key:r.header['Idempotency-Key'],
                       body:JSON.parse(JSON.stringify(r.data))})
      return response
    }
    w.begin();w.fact.value=correctable.fact;w.voucher.value=correctable.tooLargeVoucher;w.amount.value=correctable.tooLargeAmount
    const correctChina=new Date(Date.parse(correctable.occurredAt)+8*3600000).toISOString()
    w.day.value=correctChina.slice(0,10);w.time.value=correctChina.slice(11,23)
    function canCorrect(){
      assert.equal(w.form.value,true);assert.equal(w.pending.value,null);assert.equal(w.receipt.value,null)
      assert.match(w.error.value,/本次未入账/)
      assert.equal(w.amount.value,correctable.tooLargeAmount);assert.equal(w.voucher.value,correctable.tooLargeVoucher)
      assert.ok(![...storage.keys()].some(k=>k.startsWith('newpet:c2:local:')))
      assert.equal(staff.settlement.value.paid_amount,paid.paid_amount)
    }
    await w.submit();canCorrect()
    assert.deepEqual(attempts.map(a=>[a.status,a.code]),[[409,'VERSION_CONFLICT']])
    const currentVersion=staff.settlement.value.order_amount_version
    assert.equal(BigInt(currentVersion),BigInt(paid.order_amount_version)+1n)
    await w.submit();canCorrect()
    assert.deepEqual(attempts.map(a=>[a.status,a.code]),[[409,'VERSION_CONFLICT'],[409,'RECEIVABLE_AMOUNT_CONFLICT']])
    assert.equal(staff.settlement.value.order_amount_version,currentVersion)
    w.voucher.value=correctable.voucher;w.amount.value=correctable.amount
    await w.submit()
    assert.deepEqual(attempts.map(a=>a.status),[409,409,201])
    assert.equal(new Set(attempts.map(a=>a.key)).size,3)
    assert.deepEqual(attempts.map(a=>a.body.order_amount_version),[paid.order_amount_version,currentVersion,currentVersion])
    assert.deepEqual(attempts.map(a=>a.body.payment_splits[0].external_collection_id),
      [correctable.tooLargeVoucher,correctable.tooLargeVoucher,correctable.voucher])
    assert.equal(w.pending.value,null);assert.equal(w.form.value,false);assert.equal(w.error.value,'')
    const corrected=w.receipt.value
    assert.ok(corrected)
    assert.equal(corrected.settlement.final_receivable_amount,paid.final_receivable_amount)
    assert.equal(cents(corrected.settlement.paid_amount),cents(paid.paid_amount)+cents(correctable.amount))

    global.uni.login=savedLogin
    const customer=(await mount('customer')).page
    await customer.login()
    await customer.openBill(store,order)
    assert.equal(customer.ownBill.value.order.order_id,order)
    assert.equal(customer.ownBill.value.settlements.find(s=>s.settlement_id===settlement).paid_amount,receipt.settlement.paid_amount)
    await customer.openBill(store,correctable.order)
    assert.equal(customer.ownBill.value.settlements.find(s=>s.settlement_id===correctable.settlement).paid_amount,corrected.settlement.paid_amount)
  }finally{global.uni.login=savedLogin;global.uni.getAccountInfoSync=savedEnv;global.uni.request=savedRequest;Date.now=realNow}
  console.log('PASS C2 v0.3 real staff and customer Vue: real zero-write version/amount rejection and corrected original receipt; untrusted/out-of-pair Problem holds intent; default/develop/loopback gates; real synthetic receipt; same-version no POST; unavailable wallet/original reads; actual session revocation/401 and same-account same-key; exact receipt; 429 backoff; original customer projection.')
}
require('./verify_local_supplement_template.cjs')().then(run).catch(e=>{console.error(e);process.exitCode=1})
