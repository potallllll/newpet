import {computed,getCurrentScope,onScopeDispose,ref,watch} from 'vue'
import type {components} from '../../api-types'
import {isId,staffScope} from '../../../../../shared/product-sales'
import {actionKey,displayTime,miniapp} from '../../../../../shared/k2'
import {equalsTotal,extendedMethods,matchesReceipt,newSettlementControls,settlementPosting} from './settlement-posting'

type S=components['schemas']
export const methods=['cash','wechat','alipay','other'] as const
export const methodLabels=['现金','微信线下收款','支付宝线下收款','其他线下渠道']
export function moneyValue(input:string){
  if(!/^(0|[1-9][0-9]{0,16})(\.[0-9]{1,2})?$/.test(input))return null
  const [yuan,cents='']=input.split('.')
  return yuan+'.'+cents.padEnd(2,'0')
}

export function settlementWork(api:ReturnType<typeof miniapp>,enhanced=newSettlementControls){
  const order=ref<S['StaffOrder']|null>(null), current=ref<S['Settlement']|null>(null)
  const day=ref(''), time=ref(''), amount=ref(''), method=ref(-1), busy=ref(false), error=ref('')
  const finalAmount=ref(''),reason=ref(''),contactNote=ref(''),contactDay=ref(''),contactTime=ref('')
  const key=actionKey(),changeKey=actionKey()
  let generation=0
  const waiverReason=ref(''),waiveKey=actionKey()
  let signingOut=false
  const authority=()=>{const actor=staffScope(api);return actor?actor+':'+api.context.value?.staff_context?.role_key:''}
  const canAccess=()=>!!authority()&&!signingOut
  const posting=settlementPosting(api,{enabled:()=>canAccess()&&enhanced(),busy:()=>busy.value,
    apply:(_kind,row)=>applySettlement(row),refreshConfirmed:(t,row)=>readConfirmed(t.orderId,t.settlementId,row)})
  const paymentBusy=computed(()=>busy.value||posting.posting.value||posting.confirming.value)
  const blocked=computed(()=>paymentBusy.value||!!posting.pending.value)
  const quoted=computed(()=>{const row=current.value;return !!row&&posting.validQuote.value&&posting.matches(row)})
  const couponBlocked=computed(()=>{const row=current.value;return !!row&&(!posting.allowOrdinary(row)&&!quoted.value)})
  const extended=computed(enhanced)
  function applySettlement(row:S['Settlement']){
    if(order.value?.order.order_id===row.order_id)order.value={...order.value,order_amount_version:row.order_amount_version,
      settlements:order.value.settlements.map(s=>s.settlement_id===row.settlement_id?row:s)}
    current.value=row;amount.value=row.final_receivable_amount??'';finalAmount.value=amount.value
    posting.mode.value='single';method.value=-1;posting.secondMethod.value=-1;posting.secondAmount.value=''
  }
  function reset(){
    generation++;posting.reset();order.value=null;current.value=null;busy.value=false;error.value=''
    day.value='';time.value='';amount.value='';method.value=-1
    finalAmount.value='';reason.value='';waiverReason.value='';contactNote.value='';contactDay.value='';contactTime.value=''
  }
  function endAuthScope(){posting.endSession();reset()}
  function beginSignOut(){signingOut=true;endAuthScope()}
  function finishSignOut(){signingOut=false}
  let lastAuthority=authority()
  watch([authority,()=>api.phase.value],([actual,phase])=>{
    if(phase==='login'||phase==='phone'||phase==='rebind'){
      lastAuthority='';endAuthScope();return
    }
    if(!actual&&api.context.value){
      // A verified context without staff membership is an actual scope exit.
      lastAuthority='';endAuthScope();return
    }
    if(!actual){
      // A normal onShow/session refresh briefly removes context. Invalidate all writes
      // and reads in flight, but retain same-session attempts until auth is resolved.
      reset();return
    }
    if(lastAuthority&&lastAuthority!==actual)endAuthScope()
    lastAuthority=actual
  },{flush:'sync'})
  if(getCurrentScope())onScopeDispose(endAuthScope)
  function originalStore(row:S['StaffOrder'],id:string){
    return isId(id)&&row?.order?.order_id===id&&row.order.store_id===api.context.value?.staff_context?.store_id
  }
  async function open(id:string,settlementId?:string,sourceCurrent?:()=>boolean){
    reset()
    if(!canAccess() || (sourceCurrent && !sourceCurrent()))return
    if(settlementId)posting.bind({orderId:id,settlementId})
    const seq=generation
    busy.value=true
    try{
      const row=await api.call<S['StaffOrder']>('/staff/orders/'+id)
      if(seq!==generation || (sourceCurrent && !sourceCurrent()))return
      if(!originalStore(row,id))throw Error('订单或门店不一致，请重新打开原单。')
      const target=row.settlements.find(s=>settlementId?s.settlement_id===settlementId:s.settlement_scope==='whole_order')
      if(!target){
        if(!settlementId && row.order.order_type==='boarding'){if(seq===generation)order.value=row;return}
        throw new Error('此订单没有对应的结算记录。')
      }
      if(!isId(target.settlement_id)||target.order_id!==id)throw Error('批次与原单不一致，请重新打开原单。')
      posting.bind({orderId:id,settlementId:target.settlement_id})
      const settlement=await api.call<S['Settlement']>('/staff/orders/'+id+'/settlements/'+target.settlement_id)
      if(seq!==generation || (sourceCurrent && !sourceCurrent()))return
      if(settlement?.order_id!==id||settlement.settlement_id!==target.settlement_id)throw Error('结算详情与原批次不一致，请重新打开原单。')
      order.value=row;applySettlement(settlement);posting.checkOriginal(settlement)
      const local=displayTime(new Date().toISOString())
      day.value=local.slice(0,10);time.value=local.slice(11,16)
    }catch(e){if(seq===generation&&(!sourceCurrent||sourceCurrent()))error.value=(e as Error).message}
    finally{if(seq===generation)busy.value=false}
  }
  // The standard offline cashier receives the same authoritative settlement
  // as the optional local wallet workflow. The order read may fail independently.
  async function keepStandardReceipt(row:S['Settlement'],label:string){
    posting.confirmed.value=row;posting.receipt.value=label
    order.value=null;applySettlement(row)
    await readConfirmed(row.order_id,row.settlement_id,row)
  }
  function validPaymentTime(when:string){
    return !!day.value&&!!time.value&&Number.isFinite(Date.parse(when))&&Date.parse(when)<=Date.now()&&displayTime(when)===day.value+' '+time.value
  }
  async function record(){
    if(enhanced())return recordEnhanced()
    const settlement=current.value,original=order.value
    if(!settlement || !original || busy.value || settlement.settlement_status!=='pending')return
    if(settlement.coupon_instance_id){error.value='本批已锁券，不能绕过券锁收款。';return}
    const expected=settlement.final_receivable_amount
    if(!methods[method.value]){error.value='请选择实际收款渠道。';return}
    const received=moneyValue(amount.value)
    if(!received){error.value='请填写实际收到的金额，最多两位小数。';return}
    if(received==='0.00' || received!==expected){error.value='实收合计与应收不一致，请核对原单。';return}
    const when=day.value+'T'+time.value+':00+08:00'
    if(!expected||!validPaymentTime(when)){error.value='请核对应收及实际收款时间。';return}
    const draft={day:day.value,time:time.value,method:method.value,amount:amount.value}
    const previous=generation
    busy.value=true;error.value=''
    const path='/staff/orders/'+original.order.order_id+'/settlements/'+settlement.settlement_id
    const body={order_amount_version:settlement.order_amount_version,final_receivable_amount:expected,
      payment_splits:[{payment_method:methods[method.value],payment_amount:received}],
      payment_occurred_at:when}
    const identity=[staffScope(api),path,body]
    let failure=''
    try{
      const paid=await api.call<S['PaymentResult']>(path+'/payments','POST',body,key(identity))
      if(previous!==generation)return
      if(!matchesReceipt({kind:'record',orderId:original.order.order_id,settlementId:settlement.settlement_id,body},paid))throw Error('收款回执不一致，请核对原单。')
      key(identity,true)
      return keepStandardReceipt(paid.settlement,'已核实原收款记录 '+paid.payment_record_id)
    }catch(e){failure=(e as Error).message}
    if(previous!==generation)return
    // A lost POST response may have committed. Show the original settlement before another attempt.
    await open(original.order.order_id,settlement.settlement_id)
    if(generation===previous+1 && failure && current.value?.settlement_status!=='paid'){
      if(current.value?.settlement_status==='pending'){
        day.value=draft.day;time.value=draft.time;method.value=draft.method;amount.value=draft.amount
      }
      error.value=[failure,error.value].filter(Boolean).join(' ')
    }
  }
  async function waive(){
    if(enhanced())return waiveEnhanced()
    const row=current.value,original=order.value
    if(!row||!original||busy.value||row.settlement_status!=='pending')return
    const explanation=waiverReason.value.trim()
    if(!explanation||[...explanation].length>255){error.value='请填写免单原因（最多 255 字）。';return}
    if(row.final_receivable_amount!=='0.00'){error.value='请先把最终应收调整为 0，再确认免单。';return}
    if(row.coupon_instance_id){error.value='本批已锁券，不能绕过券锁免单。';return}
    const seq=generation,path='/staff/orders/'+row.order_id+'/settlements/'+row.settlement_id+'/waive'
    const body:S['WaiveConfirm']={order_amount_version:row.order_amount_version,waiver_reason:explanation}
    const identity=[staffScope(api),path,body]
    busy.value=true;error.value=''
    let failure=''
    try{
      const waived=await api.call<S['Settlement']>(path,'POST',body,waiveKey(identity))
      if(seq!==generation)return
      if(!matchesReceipt({kind:'waive',orderId:row.order_id,settlementId:row.settlement_id,body},waived))throw Error('免单回执不一致，请核对原单。')
      waiveKey(identity,true)
      return keepStandardReceipt(waived,'已核实原免单记录')
    }catch(e){failure=(e as Error).message}
    if(seq!==generation)return
    // If the acknowledgement was lost, inspect the same settlement before allowing any retry.
    await open(row.order_id,row.settlement_id)
    if(seq+1===generation && failure && current.value?.settlement_status!=='waived'){
      if(current.value?.settlement_status==='pending')waiverReason.value=explanation
      error.value=[failure,error.value].filter(Boolean).join(' ')
    }
  }
  async function change(action:'receivable'|'hold'|'release-hold'|'hold-contact'){
    const row=current.value
    if(!row || blocked.value || row.settlement_status!=='pending')return
    if(enhanced()&&(!posting.allowOrdinary(row)&&!row.coupon_instance_id)){
      error.value='优惠券锁定状态待刷新，暂不能改动本批。';return
    }
    const path='/staff/orders/'+row.order_id+'/settlements/'+row.settlement_id+'/'+action
    const body:Record<string,unknown>={order_amount_version:row.order_amount_version}
    if(action==='receivable'){
      if(row.coupon_instance_id){error.value='本批已锁券，不能更改应收。';return}
      const final=moneyValue(finalAmount.value)
      if(!final){error.value='请填写新的应收金额，最多两位小数。';return}
      body.final_receivable_amount=final
      body.manual_adjustment_reason=reason.value.trim() || null
    }else if(action==='hold-contact'){
      if(!contactNote.value.trim() && !contactDay.value && !contactTime.value){error.value='请填写联系时间或沟通备注。';return}
      if(!contactDay.value!==!contactTime.value){error.value='请同时填写联系日期和时间。';return}
      if(contactDay.value)body.order_collection_contacted_at=contactDay.value+'T'+contactTime.value+':00+08:00'
      if(contactNote.value.trim())body.order_collection_note=contactNote.value.trim()
    }else body.audit_reason=reason.value.trim() || null
    const seq=generation
    busy.value=true;error.value=''
    try{
      await api.call<S['Settlement']>(path,action==='receivable'?'PATCH':'POST',body,changeKey([path,body]))
      changeKey([path,body],true)
      if(seq===generation)await open(row.order_id,row.settlement_id)
    }catch(e){if(seq===generation)error.value=(e as Error).message}
    finally{if(seq===generation)busy.value=false}
  }
  const pendingOrder=()=>{const row=current.value;return row?.settlement_status==='pending'?row:null}
  const staffMember=()=>order.value?.customer_id||null
  async function listCoupons(more=false){if(!blocked.value&&staffMember())await posting.loadCoupons(pendingOrder(),more)}
  async function selectCoupon(id:string){
    const row=pendingOrder()
    if(!row||blocked.value||couponBlocked.value||!staffMember()||!posting.coupons.value.some(c=>c.coupon_instance_id===id))return
    await posting.write('lock',{order_amount_version:row.order_amount_version,coupon_instance_id:id},error)
  }
  async function releaseCoupon(){
    const row=pendingOrder(),token=row&&posting.token(row)
    if(!row||!token||blocked.value)return
    await posting.write('release',{order_amount_version:row.order_amount_version,coupon_lock_token:token},error)
  }
  function setMode(mode:typeof posting.mode.value){
    if(!mode||blocked.value||(mode==='wallet'&&!staffMember()))return
    posting.mode.value=mode;method.value=-1;posting.secondMethod.value=-1;posting.secondAmount.value=''
    amount.value=mode==='combo'?'':(current.value?.final_receivable_amount??'')
    if(mode!=='single'&&staffMember())void posting.loadWallet(staffMember())
  }
  async function recordEnhanced(){
    const row=pendingOrder(),type=posting.mode.value,expected=row?.final_receivable_amount
    if(!row||blocked.value||!expected||expected==='0.00')return
    const coupon=posting.token(row)
    if(!coupon&&!posting.allowOrdinary(row)){error.value='本批券锁定状态已变，请刷新原单。';return}
    const chosen=type==='wallet'?['wallet']:[
      (type==='single'?methods:extendedMethods)[method.value],
      ...(type==='combo'?[extendedMethods[posting.secondMethod.value]]:[])]
    if(chosen.some(m=>!m)){error.value='请选择实际收款渠道。';return}
    if(chosen.length===2&&chosen[0]===chosen[1]){error.value='两种收款渠道不能重复。';return}
    if(chosen.includes('wallet')&&!staffMember()){error.value='本单未关联会员，不能使用钱包。';return}
    const parts=type==='wallet'?[expected]:[moneyValue(amount.value),...(type==='combo'?[moneyValue(posting.secondAmount.value)]:[])]
    if(parts.some(p=>!p||p==='0.00')){error.value='每种渠道须填写大于零的实收金额，最多两位小数。';return}
    if(!equalsTotal(parts as string[],expected)){error.value='实收合计与应收不一致，请核对原单。';return}
    const when=chosen.every(m=>m==='wallet')?null:day.value+'T'+time.value+':00+08:00'
    if(when&&!validPaymentTime(when)){
      error.value='请填写真实收款时间，不可晚于现在。';return
    }
    const body:S['PaymentConfirm']={order_amount_version:row.order_amount_version,final_receivable_amount:expected,
      payment_splits:chosen.map((m,i)=>({payment_method:m as S['Tender']['payment_method'],payment_amount:parts[i]!})),
      ...(when?{payment_occurred_at:when}:{}),...(coupon?{coupon_lock_token:coupon}:{})}
    const label=body.payment_splits.map(s=>(s.payment_method==='wallet'?'钱包实扣':methodLabels[methods.indexOf(s.payment_method)])+' ¥'+s.payment_amount).join('；')
    await posting.write('record',body,error,{title:'确认本次收款',content:label+'。线下渠道请先确认款项已实际收到。'})
  }
  async function waiveEnhanced(){
    const row=pendingOrder(),explanation=waiverReason.value.trim()
    if(!row||blocked.value)return
    if(!explanation||[...explanation].length>255){error.value='请填写免单原因（最多 255 字）。';return}
    if(row.final_receivable_amount!=='0.00'){error.value='只有最终应收为 0 才可免单。';return}
    const coupon=posting.token(row)
    if(!coupon&&!posting.allowOrdinary(row)){error.value='本批券锁定状态已变，请刷新原单。';return}
    const body:S['WaiveConfirm']={order_amount_version:row.order_amount_version,waiver_reason:explanation,...(coupon?{coupon_lock_token:coupon}:{})}
    await posting.write('waive',body,error,{title:'确认免单',content:coupon?'应收为 0，确认免单将核销已选优惠券，不登记付款。':'应收为 0，确认免单不登记付款。'})
  }
  async function readConfirmed(orderId:string,settlementId:string,confirmed:S['Settlement']){
    const target=posting.boundTarget()
    if(!canAccess()||posting.confirmed.value!==confirmed)return
    if(enhanced()?(!target||target.orderId!==orderId||target.settlementId!==settlementId)
      :(current.value?.order_id!==orderId||current.value?.settlement_id!==settlementId))return
    const seq=generation,scope=authority()
    const live=()=>seq===generation&&canAccess()&&authority()===scope
      && posting.confirmed.value===confirmed
    busy.value=true;error.value=''
    try{
      const orderDetail=await api.call<S['StaffOrder']>('/staff/orders/'+orderId)
      if(!live())return
      const row=await api.call<S['Settlement']>('/staff/orders/'+orderId+'/settlements/'+settlementId)
      if(!live())return
      if(!originalStore(orderDetail,orderId)||!orderDetail.settlements.some(s=>s.order_id===orderId&&s.settlement_id===settlementId)
          ||row.order_id!==orderId||row.settlement_id!==settlementId
          ||row.settlement_status!==confirmed.settlement_status){
        error.value='结算回执已确认，原单详情尚未同步，请再刷新。';return
      }
      order.value=orderDetail;applySettlement(row)
    }catch(e){if(live())error.value='结算回执已确认，原单详情读取失败。'+(e as Error).message}
    finally{if(live())busy.value=false}
  }
  async function refreshOriginal(){
    if(paymentBusy.value)return
    const confirmed=posting.confirmed.value
    if(confirmed){await readConfirmed(confirmed.order_id,confirmed.settlement_id,confirmed);return}
    const row=current.value,a=posting.pending.value||posting.boundTarget()
    if(row)await open(row.order_id,row.settlement_id)
    else if(a)await open(a.orderId,a.settlementId)
  }
  return {order,current,day,time,amount,method,busy:paymentBusy,error,finalAmount,reason,contactDay,contactTime,contactNote,waiverReason,
    reset,beginSignOut,finishSignOut,open,record,waive,change,posting,extended,quoted,couponBlocked,blocked,setMode,listCoupons,selectCoupon,releaseCoupon,
    refreshOriginal,retry:()=>posting.retry(error),loadWallet:()=>posting.loadWallet(staffMember())}
}
