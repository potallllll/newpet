import {computed,ref,shallowRef} from 'vue'
import type {components} from '../../api-types'
import {actionKey,displayTime,miniapp,rejectedWrite} from '../../../../../shared/k2'
import {isId,staffScope} from '../../../../../shared/product-sales'

type S=components['schemas']
type Api=ReturnType<typeof miniapp>
type Kind='lock'|'release'|'record'|'waive'
type Attempt={scope:string,base:string,orderId:string,settlementId:string,kind:Kind,path:string,method:'PUT'|'POST',body:object,key:string}
type Target={orderId:string,settlementId:string}
type Success=S['CouponLock']|S['Settlement']|S['PaymentResult']

// Do not apply a quote/payment acknowledgement from a different order or batch.
export function matchesReceipt(a:Pick<Attempt,'kind'|'orderId'|'settlementId'|'body'>,value:Success){
  const row=a.kind==='lock'||a.kind==='record'?(value as S['CouponLock']|S['PaymentResult'])?.settlement:value as S['Settlement']
  if(!row||row.order_id!==a.orderId||row.settlement_id!==a.settlementId||!isId(row.order_amount_version))return false
  switch(a.kind){
    case 'lock':{
      const q=value as S['CouponLock']
      return row.settlement_status==='pending'&&row.coupon_instance_id===(a.body as S['CouponLockInput']).coupon_instance_id&&
        typeof q.coupon_lock_token==='string'&&/^\S{1,512}$/.test(q.coupon_lock_token)&&Number.isFinite(Date.parse(q.lock_expires_at))
    }
    case 'release':return row.settlement_status==='pending'&&row.coupon_instance_id===null
    case 'waive':return row.settlement_status==='waived'&&row.final_receivable_amount==='0.00'&&row.paid_amount==='0.00'
    case 'record':return isId((value as S['PaymentResult']).payment_record_id)&&row.settlement_status==='paid'&&
      row.final_receivable_amount===(a.body as S['PaymentConfirm']).final_receivable_amount&&row.paid_amount===row.final_receivable_amount
  }
}
export const newSettlementControls=()=>uni.getAccountInfoSync().miniProgram.envVersion==='develop'
  && import.meta.env?.VITE_NEWPET_LOCAL_SETTLEMENT_POSTING==='true'
