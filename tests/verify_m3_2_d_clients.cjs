const stillUnconfirmed=require('./receipt_faults.cjs')
// Compiles the real Vue scripts/templates and talks to the isolated API. Only transport delivery
// is disrupted: success, identity, row versions, money and receipts all come from the service.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {build,transformSync}=require('esbuild'),{parse,compileTemplate,compileScript}=require('@vue/compiler-sfc')
const {proxyRefs,createSSRApp,nextTick}=require('vue'),{renderToString}=require('@vue/server-renderer')
const {signInWorkbench,mount,mountCompiledSfc,mountComponent,calls,storage}=require('./verify_k2_clients.cjs')
const root=path.join(__dirname,'..'),url=new URL(process.argv[2]),f=JSON.parse(process.argv[3])
assert.equal(url.hostname,'127.0.0.1')
for(const key of ['store_id','customer_id','order_id','settlement_id','recharge_id'])assert.match(f[key],/^[1-9][0-9]{0,19}$/)
assert.ok(Number.isSafeInteger(f.order_refund_at_ms)&&f.order_refund_at_ms>0&&f.order_refund_at_ms%1000===0)
const file=(role,name)=>path.resolve(root,'apps','miniapp','src',role==='staff'?'workbench':'','pages/index',name+'.vue')
function descriptor(name){const r=parse(fs.readFileSync(name,'utf8'),{filename:name});assert.deepEqual(r.errors,[]);return r.descriptor}
const moduleFor=(name,code)=>{const m=new Module(name,module);m.paths=Module._nodeModulePaths(root);m._compile(code,name+'.cjs');return m.exports}
const custom=s=>['view','text','picker','image','scroll-view'].includes(s)
async function render(role,name,s,props={}){
  const fn=file(role,name),code=compileTemplate({source:descriptor(fn).template.content,id:'d',filename:fn,compilerOptions:{isCustomElement:custom}})
  assert.deepEqual(code.errors,[]);const {render}=moduleFor(fn,transformSync(code.code,{format:'cjs'}).code),ctx=proxyRefs({...props,...s})
  return renderToString(createSSRApp({setup:()=>()=>render(ctx,[])}))
}
async function page(read,write){
  const fn=file('staff','index'),d=descriptor(fn);let load,show
  global.captureDShow=cb=>{show=cb};global.captureDLoad=cb=>{load=cb}
  const result=await build({stdin:{contents:compileScript(d,{id:'d'}).content,sourcefile:fn,loader:'ts',resolveDir:path.dirname(fn)},bundle:true,absWorkingDir:root,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env':JSON.stringify({VITE_NEWPET_API_BASE:url.href.replace(/\/$/,''),VITE_NEWPET_LOCAL_REFUND_READING:read?'true':'false',VITE_NEWPET_LOCAL_REFUND_POSTING:write?'true':'false'})},
    plugins:[{name:'d-page',setup(b){
      b.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycle',namespace:'test'}))
      b.onResolve({filter:/\.vue$/},()=>({path:'component',namespace:'test'}))
      b.onLoad({filter:/.*/,namespace:'test'},s=>({contents:s.path==='lifecycle'?'export const onHide=()=>{};export const onUnload=()=>{};export const onLoad=globalThis.captureDLoad;export const onShow=globalThis.captureDShow;export const onShareAppMessage=()=>{}':'export default {}'}))
    }}]})
  const p=mountCompiledSfc(moduleFor(fn,result.outputFiles[0].text).default).setup;p.login=()=>signInWorkbench(p);p.api.login=()=>signInWorkbench(p);load?.({});await show();return p
}
const wait=async(fn,msg)=>{for(let i=0;i<300;i++){const r=fn();if(r)return r;await new Promise(ok=>setTimeout(ok,20))}throw Error(msg)}
const defer=()=>{let resolve;return {promise:new Promise(ok=>resolve=ok),resolve}}
const order='/staff/orders/'+f.order_id+'/settlements/'+f.settlement_id,recharge='/staff/customers/'+f.customer_id+'/recharges/'+f.recharge_id
async function main(){
  const localStaff=(await mount('staff')).page;await localStaff.login();assert.equal(localStaff.phase.value,'ready')
  const off=await page(false,false),readonly=await page(true,false),on=await page(true,true),w=on.refund
  const guest=(await mount('customer')).page;await guest.login();assert.equal(guest.phase.value,'ready')
  assert.equal(on.context.value.staff_context.store_id,f.store_id);assert.equal(w.writable.value,true)
  assert.equal(off.refund.enabled.value,false);assert.equal(readonly.refund.enabled.value,true);assert.equal(readonly.refund.writable.value,false)
  const panel=await mountComponent('staff','StaffRefunds.vue',{work:w}),html=()=>render('staff','StaffRefunds',panel.setup,{work:w})
  const real=uni.request,login=uni.login,modal=uni.showModal,posts=[],modals=[]
  let captured,refusal,drop='',failed='',hold=null
  uni.showModal=async opts=>{modals.push(opts.content);return {confirm:true}}
  uni.request=async r=>{
    const path=new URL(r.url).pathname
    if(failed&&r.method==='GET'&&path.endsWith(failed))throw Error('test: repeated readback unavailable')
    const res=await real(r)
    if(/refund-requests|\/refunds$/.test(path)&&r.method!=='GET'){
      const packet=res.data?.data;posts.push({path,body:JSON.stringify(r.data),key:r.header['Idempotency-Key'],status:res.statusCode,code:res.data?.code,id:packet?.refund_record_id||packet?.recharge_refund_id})
      if(res.statusCode===400)refusal=res
      if(drop&&path.endsWith(drop)&&res.statusCode===201){captured=res;drop='';throw Error('test: committed response lost')}
    }
    if(hold&&!hold.seen&&path.endsWith(hold.path)&&r.method===hold.method){const g=hold;g.seen=res.statusCode;await g.go.promise}
    return res
  }
  const ledger=await mountComponent('customer','CustomerWallet.vue',{api:guest.api,store:f.store_id,onOrder:id=>guest.walletOrder(id)})
  const wallet=ledger.setup
  const date=ms=>{const time=new Date(ms+8*3600000).toISOString();w.day.value=time.slice(0,10);w.time.value=time.slice(11,16);w.second.value=time.slice(17,19);w.reason.value='D Vue local private verification'}
  function unknownAfterCommitted(path,label){
    const write=posts.at(-1),detail=label+': HTTP '+(write?.status??'not sent')+' '+(write?.code??'')+'; '+w.error.value
    assert.equal(drop,'',detail)
    assert.ok(write?.path.endsWith(path)&&write.status===201&&write.key,detail)
    assert.equal(w.pending.value?.key,write.key,detail)
    assert.equal(w.receipt.value,null,detail)
  }
  const same=(path,id,rejected)=>{const all=posts.filter(x=>x.path.endsWith(path));assert.equal(all.length,2+rejected);const entries=all.slice(rejected);assert.ok(entries[0].key);assert.equal(entries[0].body,entries[1].body);assert.equal(entries[0].key,entries[1].key);for(const e of entries){assert.equal(e.status,201);assert.equal(e.id,id)}}
  async function checkReceipt(op,source,path,rejected=0){
    const orig=w.receipt.value
    assert.ok(orig&&orig.id);assert.equal(orig.source,source);assert.equal(orig.amount,'1.00');assert.equal(w.pending.value,null)
    for(let i=0;i<2;i++){
      await w.refresh();assert.ok(w.readError.value);assert.deepEqual(w.receipt.value,orig)
      const view=await html();assert.ok(view.includes(orig.id));assert.match(view,/已核实/)
      await w.act(op);await w.retry();w.restart();assert.deepEqual(w.receipt.value,orig)
    }
    same(path,orig.id,rejected);failed='';await w.refresh();assert.equal(w.readError.value,'');return orig
  }
  try{
    const count=calls.length;await off.refund.open('order',f.order_id,f.settlement_id);assert.equal(calls.length,count)
    await readonly.refund.open('order',f.order_id,f.settlement_id);assert.ok(readonly.refund.a.value)
    assert.equal(readonly.refund.draft.value,null);await readonly.refund.act('create');assert.equal(posts.length,0)
    await on.openRefund('order',f.order_id,f.settlement_id);assert.ok(w.a.value,w.readError.value);assert.match(await html(),/本批合计还可退/)
    const channel=w.a.value.channels.find(c=>c.payment_method==='wallet'&&c.remaining_refundable_amount!=='0.00')||w.a.value.channels.find(c=>c.remaining_refundable_amount!=='0.00')
    assert.ok(channel);w.amounts.value[channel.payment_method]='1.00';await w.act('create');assert.ok(w.draft.value,w.error.value)
    // Customer view follows public DTOs; an unposted draft must be invisible.
    await guest.openBill(f.store_id,f.order_id);assert.ok(guest.ownBill.value);const before=guest.ownBill.value.order.refund_amount
    assert.equal(/refund_request_id|refund_reason|refund_allocations/.test(JSON.stringify(guest.ownBill.value)),false)
    const draftId=w.draft.value.refund_request_id,confirm='/refund-requests/'+draftId+'/confirm'
    // The previous whole second is before the actual wallet debit. A real refused write
    // must leave the draft intact; only a lost, genuinely committed 201 is recoverable below.
    const beforeConfirm=posts.length
    date(f.order_refund_at_ms-1000);await w.act('confirm')
    assert.equal(posts.length,beforeConfirm+1,'pre-debit order refund must reach the server')
    const refused=posts.at(-1)
    assert.ok(refused.path.endsWith(confirm))
    assert.equal(refused.status,400,'pre-debit order refund must be refused')
    assert.equal(refused.code,'INVALID_REQUEST')
    assert.equal(w.pending.value,null);assert.equal(w.receipt.value,null)
    assert.equal(w.draft.value?.refund_request_id,draftId)
    date(f.order_refund_at_ms);drop=confirm
    await w.act('confirm');unknownAfterCommitted(confirm,'order confirmation receipt loss');assert.match(await html(),/结果未确认/)
    assert.ok(modals.at(-1).includes('1.00')&&modals.at(-1).includes('原渠道实退'))
    await stillUnconfirmed(w.pending,w.retry,captured,[{refund_requested_amount:'2.00'},{refund_record_id:''}],[refusal])
    assert.equal(w.receipt.value,null);assert.equal(w.busy.value,false)
    failed=order+'/refund-summary';await w.retry();const orderReceipt=await checkReceipt('confirm',f.settlement_id,confirm,1)
    await guest.openBill(f.store_id,f.order_id);const bill=guest.ownBill.value
    const pennies=s=>BigInt(s.replace('.',''));assert.equal(pennies(bill.order.refund_amount)-pennies(before),100n)
    assert.equal(bill.settlements.find(x=>x.settlement_id===f.settlement_id).refund_amount!=='0.00',true)
    await on.openRechargeRefund(f.customer_id,f.recharge_id);assert.ok(w.b.value,w.readError.value);assert.match(await html(),/本笔充值的退款历史/)
    w.principal.value='1.00';date(f.order_refund_at_ms);drop=recharge+'/refunds';await w.act('record')
    unknownAfterCommitted(recharge+'/refunds','recharge refund receipt loss')
    await stillUnconfirmed(w.pending,w.retry,captured,[{returned_principal:'2.00'},{refund_mode:'owner_manual'},
      {occurred_at:'2001-02-03T00:00:00Z'}],[refusal])
    assert.equal(w.receipt.value,null);assert.equal(w.busy.value,false)
    failed=recharge+'/refund-summary';await w.retry()
    const rechargeReceipt=await checkReceipt('record',f.recharge_id,recharge+'/refunds')
    assert.ok(w.b.value.refunds.some(r=>r.recharge_refund_id===rechargeReceipt.id));assert.notEqual(w.manual.value,true)
    await wallet.ledger();let limit=10
    while(wallet.next.value&&limit--&&!wallet.rows.value.some(r=>r.balance_change_type==='recharge_refund'))await wallet.ledger(true)
    assert.ok(wallet.rows.value.some(r=>r.balance_change_type==='recharge_refund'))
    if(channel.payment_method==='wallet'){
      const event=wallet.rows.value.find(r=>r.order_id===f.order_id&&r.balance_change_type==='consumption_refund');assert.ok(event);wallet.viewOrder(event.order_id)
      await wait(()=>guest.ownBill.value?.order.order_id===f.order_id,'customer link should open original transaction')
    }
    const privateData=/refund_request_id|refund_allocations|refund-summary|refund_reason|wallet_change_reason|row_version|final_refund_blocked|coupon_lock_token|D Vue local private verification/
    assert.doesNotMatch(JSON.stringify([bill,wallet.rows.value]),privateData);assert.doesNotMatch(await render('customer','CustomerWallet',wallet,{api:guest.api,store:f.store_id}),privateData)
    assert.equal(calls.some(c=>c[2]==='customer'&&/\/staff\/|refund-summary|refund-requests/.test(c[1])),false)
    // Hold a *real* answer, re-login to the same original object, then release. It cannot
    // repopulate an earlier session's known-success cache, even if the account ID is unchanged.
    hold={path:recharge+'/refund-summary',method:'GET',go:defer()};const old=w.refresh();await wait(()=>hold.seen===200,'live summary hold')
    await on.signOut();assert.equal(w.pending.value,null);assert.equal(w.receipt.value,null);assert.equal(w.b.value,null)
    uni.login=async()=>({code:'local-owner'});await on.login();await on.openRechargeRefund(f.customer_id,f.recharge_id)
    assert.equal(w.receipt.value,null);hold.go.resolve();await old;assert.equal(w.receipt.value,null);hold=null
    // Start a harmless draft in the original batch. Transport delivers the accepted draft only
    // after logout; the new session must not inherit its pending key or receive the late DTO.
    await on.openRefund('order',f.order_id,f.settlement_id);assert.ok(w.a.value);w.amounts.value[channel.payment_method]='0.01'
    hold={path:order+'/refund-requests',method:'POST',go:defer()};const late=w.act('create');await wait(()=>hold.seen===201,'live draft write hold');assert.equal(w.pending.value?.op,'create','held accepted draft must still be pending before logout')
    await on.signOut();assert.equal(w.pending.value,null);await on.login();assert.equal(w.pending.value,null)
    hold.go.resolve();await late;assert.equal(w.target.value,null);assert.equal(w.draft.value,null);assert.equal(w.pending.value,null);hold=null
    await on.openRefund('order',f.order_id,f.settlement_id);assert.ok(w.draft.value);await w.act('close');assert.equal(w.draft.value,null)
    // Switch the live page's identity with real authenticated local fixtures. Holding the
    // original response after the switch proves late data cannot repopulate either scope.
    const originalActor=on.context.value.platform_user_id
    for(const [code,newStore] of [['local-join',false],['local-founder',true]]){
      await on.openRefund('order',f.order_id,f.settlement_id)
      hold={path:order+'/refund-summary',method:'GET',go:defer()};const slow=w.refresh()
      await wait(()=>hold.seen===200,'scope-switch response must come from real old store')
      uni.login=async()=>({code});await on.api.login()
      assert.equal(on.phase.value,'ready');assert.notEqual(on.context.value.platform_user_id,originalActor)
      assert.equal(on.context.value.staff_context.store_id!==f.store_id,newStore)
      assert.equal(w.target.value,null);assert.equal(w.receipt.value,null);assert.equal(w.pending.value,null)
      hold.go.resolve();await slow;assert.equal(w.a.value,null);hold=null
      if(newStore){await on.openRefund('order',f.order_id,f.settlement_id);assert.ok(w.readError.value);assert.equal(w.a.value,null)}
      uni.login=async()=>({code:'local-owner'});await on.api.login()
    }
    console.log('PASS real D Vue + local HTTP: staff actual-channel draft, both same-key receipts after transport loss, repeated read failures, no duplicate writes, session cleanup and customer-only original order/wallet.')
  }finally{hold?.go.resolve();uni.request=real;uni.login=login;uni.showModal=modal;ledger.unmount();panel.unmount()}
}
main().catch(e=>{console.error(e?.stack||e);process.exitCode=1})
