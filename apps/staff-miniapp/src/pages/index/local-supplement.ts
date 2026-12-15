import {computed,ref,watch,getCurrentScope,onScopeDispose} from 'vue'
import {actionKey,ApiError,displayTime,type miniapp} from '../../../../shared/k2'
import {compareId,isId,staffScope} from '../../../../shared/product-sales'
import {moneyValue} from './settlement'
import {equalsTotal} from './settlement-posting'
import type {components} from '../../api-types'
type S=components['schemas']
type Settlement=S['Settlement']
type Target={store:string,order:string,batch:string}
type Pending={scope:string,target:Target,key:string,body:S['Supplement'],priorPaid?:string,notBefore?:number}
type Opt={order:()=>S['StaffOrder']|null,batch:()=>Settlement|null,busy:()=>boolean,onRefresh:(s:Settlement)=>void}

const base=(import.meta.env.VITE_NEWPET_API_BASE || '').replace(/\/$/,'')
export function localSupplementEnabled(){
  try{
    return import.meta.env.VITE_NEWPET_LOCAL_SUPPLEMENT_POSTING==='true' &&
      uni.getAccountInfoSync().miniProgram.envVersion==='develop' &&
      /^https?:\/\/(?:localhost|127\.0\.0\.1)(?::[1-9]\d{0,4})?\/api\/v1$/.test(base) &&
      Number(base.match(/:(\d+)\/api\/v1$/)?.[1]||0)<=65535
  }catch{ return false }
}
const same=(row:Settlement|null,t:Target)=>row?.order_id===t.order && row.settlement_id===t.batch
const path=(t:Target)=>'/staff/orders/'+t.order+'/settlements/'+t.batch
const validKey=(k:unknown)=>typeof k==='string'&&/^k2-[a-z0-9-]+$/.test(k)
const preWriteRejection=(e:unknown):e is ApiError=>e instanceof ApiError && e.trustedProblem &&
  ((e.status===400 && e.code==='INVALID_REQUEST') ||
   (e.status===409 && ['VERSION_CONFLICT','RECEIVABLE_AMOUNT_CONFLICT','STATE_CONFLICT'].includes(e.code)))
const sameAttempt=(a:Pending|null,b:Pending)=>!!a && a.scope===b.scope && a.key===b.key &&
  a.target.store===b.target.store && a.target.order===b.target.order && a.target.batch===b.target.batch &&
  a.priorPaid===b.priorPaid && JSON.stringify(a.body)===JSON.stringify(b.body)
const exactMoney=(v:unknown):v is string=>typeof v==='string' && moneyValue(v)===v
// One committed supplement advances the root exactly once, including on replay of the original snapshot.
// Versions are decimal strings and can exceed Number.MAX_SAFE_INTEGER on the device.
function oneVersionAfter(old:string,current:string){
  if(!isId(old)||!isId(current))return false
  let i=old.length-1
  while(i>=0&&old[i]==='9')i--
  return current===(i<0?'1':old.slice(0,i)+String(Number(old[i])+1))+'0'.repeat(old.length-1-i)
}
function receiptMatches(p:Pending,checked:Settlement,result:S['PaymentResult']){
  const row=result?.settlement
  if(!isId(result?.payment_record_id)||!row||!same(row,p.target)||row.settlement_status!=='paid'||
     !oneVersionAfter(p.body.order_amount_version,row.order_amount_version)||!exactMoney(row.paid_amount)||
     !exactMoney(row.final_receivable_amount)||row.final_receivable_amount!==checked.final_receivable_amount)return false
  const cash=p.body.payment_splits[0].payment_amount
  if(p.priorPaid!==undefined)return equalsTotal([p.priorPaid,cash],row.paid_amount)
  // Pre-upgrade intents have no saved pre-payment balance. Require the replayed receipt
  // to agree with the reloaded original batch; never derive success from a balance alone.
  return checked.settlement_status==='paid' && row.paid_amount===checked.paid_amount &&
    isId(checked.order_amount_version) && compareId(checked.order_amount_version,row.order_amount_version)>=0
}
const stampTime=(d:string,t:string)=>{
  if(!/^\d{4}-\d{2}-\d{2}$/.test(d) || !/^(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,3})?$/.test(t))return null
  const iso=d+'T'+t+'+08:00', parsed=Date.parse(iso)
  if(!Number.isFinite(parsed)||parsed>Date.now()||displayTime(iso).slice(0,10)!==d)return null
  return iso
}

