const stillUnconfirmed=require('./receipt_faults.cjs')
// Real local API + the existing staff index and customer wallet/order page logic.
const assert=require('node:assert/strict')
const path=require('node:path'),fs=require('node:fs'),Module=require('node:module')
const {build}=require('esbuild'),{parse,compileScript,compileTemplate}=require('@vue/compiler-sfc')
const {signInWorkbench,mount,mountCompiledSfc,mountComponent}=require('./verify_k2_clients.cjs')
const endpoint=new URL(process.argv[2]),args=JSON.parse(process.argv[3])
assert.equal(endpoint.hostname,'127.0.0.1')
const root=path.resolve(__dirname,'..')
const fileOf=(side,name='index')=>path.join(root,'apps','miniapp','src',side==='staff'?'workbench':'','pages','index',name+'.vue')
const localFixture=x=>{for(const id of Object.values(x))assert.match(id,/^[1-9][0-9]{0,19}$/)}
localFixture({store_id:args.store_id,customer_id:args.customer_id})
for(const x of [args.zero,args.mixed,args.wallet,args.session])localFixture(x)
function script(file){
  const result=parse(fs.readFileSync(file,'utf8'),{filename:file})
  assert.deepEqual(result.errors,[],file)
  const d=result.descriptor,t=compileTemplate({source:d.template.content,id:'c-local',filename:file})
  assert.deepEqual(t.errors,[],file)
  return compileScript(d,{id:'c-local'}).content
}
async function staffPage(enable){
  const f=fileOf('staff'),contents=script(f);let show,load
  global.captureCShow=fn=>{show=fn};global.captureCLoad=fn=>{load=fn}
  const result=await build({stdin:{contents,sourcefile:f,loader:'ts',resolveDir:path.dirname(f)},absWorkingDir:root,
    define:{'import.meta.env':JSON.stringify({VITE_NEWPET_API_BASE:endpoint.href.replace(/\/$/,''),VITE_NEWPET_LOCAL_SETTLEMENT_POSTING:enable?'true':'false'})},
    bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    plugins:[{name:'c-local-sfc-harness',setup(ctx){
      ctx.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycle',namespace:'test'}))
      ctx.onResolve({filter:/\.vue$/},()=>({path:'sfc',namespace:'test'}))
      ctx.onLoad({filter:/.*/,namespace:'test'},a=>({contents:a.path==='lifecycle'
        ?'export const onShow=globalThis.captureCShow;export const onHide=()=>{};export const onUnload=()=>{};export const onLoad=globalThis.captureCLoad;export const onShareAppMessage=()=>{}'
        :'export default {render:()=>null}'}))
    }}]})
  const m=new Module(f,module);m.paths=Module._nodeModulePaths(root)
  m._compile(result.outputFiles[0].text,f+'.cjs')
  const s=mountCompiledSfc(m.exports.default).setup;s.login=()=>signInWorkbench(s)
  load?.({});await show()
  return s
}
async function waitFor(f,message){
  for(let i=0;i<250;i++){const v=f();if(v)return v;await new Promise(r=>setTimeout(r,20))}
  throw Error(message)
}
async function main(){
  script(fileOf('customer'));script(fileOf('customer','CustomerWallet'))
  // Login through the existing page bridge; both endpoint and principal are real local fixtures.
  const ordinary=(await mount('staff')).page
  await ordinary.login()
  const guest=(await mount('customer')).page
  await guest.login()
  assert.equal(ordinary.context.value.staff_context.store_id,args.store_id)
  assert.equal(ordinary.phase.value,'ready');assert.equal(guest.phase.value,'ready')
  const off=await staffPage(false),on=await staffPage(true)
  assert.equal(off.cashier.extended.value,false);assert.equal(on.cashier.extended.value,true)
  const w=on.cashier,all=[]
  const real=global.uni.request,realLogin=global.uni.login
  let captured,drop=null,fail=null,confirmed=0,delayed=null
  const deferred=()=>{let resolve;const promise=new Promise(ok=>{resolve=ok});return {promise,resolve}}
  global.uni.showModal=async()=>{confirmed++;return{confirm:true,cancel:false}}
  global.uni.request=async r=>{
    const u=new URL(r.url)
    if(fail && r.method==='GET'&&u.pathname===fail)throw Error('C live test: original read unavailable')
    const res=await real(r)
    if(['PUT','POST'].includes(r.method)&&u.pathname.includes('/settlements/')){
      all.push({path:u.pathname,key:r.header['Idempotency-Key'],body:r.data,status:res.statusCode,
        payment:res.data?.data?.payment_record_id,code:res.data?.code})
      if(drop===u.pathname&&res.statusCode>=200&&res.statusCode<300){captured=res;drop=null;throw Error('C live test: lost committed response')}
    }
    if(delayed?.path===u.pathname&&!delayed.seen){
      const d=delayed;d.seen={status:res.statusCode,code:res.data?.code}
      if(res.statusCode>=200&&res.statusCode<300)await d.release.promise
    }
    return res
  }
  const p=(x,suffix)=>'/api/v1/staff/orders/'+x.order+'/settlements/'+x.settlement+'/'+suffix
  const eq=(x,suffix)=>all.filter(r=>r.path===p(x,suffix))
  const orderPath=x=>'/api/v1/staff/orders/'+x.order
  const batchPath=x=>orderPath(x)+'/settlements/'+x.settlement
  async function assertHeld(message){
    const result=await waitFor(()=>delayed.seen,message)
    assert.equal(result.status,200,message+': '+(result.code||'HTTP '+result.status))
  }
  const open=async x=>{await w.open(x.order,x.settlement);assert.equal(w.current.value.settlement_status,'pending')}
  async function stableReceipt(x,state,paid,receipt){
    const row=w.current.value
    assert.equal(row.order_id,x.order);assert.equal(row.settlement_id,x.settlement)
    assert.equal(row.settlement_status,state);assert.equal(row.paid_amount,paid)
    assert.equal(w.posting.receipt.value,receipt)
    assert.equal(w.posting.confirmed.value.order_id,x.order)
    assert.equal(w.posting.confirmed.value.settlement_id,x.settlement)
    assert.equal(w.posting.pending.value,null)
  }
  async function relogin(){
    const actor=on.context.value.platform_user_id
    global.uni.login=async()=>({code:'local-owner'})
    await on.signOut();assert.equal(on.phase.value,'login');assert.equal(w.posting.confirmed.value,null)
    await on.login();assert.equal(on.phase.value,'ready');assert.equal(on.context.value.platform_user_id,actor)
  }
  try{
    // A zero quote never posts automatically; release restores the server-confirmed original price.
    await open(args.zero)
    await w.listCoupons()
    assert.ok(w.posting.coupons.value.some(c=>c.coupon_instance_id===args.zero.coupon))
    await w.selectCoupon(args.zero.coupon)
    assert.equal(w.current.value.final_receivable_amount,'0.00')
    assert.equal(w.current.value.settlement_status,'pending')
    await w.releaseCoupon()
    assert.equal(w.current.value.final_receivable_amount,'10.00')
    assert.equal(w.current.value.coupon_instance_id,null)
    // The server has locked but the response carrying the token is lost. Don't create a new lock.
    drop=p(args.zero,'coupon-lock')
    await w.selectCoupon(args.zero.coupon)
    assert.ok(w.posting.pending.value);assert.match(w.error.value,/不要重复/)
    await w.refreshOriginal()
    assert.equal(w.current.value.coupon_instance_id,args.zero.coupon)
    assert.equal(w.quoted.value,false)
    const locked=captured.data.data.settlement
    await stillUnconfirmed(w.posting.pending,w.retry,captured,[
      {settlement:{...locked,settlement_id:args.mixed.settlement}},{coupon_lock_token:''},
      {settlement:{...locked,coupon_instance_id:null}},{lock_expires_at:'invalid'}])
    assert.equal(w.quoted.value,false);assert.equal(w.posting.posting.value,false)
    await w.retry()
    assert.equal(w.quoted.value,true)
    const locks=eq(args.zero,'coupon-lock')
    assert.equal(locks.length,3);assert.equal(locks[1].key,locks[2].key);assert.deepEqual(locks[1].body,locks[2].body)
    // Other cashier session has no bearer and may not bypass a lock with a bare zero waiver.
    const unknown=await staffPage(true)
    await unknown.cashier.open(args.zero.order,args.zero.settlement)
    assert.equal(unknown.cashier.couponBlocked.value,true)
    unknown.cashier.waiverReason.value='本会话没有原券锁'
    await unknown.cashier.waive();assert.equal(eq(args.zero,'waive').length,0)
    await w.waive();assert.equal(eq(args.zero,'waive').length,0)
    assert.match(w.error.value,/免单原因/)
    // A positive waiver response is authoritative even if the first order GET succeeds
    // and the following settlement-detail GET fails. Both successive retries may fail.
    fail=batchPath(args.zero)
    w.waiverReason.value='折扣抵足，顾客确认免单';await w.waive()
    const waiver='已核实原免单记录'
    await stableReceipt(args.zero,'waived','0.00',waiver)
    assert.match(w.error.value,/回执已确认.*读取失败/)
    for(const endpoint of [orderPath(args.zero),batchPath(args.zero)]){
      fail=endpoint;await w.refreshOriginal();await stableReceipt(args.zero,'waived','0.00',waiver)
      assert.equal(w.order.value.order.order_id,args.zero.order)
      assert.match(w.error.value,/回执已确认.*读取失败/)
    }
    fail=null;await w.refreshOriginal()
    await stableReceipt(args.zero,'waived','0.00',waiver)
    assert.equal(w.error.value,'');assert.equal(eq(args.zero,'waive').length,1)
    assert.ok(eq(args.zero,'waive')[0].body.coupon_lock_token)
    assert.equal(eq(args.zero,'payments').length,0)
    assert.equal(confirmed,1)
    // Strong validation, then deliberately lose a committed mixed receipt and fail original readback.
    await open(args.mixed);await w.listCoupons();await w.selectCoupon(args.mixed.coupon)
    assert.equal(w.current.value.final_receivable_amount,'15.00')
    w.setMode('combo');w.method.value=4;w.posting.secondMethod.value=4
    w.amount.value='10.00';w.posting.secondAmount.value='5.00'
    await w.record();assert.match(w.error.value,/不能重复/);assert.equal(eq(args.mixed,'payments').length,0)
    w.posting.secondMethod.value=0;w.posting.secondAmount.value='4.99'
    await w.record();assert.match(w.error.value,/与应收不一致/);assert.equal(eq(args.mixed,'payments').length,0)
    w.posting.secondAmount.value='5.00'
    const originalDay=w.day.value
    w.day.value='2021-02-29';await w.record()
    assert.match(w.error.value,/收款时间/);assert.equal(eq(args.mixed,'payments').length,0)
    w.day.value=originalDay;drop=p(args.mixed,'payments');await w.record()
    assert.equal(drop,null,'first interrupted payment must have committed before losing response')
    assert.ok(w.posting.pending.value)
    await w.open(args.zero.order,args.zero.settlement)
    assert.equal(w.current.value.order_id,args.zero.order)
    assert.equal(w.posting.pending.value,null);assert.equal(w.posting.receipt.value,'')
    fail=orderPath(args.mixed)
    await w.open(args.mixed.order,args.mixed.settlement)
    assert.ok(w.posting.pending.value);assert.equal(w.current.value,null)
    const paid=captured.data.data.settlement
    await stillUnconfirmed(w.posting.pending,w.retry,captured,[
      {settlement:{...paid,order_id:args.zero.order}},{settlement:{...paid,paid_amount:'0.00'}},
      {settlement:{...paid,settlement_status:'pending'}},{payment_record_id:''}])
    assert.equal(w.posting.receipt.value,'');assert.equal(w.posting.posting.value,false)
    await w.retry()
    const mixedReceipt='已核实原收款记录 '+eq(args.mixed,'payments')[0].payment
    await stableReceipt(args.mixed,'paid','15.00',mixedReceipt)
    fail=batchPath(args.mixed);await w.refreshOriginal()
    await stableReceipt(args.mixed,'paid','15.00',mixedReceipt)
    fail=null;await w.refreshOriginal()
    assert.equal(w.current.value.settlement_status,'paid');assert.equal(w.current.value.paid_amount,'15.00')
    const mixed=eq(args.mixed,'payments')
    assert.equal(mixed.length,2);assert.equal(mixed[0].key,mixed[1].key);assert.deepEqual(mixed[0].body,mixed[1].body)
    assert.equal(mixed[0].payment,mixed[1].payment);assert.ok(mixed[0].body.coupon_lock_token)
    assert.deepEqual(mixed[0].body.payment_splits.map(s=>s.payment_method),['wallet','cash'])
    assert.match(mixed[0].body.payment_occurred_at,/\+08:00$/)
    // A separate pure-wallet payment depends on the server clock (no browser-generated payment timestamp).
    await open(args.wallet);w.setMode('wallet')
    fail=orderPath(args.wallet);await w.record()
    const pure=eq(args.wallet,'payments')
    assert.equal(pure.length,1);assert.equal(Object.hasOwn(pure[0].body,'payment_occurred_at'),false)
    const cashReceipt='已核实原收款记录 '+pure[0].payment
    await stableReceipt(args.wallet,'paid','10.00',cashReceipt)
    for(const endpoint of [batchPath(args.wallet),orderPath(args.wallet)]){
      fail=endpoint;await w.refreshOriginal();await stableReceipt(args.wallet,'paid','10.00',cashReceipt)
      assert.equal(w.order.value.order.order_id,args.wallet.order)
      assert.match(w.error.value,/回执已确认.*读取失败/)
    }
    fail=null;await w.refreshOriginal()
    await stableReceipt(args.wallet,'paid','10.00',cashReceipt)
    assert.equal(eq(args.wallet,'payments').length,1)
    // Same index and same identity, but a new auth session: no cached quote or write
    // can be sent. GET failure is intentional so it cannot clean a leaked cache for us.
    await open(args.session);await w.listCoupons();await w.selectCoupon(args.session.coupon)
    assert.equal(w.quoted.value,true)
    delayed={path:p(args.session,'release-coupon-lock'),release:deferred()}
    const releasing=w.releaseCoupon();await assertHeld('live successful release response must be held')
    assert.ok(w.posting.pending.value);assert.ok(w.posting.quote.value)
    await relogin();fail=orderPath(args.session);await w.open(args.session.order,args.session.settlement)
    assert.equal(w.posting.pending.value,null);assert.equal(w.posting.quote.value,null)
    fail=null;await w.open(args.session.order,args.session.settlement)
    delayed.release.resolve();await releasing;delayed=null
    assert.equal(w.current.value.coupon_instance_id,null)
    // Delay a committed lock bearer until the same identity re-enters the very same
    // order in a new auth session. It must still look like another cashier's lock.
    await w.listCoupons()
    delayed={path:p(args.session,'coupon-lock'),release:deferred()}
    const locking=w.selectCoupon(args.session.coupon);await assertHeld('live successful coupon bearer response must be held')
    await relogin();await w.open(args.session.order,args.session.settlement)
    assert.equal(w.current.value.coupon_instance_id,args.session.coupon)
    assert.equal(w.posting.pending.value,null);assert.equal(w.posting.quote.value,null)
    delayed.release.resolve();await locking;delayed=null
    assert.equal(w.posting.quote.value,null);assert.equal(w.couponBlocked.value,true)
    // Navigation from a verified paid row shows no stale paid-state receipt on a new target.
    await w.open(args.wallet.order,args.wallet.settlement)
    assert.equal(w.current.value.order_id,args.wallet.order)
    await w.open(args.session.order,args.session.settlement)
    assert.equal(w.current.value.order_id,args.session.order)
    assert.equal(w.current.value.settlement_status,'pending')
    assert.equal(w.posting.receipt.value,'');assert.equal(w.posting.confirmed.value,null)
    const navigation=[]
    const c=await mountComponent('customer','CustomerWallet.vue',{api:guest.api,store:args.store_id,onOrder:id=>navigation.push(id)})
    try{
      await c.setup.ledger()
      const records=c.setup.rows.value.filter(r=>r.order_id===args.mixed.order)
      assert.equal(records.length,1)
      assert.equal(records[0].balance_delta,'-10.00')
      c.setup.viewOrder(records[0].order_id)
      assert.deepEqual(navigation,[args.mixed.order])
      guest.walletOrder(navigation[0])
      const bill=await waitFor(()=>guest.ownBill.value,'wallet consumption navigation should load original order')
      assert.equal(bill.order.order_id,args.mixed.order);assert.equal(bill.order.paid_amount,'15.00')
      assert.equal(bill.settlements[0].original_receivable_amount,'20.00')
      assert.equal(Object.hasOwn(bill.settlements[0],'coupon_instance_id'),false)
      assert.equal(JSON.stringify(bill).includes('coupon_lock_token'),false)
    }finally{c.unmount()}
    console.log('PASS real C1 Vue: scoped coupon/payment same-session replay; direct payment/waiver receipt survives recurring failure of either GET; relogin clears pending and bearer and drops delayed response; customer original-order readback')
  }finally{delayed?.release.resolve();global.uni.request=real;global.uni.login=realLogin;w.reset();off.cashier.reset()}
}
main().catch(e=>{
  if(e instanceof assert.AssertionError)console.error(e.message,e.stack?.split('\n').find(l=>l.includes('verify_m3_2_c_clients.cjs'))||'')
  else console.error(e)
  process.exitCode=1
})
