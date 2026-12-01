import {ref} from 'vue'
import type {components} from '../../api-types'
import {actionKey,displayTime,miniapp} from '../../../../shared/k2'

type S=components['schemas']
export const methods=['cash','wechat','alipay','other'] as const
export const methodLabels=['现金','微信线下收款','支付宝线下收款','其他线下渠道']

export function settlementWork(api:ReturnType<typeof miniapp>){
  const order=ref<S['StaffOrder']|null>(null), current=ref<S['Settlement']|null>(null)
  const day=ref(''), time=ref(''), amount=ref(''), method=ref(-1), busy=ref(false), error=ref('')
  const key=actionKey()
  let generation=0
  function reset(){
    generation++;order.value=null;current.value=null;busy.value=false;error.value=''
    day.value='';time.value='';amount.value='';method.value=-1
  }
  async function open(id:string){
    reset()
    const seq=generation
    busy.value=true
    try{
      const row=await api.call<S['StaffOrder']>('/staff/orders/'+id)
      const target=row.settlements.find(s=>s.settlement_scope==='whole_order')
      if(!target)throw new Error('此订单没有整单结算记录。')
      const settlement=await api.call<S['Settlement']>('/staff/orders/'+id+'/settlements/'+target.settlement_id)
      if(seq!==generation)return
      order.value=row;current.value=settlement;amount.value=settlement.final_receivable_amount ?? ''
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
    if(!/^(0|[1-9][0-9]{0,16})(\.[0-9]{1,2})?$/.test(amount.value)){error.value='请填写实际收到的金额，最多两位小数。';return}
    const [yuan,cents='']=amount.value.split('.')
    const received=yuan+'.'+cents.padEnd(2,'0')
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
    await open(original.order.order_id)
    if(generation===previous+1 && failure && current.value?.settlement_status!=='paid'){
      if(current.value?.settlement_status==='pending'){
        day.value=draft.day;time.value=draft.time;method.value=draft.method;amount.value=draft.amount
      }
      error.value=[failure,error.value].filter(Boolean).join(' ')
    }
  }
  return {order,current,day,time,amount,method,busy,error,reset,open,record}
}