export function localSupplement(api:ReturnType<typeof miniapp>,opt:Opt){
  const amount=ref(''),fact=ref(''),voucher=ref(''),day=ref(''),time=ref(''),reason=ref('')
  const form=ref(false),busy=ref(false),error=ref(''),notice=ref('')
  const pending=ref<Pending|null>(null),receipt=ref<S['PaymentResult']|null>(null)
  const target=computed<Target|null>(()=>{
    const order=opt.order()?.order,batch=opt.batch(),member=api.context.value?.staff_context
    if(!order || !batch || !member || order.store_id!==member.store_id ||
       batch.order_id!==order.order_id || !isId(batch.order_id) || !isId(batch.settlement_id))return null
    return {store:order.store_id,order:order.order_id,batch:batch.settlement_id}
  })
  const identity=()=>localSupplementEnabled()&&api.phase.value==='ready'?staffScope(api):''
  const bound=()=>{
    const user=identity(),t=target.value
    return user&&t?[user,api.context.value!.staff_context!.role_key,t.order,t.batch].join(':'):''
  }
  const canStart=computed(()=>!!bound() && opt.batch()?.settlement_status==='paid' && !pending.value)
  const visible=computed(()=>!!bound() && (canStart.value||!!pending.value||!!receipt.value))
  const slot=(scope:string)=>'newpet:c2:local:'+base+':'+scope
  let epoch=0
  function load(scope:string,t:Target){
    const p=uni.getStorageSync(slot(scope)) as Pending|undefined
    if(!p)return null
    const body=p.body
    if(p.scope!==scope || p.target?.store!==t.store || p.target.order!==t.order || p.target.batch!==t.batch || !validKey(p.key) ||
      (p.priorPaid!==undefined&&!exactMoney(p.priorPaid)) || !isId(body?.order_amount_version) || typeof body.verified_fact_ref!=='string' || !body.verified_fact_ref.trim() ||
      !body.payment_occurred_at || !Array.isArray(body.payment_splits) || body.payment_splits.length!==1 ||
      body.payment_splits[0]?.payment_method!=='cash' || !isId(body.payment_splits[0].external_collection_id) ||
      !exactMoney(body.payment_splits[0].payment_amount) ||
      body.payment_splits[0].payment_amount==='0.00')
      throw new Error('本批待核实材料不完整；请停止登记。')
    return p
  }
  function reset(){
    ++epoch;form.value=false;busy.value=false;pending.value=null;receipt.value=null;error.value='';notice.value=''
    amount.value='';fact.value='';voucher.value='';reason.value='';day.value='';time.value=''
    const scope=bound(),t=target.value
    if(scope&&t)try{pending.value=load(scope,t)}catch(e){error.value=(e as Error).message}
  }
  watch(bound,reset,{flush:'sync',immediate:true})
  if(getCurrentScope())onScopeDispose(reset)
  function capture(){
    const scope=bound(),t=target.value,seq=epoch
    return {scope,t,ok:()=>!!scope&&scope===bound()&&seq===epoch}
  }
  type Capture=ReturnType<typeof capture>
  function begin(){
    if(!canStart.value||busy.value||opt.busy())return
    try{pending.value=load(bound(),target.value!)}catch(e){error.value=(e as Error).message;return}
    if(pending.value)return
    const now=new Date().toISOString(),local=displayTime(now)
    day.value=local.slice(0,10);time.value=local.slice(11,16)+':'+now.slice(17,19)
    form.value=true;receipt.value=null;error.value='';notice.value=''
  }
  function save(p:Pending){
    uni.setStorageSync(slot(p.scope),p)
    if(!sameAttempt(load(p.scope,p.target),p))throw new Error('本批待核实操作未完整保存。')
    pending.value=p
  }
  function forget(p:Pending){
    if(!sameAttempt(load(p.scope,p.target),p))throw new Error('本批待核实操作已变化。')
    uni.removeStorageSync(slot(p.scope));pending.value=null
  }
  async function original(s:Capture){
    const row=await api.call<Settlement>(path(s.t!))
    if(!s.ok())return null
    if(!same(row,s.t!))throw Error('返回的不是本次原结算批次，已停止。')
    opt.onRefresh(row)
    return row
  }
  function blocked(p:Pending){
    if(!p.notBefore||p.notBefore<=Date.now())return false
    error.value='请求频繁，请至少等候 '+Math.ceil((p.notBefore-Date.now())/1000)+' 秒后再核实原流水。'
    return true
  }
  function fail(e:unknown,s:Capture,p:Pending|null){
    if(!s.ok())return
    if(p&&e instanceof ApiError&&e.status===429){
      const next={...p,notBefore:e.retryAfter?? Date.now()+60000}
      try{save(next)}catch{pending.value=next}
      if(!blocked(next))error.value='请求频繁，请稍后再核实原流水。'
    }else if(p&&e instanceof ApiError&&e.code==='IDEMPOTENCY_CONFLICT'){
      error.value='原键与原记录冲突，请人工核对原批和凭证；不要换键，也不要再次收款。'
    }else if(p&&e instanceof ApiError&&e.status===401){
      error.value='会话已失效，请用同一账号重新登录后核实，不要重新登记。'
    }else if(p)error.value='尚未确认原补收流水。请核实原记录；不要重新登记或再次收款。'
    else error.value=(e as Error).message
  }
  async function releaseRejected(e:unknown,s:Capture,p:Pending){
    // Only the first fresh POST can release its own unchanged, unambiguous pre-write
    // rejection. An old intent, an uncertain response or a verification cannot do so.
    if(!preWriteRejection(e)||!s.ok()||!s.t||!sameAttempt(pending.value,p))return false
    try{
      if(!sameAttempt(load(s.scope,s.t),p))return false
      forget(p)
    }catch{return false}
    form.value=true
    error.value='本次未入账。'+e.message+'核对后可修正这一笔已收现金，不要再次收款。'
    try{await original(s)}catch{/* Keep the draft; the next explicit submission re-reads its original first. */}
    return true
  }
  function settle(s:Capture,p:Pending,checked:Settlement,result:S['PaymentResult']){
    if(!s.ok())return false
    if(!receiptMatches(p,checked,result))
      throw new Error('原流水回执不匹配。')
    forget(p)
    receipt.value=result;form.value=false;notice.value='已核实本批现金补记流水。'
    return true
  }
  async function submit(){
    if(!canStart.value||!form.value||busy.value||opt.busy())return
    const s=capture(),shown=opt.batch()
    if(!s.ok()||!s.t||!shown)return
    const cash=moneyValue(amount.value.trim()),external=voucher.value.trim(),proof=fact.value.trim(),why=reason.value.trim()
    const occurred=stampTime(day.value,time.value.trim())
    if(!cash||cash==='0.00'||!isId(external)||!proof||[...proof].length>191||[...why].length>255||!occurred){
      error.value='请核对一张本地现金收据的全额、凭证编号、事实引用和实际收款日期时间。';return
    }
    busy.value=true;error.value='';notice.value=''
    let p:Pending|null=null
    try{
      const saved=load(s.scope,s.t);if(saved){pending.value=saved;form.value=false;return}
      const fresh=await original(s)
      if(!s.ok()||!fresh)return
      if(fresh.settlement_status!=='paid'||!isId(fresh.order_amount_version)||
         !exactMoney(fresh.paid_amount)||!exactMoney(fresh.final_receivable_amount)||
         fresh.order_amount_version!==shown.order_amount_version){
        throw new Error('原批或金额版本已变化，请重新核对后登记。')
      }
      const body:S['Supplement']={order_amount_version:shown.order_amount_version,verified_fact_ref:proof,
        payment_occurred_at:occurred,payment_splits:[{payment_method:'cash',payment_amount:cash,external_collection_id:external}],audit_reason:why||null}
      const intent={scope:s.scope,target:s.t,body,priorPaid:fresh.paid_amount,key:actionKey()([s.scope,body])}
      save(intent);p=intent;form.value=false
      let result:S['PaymentResult']
      try{
        result=await api.call<S['PaymentResult']>(path(s.t)+'/supplements','POST',p.body,p.key)
      }catch(e){if(await releaseRejected(e,s,p))return;throw e}
      if(!settle(s,p,fresh,result))return
      try{await original(s)}catch{if(s.ok())error.value='原补收流水已确认，但最新原批读取失败，请刷新原批。'}
    }catch(e){fail(e,s,p)}
    finally{if(s.ok())busy.value=false}
  }
  async function verify(){
    const s=capture()
    if(!s.ok()||!s.t||busy.value||opt.busy())return
    let p:Pending|null=null
    busy.value=true;error.value='';notice.value=''
    try{
      p=load(s.scope,s.t)
      if(!p||blocked(p))return
      const fresh=await original(s)
      if(!s.ok()||!fresh)return
      // The exact same key and old payload are safe only after the monotonic order
      // version has advanced: a receipt miss can then only reach the stale-version
      // rejection, never a new booking. Totals and wallet balances prove nothing.
      if(!isId(fresh.order_amount_version)||compareId(fresh.order_amount_version,p.body.order_amount_version)<=0){
        error.value='原批版本尚未推进，不能安全核实原流水。请勿重新登记或收款。';return
      }
      const result=await api.call<S['PaymentResult']>(path(s.t)+'/supplements','POST',p.body,p.key)
      settle(s,p,fresh,result)
    }catch(e){fail(e,s,p)}
    finally{if(s.ok())busy.value=false}
  }
  return {visible,canStart,busy,pending,receipt,form,amount,fact,voucher,day,time,reason,error,notice,begin,submit,verify}
}
export type LocalSupplementWork=ReturnType<typeof localSupplement>