export const extendedMethods=['cash','wechat','alipay','other','wallet'] as const
export const extendedLabels=['现金','微信线下收款','支付宝线下收款','其他线下渠道','会员钱包余额']
export const collectionModes=['single','wallet','combo'] as const
export const collectionLabels=['单一线下收款','全额钱包扣款','两种渠道组合']
export function equalsTotal(parts:string[],total:string){
  const pennies=(s:string)=>s.replace('.','').padStart(19,'0')
  const a=pennies(parts[0]),b=pennies(parts[1]||'0.00')
  let carry=0,out=''
  for(let i=a.length-1;i>=0;i--){const n=Number(a[i])+Number(b[i])+carry;out=n%10+out;carry=Math.floor(n/10)}
  return !carry&&out===pennies(total)
}
type Wiring={
  enabled:()=>boolean,
  busy:()=>boolean,
  apply:(kind:Kind,row:S['Settlement'])=>void,
  refreshConfirmed:(target:Target,row:S['Settlement'])=>Promise<void>
}
export function settlementPosting(api:Api,wiring:Wiring){
  const mode=ref<typeof collectionModes[number]>('single'),secondMethod=ref(-1),secondAmount=ref('')
  const coupons=ref<S['Coupon'][] >([]),couponNext=ref<string|null>(null),couponOpen=ref(false),
    couponLoading=ref(false),couponLoaded=ref(false),couponError=ref('')
  const wallet=shallowRef<S['StaffWallet']|null>(null),walletLoading=ref(false),walletError=ref('')
  const confirming=ref(false),posting=ref(false),pending=shallowRef<Attempt|null>(null),receipt=ref('')
  const confirmed=shallowRef<S['Settlement']|null>(null)
  const scope=ref(''),quote=shallowRef<S['CouponLock']|null>(null),clock=ref(Date.now())
  const validQuote=computed(()=>quote.value!==null&&Date.parse(quote.value.lock_expires_at)>clock.value)
  const attempts=new Map<string,Attempt>(),quotes=new Map<string,S['CouponLock']>()
  const key=actionKey();let target:Target|null=null,seq=0,listSeq=0,walletSeq=0,timer:ReturnType<typeof setTimeout>|undefined
  const allowed=()=>wiring.enabled()&&!!staffScope(api)
  const identity=(t:Target)=>[staffScope(api),api.context.value?.staff_context?.role_key,t.orderId,t.settlementId].join(':')
  const url=(t:Target)=>'/staff/orders/'+t.orderId+'/settlements/'+t.settlementId
  function reset(){
    seq++;listSeq++;walletSeq++;target=null;scope.value='';clearTimeout(timer)
    quote.value=null;pending.value=null;posting.value=false;confirming.value=false;receipt.value='';confirmed.value=null
    coupons.value=[];couponNext.value=null;couponOpen.value=false;couponLoaded.value=false;couponError.value='';couponLoading.value=false
    wallet.value=null;walletError.value='';walletLoading.value=false
    mode.value='single';secondMethod.value=-1;secondAmount.value=''
  }
  function endSession(){
    attempts.clear();quotes.clear();reset()
  }
  function bind(t:Target){
    if(!allowed())return
    const id=identity(t)
    if(scope.value!==id){seq++;target=t;scope.value=id;pending.value=attempts.get(id)||null;setQuote(quotes.get(id)||null)}
  }
  function setQuote(value:S['CouponLock']|null){
    clearTimeout(timer);quote.value=value;clock.value=Date.now()
    if(!value)return
    const stale=Date.parse(value.lock_expires_at)-clock.value
    if(stale>0)timer=setTimeout(()=>{clock.value=Date.now()},stale+1)
  }
  function matches(row:S['Settlement']){
    const cached=quote.value
    return !!cached&&row.settlement_status==='pending'
      && cached.settlement.order_id===row.order_id&&cached.settlement.settlement_id===row.settlement_id
      && cached.settlement.order_amount_version===row.order_amount_version
      && cached.settlement.coupon_instance_id===row.coupon_instance_id
  }
  function checkOriginal(row:S['Settlement']){
    if(!quote.value||matches(row))return
    // An expired quote can temporarily disappear from GET while its old price is still
    // being restored. Only a server version change confirms the restore is complete.
    if(row.settlement_status==='pending'&&row.order_amount_version===quote.value.settlement.order_amount_version)return
    quotes.delete(scope.value);setQuote(null)
  }
  function allowOrdinary(row:S['Settlement']){
    // Unknown live tokens and known expired-but-not-yet-restored quotes must never fall
    // through to an ordinary payment or zero waiver.
    return !row.coupon_instance_id&&!quote.value
  }
  function token(row:S['Settlement']){
    return matches(row)&&quote.value&&Date.parse(quote.value.lock_expires_at)>Date.now()?quote.value.coupon_lock_token:null
  }
  async function loadCoupons(row:S['Settlement']|null,more=false){
    if(!allowed()||!target||!row||(more&&(couponLoading.value||!couponNext.value)))return
    const life=seq,n=++listSeq,id=scope.value,cursor=more?couponNext.value:null,base=url(target)
    const live=()=>target&&allowed()&&identity(target)===id&&seq===life&&n===listSeq
    couponOpen.value=true;couponLoading.value=true;couponError.value=''
    if(!more){coupons.value=[];couponNext.value=null;couponLoaded.value=false}
    try{
      const p=await api.call<S['CouponList']>(base+'/available-coupons?limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
      if(live()){coupons.value=more?[...coupons.value,...p.items]:p.items;couponNext.value=p.next_cursor;couponLoaded.value=true}
    }catch(e){if(live())couponError.value=(e as Error).message}
    finally{if(live())couponLoading.value=false}
  }
  async function loadWallet(customer:string|null|undefined){
    if(!allowed()||!target||!customer)return
    const life=seq,n=++walletSeq,id=scope.value,live=()=>target&&allowed()&&identity(target)===id&&seq===life&&n===walletSeq
    wallet.value=null;walletLoading.value=true;walletError.value=''
    try{
      const row=await api.call<S['StaffWallet']>('/staff/customers/'+customer+'/wallet')
      if(live())wallet.value=row
    }catch(e){if(live())walletError.value=(e as Error).message}
    finally{if(live())walletLoading.value=false}
  }
  async function send(attempt:Attempt,error:{value:string},fresh=false){
    if(!allowed()||!target||posting.value||confirming.value||identity(target)!==attempt.scope)return
    const life=seq,t=target,live=()=>allowed()&&seq===life&&identity(t)===attempt.scope
    posting.value=true;error.value=''
    let success:Success
    try{
      success=await api.call<Success>(attempt.path,attempt.method,attempt.body,attempt.key)
      if(!matchesReceipt(attempt,success))throw Error('结算回执与本次提交不一致。')
    }catch(e){
      if(!live())return
      if(rejectedWrite(e,fresh)){
        attempts.delete(attempt.scope);pending.value=null;error.value=e.message
      }else error.value='结果尚未确认。请核实上次操作，不要重复登记。'
      posting.value=false
      return
    }
    if(!live())return
    attempts.delete(attempt.scope);pending.value=null
    if(attempt.kind==='lock'){
      const lock=success as S['CouponLock'];quotes.set(attempt.scope,lock);setQuote(lock)
      wiring.apply('lock',lock.settlement)
      await loadCoupons(lock.settlement)
    }else{
      quotes.delete(attempt.scope);setQuote(null)
      if(attempt.kind==='release'){
        const row=success as S['Settlement'];wiring.apply('release',row);await loadCoupons(row)
      }else{
        const paid=attempt.kind==='record'?(success as S['PaymentResult']):null
        const row=paid?paid.settlement:success as S['Settlement']
        // Record/waive returned the authoritative row. A read-back is advisory and must
        // not erase this receipt, even if order or settlement detail cannot be loaded.
        confirmed.value=row
        receipt.value=paid?'已核实原收款记录 '+paid.payment_record_id:'已核实原免单记录'
        wiring.apply(attempt.kind,row)
        await wiring.refreshConfirmed(t,row)
      }
    }
    if(live())posting.value=false
  }
  async function write(kind:Kind,body:object,error:{value:string},confirmation?:{title:string,content:string}){
    if(!allowed()||!target||pending.value||posting.value||confirming.value||wiring.busy())return
    const life=seq,t=target,id=identity(t)
    if(confirmation){
      confirming.value=true;error.value=''
      try{if(!(await uni.showModal(confirmation)).confirm)return}
      catch(e){if(seq===life)error.value=(e as Error).message;return}
      finally{if(seq===life)confirming.value=false}
      if(seq!==life||!allowed()||identity(t)!==id)return
    }
    const base=url(t),suffix={lock:'coupon-lock',release:'release-coupon-lock',record:'payments',waive:'waive'}[kind]
    const a:Attempt={scope:id,base,...t,kind,path:base+'/'+suffix,method:kind==='lock'?'PUT':'POST',body,key:key([base,kind,body],true)}
    attempts.set(id,a);pending.value=a
    await send(a,error,true)
  }
  async function retry(error:{value:string}){if(pending.value)await send(pending.value,error)}
  return {mode,secondMethod,secondAmount,coupons,couponNext,couponOpen,couponLoading,couponLoaded,couponError,wallet,walletLoading,walletError,
    pending,confirming,posting,receipt,confirmed,validQuote,quote,reset,endSession,bind,token,matches,checkOriginal,allowOrdinary,loadCoupons,loadWallet,write,retry,
    boundTarget:()=>target&&allowed()&&scope.value===identity(target)?target:null}
}
export function quoteExpiry(quote:S['CouponLock']){return displayTime(quote.lock_expires_at)}
export function formatCouponTerms(t:S['CouponTerms']|null){
  if(!t)return '按原券规则使用'
  const minimum=t.minimum_spend&&t.minimum_spend!=='0.00'?'满 ¥'+t.minimum_spend+' ':''
  return minimum+(t.coupon_type==='percentage_discount'
    ? (Math.round(Number(t.discount_rate)*10000)/1000)+' 折'+(t.max_discount_amount?'（最高减 ¥'+t.max_discount_amount+'）':'')
    : '减 ¥'+t.discount_amount)
}
