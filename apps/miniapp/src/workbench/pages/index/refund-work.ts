import {computed,getCurrentScope,onScopeDispose,ref,shallowRef,watch} from 'vue'
import type {components} from '../../api-types'
import {actionKey,displayTime,rejectedWrite,type ApiError,type miniapp} from '../../../../../shared/k2'
import {isId,staffScope} from '../../../../../shared/product-sales'

type S=components['schemas']
type Api=ReturnType<typeof miniapp>
type Method=S['PaymentMethod']
type Target={kind:'order'|'recharge';parent:string;id:string}
type Op='create'|'edit'|'close'|'confirm'|'record'
type Attempt={op:Op;path:string;method:'PUT'|'POST';body:object;key:string;expectedAmount?:string}
type Receipt={id:string;amount:string;kind:'order'|'recharge';parent:string;source:string}
export const channelName:Record<Method,string>={wallet:'会员钱包',wechat:'微信',alipay:'支付宝',cash:'现金',other:'其他原渠道'}
export const unavailable='暂无法核对原记录，暂不能办理退款。请核对原订单或充值记录后再试。'
const lockHint='赠券仍被其他结算占用（含过期但尚未清理的锁）。标准退清须等原结算释放或扫尾，部分退款不因此受阻。'
const manualHint='原赠送权益曾被使用。标准退款不可办；仅本店老板可另选手工退本金，不收回赠送权益。'
const local=()=>uni.getAccountInfoSync().miniProgram.envVersion==='develop' &&
  (!import.meta.env.VITE_NEWPET_API_BASE || /^http:\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?(?:\/|$)/.test(import.meta.env.VITE_NEWPET_API_BASE))
