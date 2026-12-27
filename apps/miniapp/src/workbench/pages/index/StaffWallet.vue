<template>
  <view class="card np-widget np-card">
    <view class="wallet-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-wallet"/></view>{{customer?.name || '订单与收银'}} · 充值记录</view>
    <button class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="emit('close')">返回</button>
    <template v-if="customer">
      <view v-if="wallet">可用 ¥{{wallet.available_balance}} · 本金 ¥{{wallet.principal_balance}} · 赠送 ¥{{wallet.bonus_balance}} · 券 {{wallet.available_coupon_count}} 张</view>
      <text aria-live="polite" v-if="walletError" class="notice np-feedback">{{walletError}}</text>
      <button class="secondary np-action np-secondary" :disabled="busy||walletBusy" @click="refresh()">刷新钱包</button>
      <view v-if="writable&&wallet" class="wallet-row">
        <view>登记已线下收款 · 不在小程序收钱</view>
        <input aria-label="实收本金" class="np-field" v-model="principal" type="digit" :disabled="busy||!!pending" placeholder="实收本金"/>
        <input aria-label="赠送余额（选填）" class="np-field" v-model="bonus" type="digit" :disabled="busy||!!pending" placeholder="赠送余额（选填）"/>
        <input aria-label="赠送余额或优惠券时须填写备注" class="np-field" v-model="note" maxlength="255" :disabled="busy||!!pending" placeholder="赠送余额或优惠券时须填写备注"/>
        <picker class="np-field np-picker" :range="paymentLabels" :value="method" :disabled="busy||!!pending" @change="method=Number($event.detail.value)">实收渠道：{{paymentLabels[method]}}</picker>
        <picker class="np-field np-picker" mode="date" :value="happenedDay" :disabled="busy||!!pending" @change="happenedDay=$event.detail.value">实际收款日期：{{happenedDay}}</picker>
        <picker class="np-field np-picker" mode="time" :value="happenedTime" :disabled="busy||!!pending" @change="happenedTime=$event.detail.value">实际收款时间：{{happenedTime}}</picker>
        <CouponPicker v-model="bonusItems" :api="api" :store="store" :disabled="busy||!!pending"/>
        <button class="np-action np-primary" :disabled="busy||!!pending" @click="submit()">确认登记</button>
      </view>
      <text v-else-if="!writable">充值登记暂未对真实门店开放。</text>
      <button class="np-action np-primary" v-if="writable&&pending" :disabled="busy" @click="retry()">核实上次提交</button>
    </template>
    <view v-if="result">已记账 · 原充值单 {{result.recharge_id}} · 实收 ¥{{result.recharge_paid_amount}}</view>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <view class="wallet-row">
      <input aria-label="本店顾客联系手机号" class="np-field" v-model="mobile" placeholder="本店顾客联系手机号" maxlength="24"/>
      <picker class="np-field np-picker" :range="periodNames" :value="period" @change="setPeriod(Number($event.detail.value))">日期：{{periodNames[period]}}</picker>
      <template v-if="period===3">
        <picker class="np-field np-picker" mode="date" :value="from" @change="from=$event.detail.value">从 {{from}}</picker>
        <picker class="np-field np-picker" mode="date" :value="to" @change="to=$event.detail.value">到 {{to}}</picker>
      </template>
      <button class="secondary np-action np-secondary" :disabled="listBusy||busy||!!pending" @click="search()">查询充值记录</button>
    </view>
    <text aria-live="polite" v-if="listError" class="notice np-feedback">{{listError}}</text>
    <text class="np-empty" v-if="loaded&&!rows.length">暂无符合条件的充值记录</text>
    <button v-for="r in rows" :key="r.recharge_id" class="secondary np-action np-secondary" @click="detail=r">
      {{displayTime(r.created_at)}} · {{names[r.customer_id]||'顾客 #'+r.customer_id}} · 实收 ¥{{r.recharge_paid_amount}}
      <view>赠送 ¥{{r.recharge_bonus_amount}} · 赠券 {{couponCount(r)}} 张</view>
    </button>
    <button v-if="next" class="secondary np-action np-secondary" :disabled="listBusy||busy||!!pending" @click="search(true)">更多记录</button>
    <view v-if="detail" class="wallet-row">
      <view>原充值 {{detail.recharge_id}} · 只读</view>
      <view>实际收款 {{displayTime(detail.occurred_at)}} · 录入 {{displayTime(detail.created_at)}}</view>
      <view>实收 ¥{{detail.recharge_paid_amount}} · 赠送 ¥{{detail.recharge_bonus_amount}} · 赠券 {{couponCount(detail)}} 张</view>
      <view v-if="detail.wallet_note">备注：{{detail.wallet_note}}</view>
      <button v-if="refundReadable" class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="openRefund(detail)">核对这笔原充值的退款</button>
      <button class="secondary np-action np-secondary" @click="detail=null">关闭详情</button>
    </view>
    <view class="muted np-note">经办人、历史支付渠道及当时余额目前不在记录接口中提供。</view>
  </view>
