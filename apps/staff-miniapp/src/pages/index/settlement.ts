import {ref,watch} from 'vue'
import type {components} from '../../api-types'
import {staffScope} from '../../../../shared/product-sales'
import {actionKey,displayTime,miniapp} from '../../../../shared/k2'

type S=components['schemas']
export const methods=['cash','wechat','alipay','other'] as const
export const methodLabels=['现金','微信线下收款','支付宝线下收款','其他线下渠道']
export function moneyValue(input:string){
  if(!/^(0|[1-9][0-9]{0,16})(\.[0-9]{1,2})?$/.test(input))return null
  const [yuan,cents='']=input.split('.')
  return yuan+'.'+cents.padEnd(2,'0')
}

export function settlementWork(api:ReturnType<typeof miniapp>){
  const order=ref<S['StaffOrder']|null>(null), current=ref<S['Settlement']|null>(null)
  const day=ref(''), time=ref(''), amount=ref(''), method=ref(-1), busy=ref(false), error=ref('')
  const finalAmount=ref(''),reason=ref(''),contactNote=ref(''),contactDay=ref(''),contactTime=ref('')
  const key=actionKey(),changeKey=actionKey()
  let generation=0
  const waiverReason=ref(''),waiveKey=actionKey()
  function reset(){
    generation++;order.value=null;current.value=null;busy.value=false;error.value=''
    day.value='';time.value='';amount.value='';method.value=-1
    finalAmount.value='';reason.value='';waiverReason.value='';contactNote.value='';contactDay.value='';contactTime.value=''
  }
  watch(()=>staffScope(api),reset,{flush:'sync'})
  async function open(id:string,settlementId?:string){
    reset()
    if(!staffScope(api))return
    const seq=generation
    busy.value=true
    try{
      const row=await api.call<S['StaffOrder']>('/staff/orders/'+id)
      if(seq!==generation)return
      const target=row.settlements.find(s=>settlementId?s.settlement_id===settlementId:s.settlement_scope==='whole_order')
      if(!target){
        if(!settlementId && row.order.order_type==='boarding'){if(seq===generation)order.value=row;return}
        throw new Error('此订单没有对应的结算记录。')
      }
      const settlement=await api.call<S['Settlement']>('/staff/orders/'+id+'/settlements/'+target.settlement_id)
      if(seq!==generation)return
      order.value=row;current.value=settlement;amount.value=settlement.final_receivable_amount ?? ''
      finalAmount.value=amount.value
      const local=displayTime(new Date().toISOString())
      day.value=local.slice(0,10);time.value=local.slice(11,16)
    }catch(e){if(seq===generation)error.value=(e as Error).message}
    finally{if(seq===generation)busy.value=false}
  }
  async function record(){
    const settlement=current.value,original=order.value
    if(!settlement || !original || busy.value || settlement.settlement_status!=='pending')return
    const expected=settlement.final_receivable_amount
    if(!methods[method.value]){error.value='请选择实际收款渠道。';return}
    const received=moneyValue(amount.value)
    if(!received){error.value='请填写实际收到的金额，最多两位小数。';return}
    if(received==='0.00' || received!==expected){error.value='实收合计与应收不一致，请核对原单。';return}
    if(!expected || !day.value || !time.value){error.value='请核对应收及实际收款时间。';return}
    const draft={day:day.value,time:time.value,method:method.value,amount:amount.value}
    const previous=generation
    busy.value=true;error.value=''
    const path='/staff/orders/'+original.order.order_id+'/settlements/'+settlement.settlement_id
    const body={order_amount_version:settlement.order_amount_version,final_receivable_amount:expected,
      payment_splits:[{payment_method:methods[method.value],payment_amount:received}],
      payment_occurred_at:day.value+'T'+time.value+':00+08:00'}
    const identity=[path,body]
    let failure=''
    try{
      await api.call<S['PaymentResult']>(path+'/payments','POST',body,key(identity))
      key(identity,true)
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
      await api.call<S['Settlement']>(path,'POST',body,waiveKey(identity))
      if(seq===generation)waiveKey(identity,true)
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
    if(!row || busy.value || row.settlement_status!=='pending')return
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
  return {order,current,day,time,amount,method,busy,error,finalAmount,reason,contactDay,contactTime,contactNote,waiverReason,reset,open,record,waive,change}
}