export const refundReads=()=>local() && import.meta.env?.VITE_NEWPET_LOCAL_REFUND_READING==='true'
export const refundWrites=()=>local() && import.meta.env?.VITE_NEWPET_LOCAL_REFUND_POSTING==='true'
function positive(raw:string){
  const s=raw.trim()
  if(!/^(0|[1-9]\d{0,16})(\.\d{1,2})?$/.test(s))throw Error('请填写精确到分的正金额，不能超过两位小数。')
  const [n,p='']=s.split('.'),result=n+'.'+p.padEnd(2,'0')
  if(result==='0.00')throw Error('退款金额须大于零。')
  return result
}
// Values are canonical decimal strings. Never calculate posting splits, bonus recovery or caps on the client.
const greater=(a:string,b:string)=>a.length!==b.length?a.length>b.length:a>b
function occurred(day:string,time:string,second:string|number){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||!/^\d{2}:\d{2}$/.test(time))throw Error('请填写实际发生日期和北京时间。')
  const sec=String(second).trim()||'0';if(!/^(?:[0-5]?\d)$/.test(sec))throw Error('秒数须为 0 到 59。')
  const t=day+'T'+time+':'+sec.padStart(2,'0')+'+08:00',ms=Date.parse(t)
  if(!Number.isFinite(ms)||ms>Date.now()||displayTime(t)!==day+' '+time)throw Error('实际发生时间无效或晚于现在。')
  return t
}
const pathFor=(t:Target)=>t.kind==='order'?'/staff/orders/'+t.parent+'/settlements/'+t.id:'/staff/customers/'+t.parent+'/recharges/'+t.id
export function refundWork(api:Api){
  const target=shallowRef<Target|null>(null),a=shallowRef<S['StaffSettlementRefundSummary']|null>(null),
    b=shallowRef<S['StaffRechargeRefundSummary']|null>(null),draft=shallowRef<S['RefundDraft']|null>(null)
  const amounts=ref<Partial<Record<Method,string>>>({}),principal=ref(''),day=ref(''),time=ref(''),second=ref(''),
    reason=ref(''),manual=ref(false),error=ref(''),readError=ref(''),reading=ref(false),busy=ref(false)
  const pending=shallowRef<Attempt|null>(null),receipt=shallowRef<Receipt|null>(null)
  const owner=computed(()=>api.context.value?.staff_context?.role_key==='merchant_owner')
  const used=computed(()=>!!(b.value?.bonus_ever_used||b.value?.gift_coupon_ever_used))
  let lastActor='',epoch=0,readSeq=0,signingOut=false
  const identity=()=>{const id=staffScope(api);return id?id+':'+api.context.value?.staff_context?.role_key:''}
  const key=actionKey()
  const enabled=computed(()=>refundReads()&&!!identity()&&!signingOut)
  const writable=computed(()=>enabled.value&&refundWrites())
  const blocked=computed(()=>busy.value||reading.value||!!pending.value||!!receipt.value)
  const forms=()=>{amounts.value={};principal.value='';reason.value='';day.value='';time.value='';second.value='';manual.value=false}
  function clear(){epoch++;readSeq++;target.value=null;a.value=null;b.value=null;draft.value=null;forms();error.value='';readError.value='';reading.value=false;busy.value=false;pending.value=null;receipt.value=null}
  const actor=()=>identity()===lastActor && !!lastActor && !signingOut
  const live=(n:number,t:Target)=>epoch===n&&actor()&&target.value===t
  function watchAuth(id:string,phase:string){
    if(signingOut || ['login','rebind','phone'].includes(phase)||(!id&&api.context.value)){lastActor='';clear();return}
    if(!id){epoch++;readSeq++;busy.value=false;reading.value=false;a.value=null;b.value=null;draft.value=null;return}
    if(lastActor&&lastActor!==id)clear()
    lastActor=id
  }
  lastActor=identity()
  watch([identity,()=>api.phase.value],([id,p])=>watchAuth(id,p),{flush:'sync'})
  if(getCurrentScope())onScopeDispose(clear)
  function beginSignOut(){signingOut=true;clear()}
  function finishSignOut(){signingOut=false;lastActor=identity()}
  async function open(kind:Target['kind'],parent:string,id:string){
    if(!enabled.value||!actor()||!isId(parent)||!isId(id)||busy.value||pending.value)return
    if(target.value?.kind===kind&&target.value.parent===parent&&target.value.id===id){await refresh();return}
    clear();target.value={kind,parent,id};await refresh()
  }
  function close(){if(!busy.value&&!pending.value)clear()}
  function useDraft(row:S['RefundDraft']|null){draft.value=row;amounts.value=Object.fromEntries((row?.refund_allocations||[]).map(x=>[x.refund_method,x.refund_method_amount]))}
  async function refresh(more=false){
    const t=target.value,n=epoch
    if(!enabled.value||!actor()||!t||(more&&(!b.value?.next_cursor||reading.value)))return
    const seq=++readSeq,ok=()=>live(n,t)&&seq===readSeq,old=b.value,base=pathFor(t)
    reading.value=true;readError.value=''
    try{
      if(t.kind==='order'){
        const [sum,row]=await Promise.all([api.call<S['StaffSettlementRefundSummary']>(base+'/refund-summary'),api.call<S['CurrentRefundDraft']>(base+'/refund-requests')])
        if(!ok())return
        if(sum.order_id!==t.parent||sum.settlement_id!==t.id||(row&&(row.order_id!==t.parent||row.settlement_id!==t.id)))throw Error(unavailable)
        a.value=sum;useDraft(row)
      }else{
        const sum=await api.call<S['StaffRechargeRefundSummary']>(base+'/refund-summary?limit=20'+(more?'&cursor='+encodeURIComponent(old!.next_cursor!):''))
        if(!ok())return
        if(sum.customer_id!==t.parent||sum.recharge_id!==t.id)throw Error(unavailable)
        if(old&&old.row_version!==sum.row_version){forms();error.value='钱包版本已变化，请按最新额度重新核对。'}
        b.value=more?{...sum,refunds:[...old!.refunds,...sum.refunds]}:sum
      }
    }catch(e){if(ok()){a.value=null;b.value=null;useDraft(null);readError.value=(e as ApiError).code==='STATE_CONFLICT'?unavailable:(e as Error).message}}
    finally{if(ok())reading.value=false}
  }
  function restart(){if(!busy.value&&!reading.value&&!pending.value&&!readError.value&&(a.value||b.value)){receipt.value=null;forms();useDraft(draft.value);error.value=''}}
  async function send(attempt:Attempt,fresh=false){
    const t=target.value,n=epoch
    if(!actor()||!t||!enabled.value||pending.value!==attempt)return
    const financial=attempt.op==='confirm'||attempt.op==='record'
    busy.value=true;error.value=''
    try{
      let id='',amount=''
      if(attempt.op==='record'){
        const r=await api.call<S['RechargeRefund']>(attempt.path,attempt.method,attempt.body,attempt.key)
        if(!live(n,t))return
        const expected=attempt.body as S['RechargeRefundInput']
        if(r.recharge_id!==t.id||!isId(r.recharge_refund_id)||r.returned_principal!==expected.returned_principal||
           r.refund_mode!==expected.refund_mode||Date.parse(r.occurred_at)!==Date.parse(expected.occurred_at))throw Error('回执与原充值不一致')
        id=r.recharge_refund_id;amount=r.returned_principal
      }else if(attempt.op==='confirm'){
        const r=await api.call<S['RefundResult']>(attempt.path,attempt.method,attempt.body,attempt.key)
        if(!live(n,t))return
        if(r.settlement.order_id!==t.parent||r.settlement.settlement_id!==t.id||!isId(r.refund_record_id)||
           !attempt.expectedAmount||r.refund_requested_amount!==attempt.expectedAmount)throw Error('回执与原结算不一致')
        id=r.refund_record_id;amount=r.refund_requested_amount
      }else if(attempt.op==='close'){
        const r=await api.call<S['Ack']>(attempt.path,attempt.method,attempt.body,attempt.key)
        if(r?.acknowledged!==true)throw Error('未确认关闭原退款草稿')
      }else{
        const r=await api.call<S['RefundDraft']>(attempt.path,attempt.method,attempt.body,attempt.key)
        const expected=(attempt.body as S['RefundDraftCreate']).refund_allocations
        if(r?.order_id!==t.parent||r.settlement_id!==t.id||!isId(r.refund_request_id)||!isId(r.refund_request_version)||
           (attempt.op==='edit'&&!attempt.path.endsWith('/'+r.refund_request_id))||
           r.refund_allocations.length!==expected.length||!expected.every(x=>r.refund_allocations.some(y=>
             x.refund_method===y.refund_method&&x.refund_method_amount===y.refund_method_amount)))
          throw Error('未确认原退款草稿')
      }
      if(!live(n,t))return
      pending.value=null
      if(financial){receipt.value={id,amount,kind:t.kind,parent:t.parent,source:t.id};forms()}
      await refresh() // Never conflate readback failure with the write receipt.
    }catch(e){
      if(!live(n,t))return
      if(!rejectedWrite(e,fresh)){
        error.value='未能取得确定回执，请核实上次提交。不要重新登记或重复在线下退款。'
      }else{
        const p=e
        pending.value=null
        if(p.code==='VERSION_CONFLICT'){forms();await refresh();if(!live(n,t))return;error.value='原单或钱包版本已变化，请重新核对后再提交。'}
        else if(p.code==='STATE_CONFLICT'){await refresh();if(!live(n,t))return;error.value=t.kind==='recharge'&&b.value?.final_refund_blocked_by_coupon_lock?lockHint:unavailable}
        else if(p.code==='RECHARGE_REFUND_OWNER_MANUAL_REQUIRED'){await refresh();if(!live(n,t))return;manual.value=false;error.value=manualHint}
        else error.value=({OWNER_REQUIRED_FOR_RECHARGE_REFUND:'仅本店老板可办理手工退本金。',RECHARGE_REFUND_MODE_INELIGIBLE:'原权益未曾使用，不能选老板手工模式。'} as Record<string,string>)[p.code]||p.message
      }
    }finally{if(live(n,t))busy.value=false}
  }
  async function act(op:Op){
    const t=target.value,n=epoch
    if(!actor()||!t||!writable.value||blocked.value||readError.value)return
    busy.value=true;error.value=''
    try{
      const base=pathFor(t),s=a.value,r=b.value,d=draft.value
      let body:object,suffix='',prompt='',title=''
      const reasonTime=()=>{const text=reason.value.trim();if(!text||text.length>255)throw Error('请填写 1 至 255 字的实际退款原因。');return {text,timestamp:occurred(day.value,time.value,second.value)}}
      if(op==='record' && t.kind==='recharge'&&r){
        const value=positive(principal.value);if(greater(value,r.max_refundable_principal))throw Error('金额超过本笔可退本金。')
        if(used.value&&!manual.value)throw Error(manualHint)
        if(manual.value&&(!owner.value||!used.value))throw Error('此账号或原充值不符合老板手工条件。')
        if(!manual.value&&value===r.recharge_remaining_principal&&r.final_refund_blocked_by_coupon_lock)throw Error(lockHint)
        const {text,timestamp}=reasonTime()
        body={row_version:r.row_version,returned_principal:value,wallet_change_reason:text,occurred_at:timestamp,refund_mode:manual.value?'owner_manual':'standard'} satisfies S['RechargeRefundInput']
        suffix='/refunds';title=manual.value?'确认老板手工退本金':'确认原充值退款'
        prompt='原充值 '+t.id+'，退本金 ¥'+value+'。'+(manual.value?'本次不收回赠送余额和赠券。':'赠送权益由系统按原充值事实处理。')+'请核实原路实际退款；系统只登记，不会代为打款。'
      }else if(op!=='record' && t.kind==='order'&&s){
        if(op!=='create'&&!d||op==='create'&&d)return
        const version={order_amount_version:s.order_amount_version,...(d?{refund_request_version:d.refund_request_version}:{})}
        suffix='/refund-requests'+(d?'/'+d.refund_request_id:'')
        if(op==='create'||op==='edit'){
          const lines=s.channels.filter(c=>(amounts.value[c.payment_method]||'').trim()).map(c=>{
            const v=positive(amounts.value[c.payment_method]!);if(greater(v,c.remaining_refundable_amount))throw Error(channelName[c.payment_method]+'退款超过本批本渠道余额。')
            return {refund_method:c.payment_method,refund_method_amount:v}
          })
          if(!lines.length)throw Error('请填写至少一个原实付渠道的退款金额。')
          body={...version,refund_allocations:lines}
        }else if(op==='close'){body=version;suffix+='/close';title='关闭退款草稿';prompt='仅关闭本批草稿，不登记退款，也不改变已收金额。'}
        else{
          if(!d||!d.refund_allocations.length)throw Error('请重新读取原草稿。')
          const {text,timestamp}=reasonTime()
          if(d.refund_allocations.some(l=>!s.channels.some(c=>c.payment_method===l.refund_method&&!greater(l.refund_method_amount,c.remaining_refundable_amount))))throw Error('草稿超过当前原渠道可退金额，请先修改草稿。')
          const edited=s.channels.some(c=>{const input=(amounts.value[c.payment_method]||'').trim(),saved=d.refund_allocations.find(l=>l.refund_method===c.payment_method);return (input?positive(input):'')!==(saved?.refund_method_amount||'')})
          if(edited)throw Error('请先保存修改后的草稿，再确认退款。')
          body={...version,refund_reason:text,refunded_at:timestamp};suffix+='/confirm';title='确认原单原路退款'
          prompt='订单 '+t.parent+' / 批次 '+t.id+'：'+d.refund_allocations.map(l=>channelName[l.refund_method]+' ¥'+l.refund_method_amount).join('，')+'。钱包退回原账户；线下款须已核实原渠道实退，本系统不代为打款。'
        }
      }else return
      if(prompt&&!(await uni.showModal({title,content:prompt})).confirm)return
      if(!live(n,t)||!writable.value||s!==a.value||r!==b.value||d!==draft.value||readError.value)return
      const attempt:Attempt={op,path:base+suffix,method:op==='edit'?'PUT':'POST',body,key:key([base,suffix,body],true),
        expectedAmount:op==='confirm'?d?.refund_requested_amount:undefined}
      pending.value=attempt
      await send(attempt,true)
    }catch(e){if(live(n,t))error.value=(e as Error).message}finally{if(live(n,t))busy.value=false}
  }
  async function retry(){if(!busy.value&&pending.value)await send(pending.value)}
  return {enabled,writable,target,a,b,draft,pending,receipt,amounts,principal,day,time,second,reason,manual,owner,used,reading,busy,blocked,error,readError,open,close,refresh,act,retry,restart,beginSignOut,finishSignOut,lockHint,manualHint}
}