</template>
<script setup lang="ts">
import {ref,unref,onMounted,onBeforeUnmount} from 'vue'
import {isId} from '../../../../../shared/product-sales'
import {actionKey,type ApiError,displayTime,rejectedWrite} from '../../../../../shared/k2'
import type {miniapp} from '../../../../../shared/k2'
import {checkLines} from './coupon-tools'
import CouponPicker from './CouponPicker.vue'
import type {components} from '../../../../../../contracts/generated/openapi'
type S=components['schemas']
type Attempt={body:S['RechargeInput'],key:string,scope:string,customer:string}
const props=defineProps<{api:ReturnType<typeof miniapp>,customer:{id:string,name:string}|null,store:string,writable:boolean,resume?:Attempt|null,refundReadable?:boolean}>()
const emit=defineEmits<{(e:'close'):void;(e:'refund',customer:string,recharge:string):void;(e:'receipt',attempt:Attempt,unresolved:boolean):void}>()
const wallet=ref<S['StaffWallet']|null>(null),result=ref<S['Recharge']|null>(null),detail=ref<S['Recharge']|null>(null)
const rows=ref<S['Recharge'][]>([]),next=ref<string|null>(null),names=ref<Record<string,string>>({})
const busy=ref(false),walletBusy=ref(false),listBusy=ref(false),loaded=ref(false)
const error=ref(''),walletError=ref(''),listError=ref('')
const bonusItems=ref<S['CouponGrantLine'][]>([])
const principal=ref(''),bonus=ref(''),note=ref(''),method=ref(0),mobile=ref(''),period=ref(0)
const now=()=>displayTime(new Date().toISOString())
const from=ref(now().slice(0,10)),to=ref(from.value),happenedDay=ref(from.value),happenedTime=ref(now().slice(11,16))
const periodNames=['今天','昨天','本月','自定义'],paymentLabels=['微信','支付宝','现金','其他']
const methods=['wechat','alipay','cash','other'] as const
// A staff/customer impression must never be used to send or display data in a different session scope.
function scope(){
  const ctx=unref(props.api.context),staff=ctx?.staff_context
  return ctx&&staff&&staff.store_id===props.store
    ? [ctx.platform_user_id,staff.store_id,staff.staff_id,props.customer?.id||'all'].join(':') : ''
}
const mountedScope=scope(),makeKey=actionKey()
const pending=ref<Attempt|null>(mountedScope&&props.resume?.scope===mountedScope&&props.resume.customer===props.customer?.id?props.resume:null)
if(pending.value)error.value='暂未确认是否到账。请核实上次提交，不要再录一笔。'
let active=true,filters='',listSeq=0,walletSeq=0
const inScope=()=>active&&!!mountedScope&&scope()===mountedScope
function openRefund(row:S['Recharge']){
  if(inScope()&&props.refundReadable&&row===detail.value&&!busy.value&&!pending.value)emit('refund',row.customer_id,row.recharge_id)
}
function remember(attempt:Attempt,unresolved:boolean){
  if(!inScope()||attempt.scope!==mountedScope)return
  pending.value=unresolved?attempt:null
  emit('receipt',attempt,unresolved)
}
onBeforeUnmount(()=>{active=false})
defineExpose({blocked:()=>busy.value||!!pending.value})
function setPeriod(v:number){
  const today=now().slice(0,10)
  const yesterday=new Date(Date.parse(today+'T00:00:00Z')-86400000).toISOString().slice(0,10)
  period.value=v
  if(v===0){from.value=today;to.value=today}
  if(v===1){from.value=yesterday;to.value=yesterday}
  if(v===2){from.value=today.slice(0,8)+'01';to.value=today}
}
const couponCount=(r:S['Recharge'])=>r.recharge_bonus_coupon_items.reduce((n,c)=>n+c.coupon_grant_quantity,0)
async function refresh(){
  if(!inScope()||!props.customer)return
  const seq=++walletSeq,customer=props.customer.id
  const current=()=>inScope()&&seq===walletSeq
  walletBusy.value=true;walletError.value=''
  try{
    const data=await props.api.call<S['StaffWallet']>('/staff/customers/'+customer+'/wallet')
    if(current())wallet.value=data
  }catch(e){
    if(current()){wallet.value=null;walletError.value=(e as Error).message}
  }finally{if(current())walletBusy.value=false}
}
async function search(more=false){
  if(!inScope()||(more&&(listBusy.value||busy.value||pending.value||!next.value)))return
  // A first page always supersedes older reads, including an in-flight next page or name enrichment.
  const seq=more?listSeq:++listSeq,customer=props.customer
  const current=()=>inScope()&&seq===listSeq
  if(!more){
    filters=[['customer_id',customer?.id],['customer_mobile',mobile.value.trim()],['date_from',from.value],['date_to',to.value]]
      .filter(([,v])=>v).map(([k,v])=>'&'+k+'='+encodeURIComponent(v!)).join('')
    rows.value=[];detail.value=null;loaded.value=false;next.value=null
  }
  const query=filters,cursor=more?next.value:null
  listBusy.value=true;listError.value=''
  try{
    const p=await props.api.call<S['RechargeList']>('/staff/recharges?limit=20'+query+(cursor?'&cursor='+encodeURIComponent(cursor):''))
    if(!current())return
    rows.value=more?[...rows.value,...p.items]:p.items;next.value=p.next_cursor;loaded.value=true
    for(const id of new Set(p.items.map(r=>r.customer_id))){
      if(!current())return
      if(customer&&id===customer.id){names.value[id]=customer.name;continue}
      if(names.value[id])continue
      try{
        const person=await props.api.call<S['StoreCustomer']>('/staff/customers/'+id)
        if(current())names.value[id]=person.customer_name
      }catch{/* The original ID remains visible when the optional name lookup fails. */}
    }
  }catch(e){if(current())listError.value=(e as Error).message}
  finally{if(current())listBusy.value=false}
}
function cents(raw:string){
  const v=raw.trim()
  if(!/^(0|[1-9]\d{0,16})(?:\.\d{1,2})?$/.test(v))throw new Error('金额需为非负数，最多两位小数。')
  const [a,b='']=v.split('.');return a.padStart(17,'0')+b.padEnd(2,'0')
}
function money(input:string){return (input.slice(0,-2).replace(/^0+(?=\d)/,'')||'0')+'.'+input.slice(-2)}
function sum(a:string,b:string){let carry=0,out='';for(let i=a.length-1;i>=0;i--){const n=Number(a[i])+Number(b[i])+carry;out=n%10+out;carry=Math.floor(n/10)}return (carry?String(carry):'')+out}
async function submit(){
  if(!inScope()||!props.writable||busy.value||pending.value||!wallet.value||!props.customer)return
  busy.value=true;error.value='';result.value=null
  try{
    const p=cents(principal.value),b=cents(bonus.value||'0'),n=note.value.trim()
    if(!/[1-9]/.test(p))throw new Error('实收本金必须大于零。')
    const gifts=checkLines(bonusItems.value)
    if((/[1-9]/.test(b)||gifts.length)&&!n)throw new Error('赠送余额或优惠券时必须填写备注。')
    const date=new Date(happenedDay.value+'T'+happenedTime.value+':00+08:00')
    if(!Number.isFinite(+date)||+date>Date.now()||displayTime(date.toISOString())!==happenedDay.value+' '+happenedTime.value)throw new Error('请选择真实收款时间，不可晚于现在。')
    const body:S['RechargeInput']={row_version:wallet.value.row_version,recharge_paid_amount:money(p),
      recharge_bonus_amount:money(b),...(gifts.length?{recharge_bonus_coupon_items:gifts}:{}),payment_method:methods[method.value],occurred_at:date.toISOString(),...(n?{wallet_note:n}:{})}
    const modal=await uni.showModal({title:'确认已实际收款',content:'实收本金 ¥'+money(p)+'，赠送 ¥'+money(b)+'，钱包到账 ¥'+money(sum(p,b))+(gifts.length?'，另赠券 '+gifts.reduce((a,x)=>a+x.coupon_grant_quantity,0)+' 张':'')+'。确认后不可直接修改。'})
    if(!inScope()||!modal.confirm)return
    remember({body,key:makeKey(body,true),scope:mountedScope,customer:props.customer.id},true)
    await send(true)
  }catch(e){if(inScope())error.value=(e as Error).message}finally{if(inScope())busy.value=false}
}
function matchesRecharge(a:Attempt,r:S['Recharge']){
  const b=a.body
  if(!isId(r?.recharge_id)||r.customer_id!==a.customer||r.recharge_paid_amount!==b.recharge_paid_amount||
      r.recharge_bonus_amount!==(b.recharge_bonus_amount??'0.00')||r.wallet_note!==(b.wallet_note??null)||
      !Number.isFinite(Date.parse(r.created_at))||Date.parse(r.occurred_at)!==Date.parse(b.occurred_at))return false
  // The server groups gifts by template ID, independently of the picker's order.
  const expected=new Map((b.recharge_bonus_coupon_items??[]).map(g=>[g.coupon_template_id,g.coupon_grant_quantity]))
  return Array.isArray(r.recharge_bonus_coupon_items)&&r.recharge_bonus_coupon_items.every(g=>
    isId(g?.coupon_template_id)&&expected.get(g.coupon_template_id)===g.coupon_grant_quantity&&
    expected.delete(g.coupon_template_id))&&expected.size===0
}
async function send(fresh=false){
  const attempt=pending.value
  if(!attempt||!inScope()||!props.writable||attempt.scope!==mountedScope||attempt.customer!==props.customer?.id)return
  try{
    const data=await props.api.call<S['Recharge']>('/staff/customers/'+attempt.customer+'/recharges','POST',attempt.body,attempt.key)
    if(!inScope())return
    if(!matchesRecharge(attempt,data))throw new Error('未取得本次充值的完整回执。')
    remember(attempt,false);result.value=data;principal.value='';bonus.value='';note.value='';bonusItems.value=[]
    await Promise.all([search(),refresh()])
  }catch(e){
    if(!inScope())return
    const p=e as ApiError
    if(fresh&&p.trustedProblem&&p.status===503&&p.code==='DEPENDENCY_UNAVAILABLE'&&p.message==='RECHARGE_RECORDING_NOT_OPEN'){
      remember(attempt,false);error.value='本环境未开放充值登记。'
    }else if(rejectedWrite(p,fresh)){
      remember(attempt,false)
      error.value=p.code==='REQUIRED_GIFT_NOTE'?'有赠送时必须填写备注。':p.message
      if(p.code==='VERSION_CONFLICT')await refresh()
    }else error.value='暂未确认是否到账。请核实上次提交，不要再录一笔。'
  }
}
async function retry(){if(!inScope()||!props.writable||busy.value||!pending.value)return;busy.value=true;error.value='';try{await send()}finally{if(inScope())busy.value=false}}
onMounted(()=>Promise.all([search(),refresh()]))
</script>
<style scoped>
.wallet-title{font-size:33rpx;font-weight:600;margin:12rpx 0}.wallet-row{padding:16rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}.muted{color:var(--np-color-text-secondary)}
</style>
