<template>
  <view class="fd-staff-wallet">
    <view class="fd-navtitle"><button class="secondary np-action np-secondary fd-back" aria-label="返回" :class="{'fd-off':innerWallet}" :disabled="busy||!!pending" @click="emit('close')"><view class="np-glyph np-i-back"/></button><button v-if="innerWallet" class="fd-back" aria-label="返回钱包上一级" :disabled="busy||!!pending" @click="backWallet"><view class="np-glyph np-i-back"/></button><text>{{walletTitle}}</text></view>
    <view v-if="pending" class="fd-card"><text class="fd-section-name">{{busy?'正在登记本次充值…':'本次充值结果须核实'}}</text><text class="fd-muted">原申请：实收本金 ¥{{pending.body.recharge_paid_amount}}，赠送 ¥{{pending.body.recharge_bonus_amount || '0.00'}}。未取得匹配回执前不是到账证明，也不要另开一笔。</text></view>
    <template v-if="customer">
      <view class="fd-card fd-wallet-person" :class="{'fd-off':face!=='overview'||!!pending}"><text class="fd-section-name">{{customer.name}}</text><text class="fd-muted">本店余额 · 与其他门店分开</text></view>
      <view v-if="wallet" class="fd-card fd-wallet-overview" :class="{'fd-off':face!=='overview'||!!pending}"><text class="fd-muted">本店可用</text><text class="fd-wallet-sum">¥{{wallet.available_balance}}</text><view class="fd-between"><text>本金</text><text>¥{{wallet.principal_balance}}</text></view><view class="fd-between"><text>赠送</text><text>¥{{wallet.bonus_balance}}</text></view><view class="fd-between"><text>可用券</text><text>{{wallet.available_coupon_count}} 张</text></view></view>
      <text aria-live="polite" v-if="walletError" class="notice np-feedback">{{walletError}}</text>
      <button class="secondary np-action np-secondary" :class="{'fd-off':face!=='overview'||!!pending}" :disabled="busy||walletBusy" @click="refresh()">刷新钱包</button>
      <text v-if="walletBusy&&!wallet" class="fd-muted">正在核对本店钱包…</text>
      <view v-if="loaded&&rows.length" class="fd-card" :class="{'fd-off':face!=='overview'||!!pending}"><text class="fd-section-name">本次查询内的最近充值</text><text class="fd-muted">{{displayTime(rows[0].occurred_at)}} · 本金 ¥{{rows[0].recharge_paid_amount}} · 赠送 ¥{{rows[0].recharge_bonus_amount}}</text></view>
      <view class="fd-wallet-actions" :class="{'fd-off':face!=='overview'||!!pending}"><button class="fd-card-button" @click="openRecords">充值记录</button><button v-if="writable&&wallet" class="fd-card-button fd-primary" @click="openEntry">登记充值</button><text class="fd-muted">店内消费、充值、赠送各按原记录核对。这里不发起线上付款。</text></view>
      <view v-if="writable&&wallet" class="wallet-row fd-card fd-recharge-entry" :class="{'fd-off':face!=='entry'||!!pending}"><text class="fd-menu-name">{{customer.name}} · 本店</text>
        <text class="fd-muted">仅登记已收到的线下款项，不在小程序收钱。</text>
        <text class="fd-field-label">线下实收本金（元）</text><input aria-label="实收本金" class="np-field" v-model="principal" type="digit" :disabled="busy||!!pending" placeholder="实收本金"/>
        <text class="fd-field-label">赠送金额（元，选填）</text><input aria-label="赠送余额（选填）" class="np-field" v-model="bonus" type="digit" :disabled="busy||!!pending" placeholder="赠送余额（选填）"/>
        <text class="fd-field-label">本次备注（有赠送时必填）</text><input aria-label="赠送余额或优惠券时须填写备注" class="np-field" v-model="note" maxlength="255" :disabled="busy||!!pending" placeholder="赠送余额或优惠券时须填写备注"/>
        <picker class="np-field np-picker" :range="paymentLabels" :value="method" :disabled="busy||!!pending" @change="method=Number($event.detail.value)">实收渠道：{{paymentLabels[method]}}</picker>
        <picker class="np-field np-picker" mode="date" :value="happenedDay" :disabled="busy||!!pending" @change="happenedDay=$event.detail.value">实际收款日期：{{happenedDay}}</picker>
        <picker class="np-field np-picker" mode="time" :value="happenedTime" :disabled="busy||!!pending" @change="happenedTime=$event.detail.value">实际收款时间：{{happenedTime}}</picker>
        <CouponPicker v-model="bonusItems" :api="api" :store="store" :disabled="busy||!!pending"/>
        <text class="fd-notice fd-neutral fd-recharge-boundary">充值不计普通消费业绩。请核对本金和赠送后再登记；退还须核对原充值，不能覆盖原记录。</text>
        <button class="np-action np-primary fd-recharge-commit" :disabled="busy||!!pending" @click="submit()">确认登记</button>
      </view>
      <text v-else-if="!writable">充值登记暂未对真实门店开放。</text>
      <button class="np-action np-primary" v-if="writable&&pending" :disabled="busy" @click="retry()">核实上次提交</button>
    </template>
    <view v-if="result" class="fd-card fd-recharge-result" :class="{'fd-off':face!=='receipt'}"><text class="fd-section-name">已记账 · 原充值单 {{result.recharge_id}}</text><view class="fd-between"><text>线下实收</text><text>¥{{result.recharge_paid_amount}}</text></view><view class="fd-between"><text>赠送余额</text><text>¥{{result.recharge_bonus_amount}}</text></view><view class="fd-between"><text>实际收款时间</text><text>{{displayTime(result.occurred_at)}}</text></view><button class="fd-card-button" @click="openRecords">查看充值记录</button></view>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <view :class="{'fd-off':face!=='records'||!!pending}"><text class="fd-muted">{{customer?.name || '订单与收银'}} · 仅限本店</text>
    <text class="fd-muted fd-list-date-basis">按原单录入日期筛选；实际收款时间单独列示。</text><button class="fd-text-link" @click="filtersOpen=!filtersOpen">{{filtersOpen?'收起筛选':'日期或顾客筛选'}}</button><view class="wallet-row fd-card fd-register-filters" :class="{'fd-off':!filtersOpen}">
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
    <button v-for="r in rows" :key="r.recharge_id" class="secondary np-action np-secondary fd-card fd-recharge-record" :aria-label="'查看原充值 '+r.recharge_id" @click="detail=r">
      <view class="np-glyph np-i-wallet fd-recharge-icon" aria-hidden="true"/>
      <view class="fd-grow"><text class="fd-menu-name">原充值 {{r.recharge_id}} · {{names[r.customer_id]||'顾客 #'+r.customer_id}}</text><text class="fd-muted">录入 {{displayTime(r.created_at)}}</text>
        <text class="fd-muted">实际收款 {{displayTime(r.occurred_at)}}</text>
        <text class="fd-muted">本金 ¥{{r.recharge_paid_amount}} · 赠送 ¥{{r.recharge_bonus_amount}} · 赠券 {{couponCount(r)}} 张</text></view>
      <view class="np-glyph np-i-right fd-chevron" aria-hidden="true"/>
    </button>
    <button v-if="next" class="secondary np-action np-secondary" :disabled="listBusy||busy||!!pending" @click="search(true)">更多记录</button>
    <button v-if="customer&&wallet&&writable" class="fd-card-button" @click="openEntry">登记充值</button></view><view v-if="detail" class="wallet-row fd-card fd-recharge-detail">
      <text class="fd-menu-name">原充值 {{detail.recharge_id}} · 只读</text>
      <view class="fd-between"><text>实际收款时间</text><text>{{displayTime(detail.occurred_at)}}</text></view><view class="fd-between"><text>登记录入时间</text><text>{{displayTime(detail.created_at)}}</text></view>
      <view class="fd-between"><text>线下实收本金</text><text>¥{{detail.recharge_paid_amount}}</text></view><view class="fd-between"><text>赠送余额</text><text>¥{{detail.recharge_bonus_amount}}</text></view><view class="fd-between"><text>本次赠券</text><text>{{couponCount(detail)}} 张</text></view>
      <view v-if="detail.wallet_note">备注：{{detail.wallet_note}}</view>
      <button v-if="refundReadable" class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="openRefund(detail)">核对这笔原充值的退款</button>
      <button class="secondary np-action np-secondary" @click="detail=null">关闭详情</button>
    </view>
    <view class="muted np-note" :class="{'fd-off':!detail}">经办人、历史支付渠道及当时余额目前不在记录接口中提供。</view>
  </view>
</template>
<script setup lang="ts">
import {computed,ref,unref,watch,onMounted,onBeforeUnmount} from 'vue'
import {isId} from '../../../../../shared/product-sales'
import {actionKey,type ApiError,displayTime,rejectedWrite} from '../../../../../shared/k2'
import type {miniapp} from '../../../../../shared/k2'
import {checkLines} from './coupon-tools'
import CouponPicker from './CouponPicker.vue'
import type {components} from '../../../../../../contracts/generated/openapi'
type S=components['schemas']
type Attempt={body:S['RechargeInput'],key:string,scope:string,customer:string}
const props=defineProps<{api:ReturnType<typeof miniapp>,customer:{id:string,name:string}|null,store:string,writable:boolean,resume?:Attempt|null,refundReadable?:boolean,initialPane?:'overview'|'entry'|'records'}>()
const emit=defineEmits<{(e:'close'):void;(e:'summary',store:string,customer:string,row:S['StaffWallet']|null):void;(e:'refund',customer:string,recharge:string):void;(e:'receipt',attempt:Attempt,unresolved:boolean):void}>()
const wallet=ref<S['StaffWallet']|null>(null),result=ref<S['Recharge']|null>(null),detail=ref<S['Recharge']|null>(null)
const rows=ref<S['Recharge'][]>([]),next=ref<string|null>(null),names=ref<Record<string,string>>({})
const busy=ref(false),walletBusy=ref(false),listBusy=ref(false),loaded=ref(false)
type Face='overview'|'entry'|'records'|'detail'|'receipt'
const entryOrigin=ref<'overview'|'records'>('overview')
const face=ref<Face>(props.customer?(props.initialPane==='entry'&&!props.writable?'overview':props.initialPane||'overview'):'records'),filtersOpen=ref(false)
const innerWallet=computed(()=>!pending.value&&(props.customer?face.value!=='overview':face.value==='detail'))
const walletTitle=computed(()=>pending.value?'核对原充值':({overview:'本店钱包',entry:'登记充值',records:'充值记录',detail:'原充值详情',receipt:'充值回执'})[face.value])
function openRecords(){if(!inScope()||busy.value||pending.value)return;face.value='records';filtersOpen.value=false;void search()}
function openEntry(){if(inScope()&&props.customer&&wallet.value&&props.writable&&!busy.value&&!pending.value){entryOrigin.value=face.value==='records'?'records':'overview';result.value=null;error.value='';face.value='entry'}}
function backWallet(){if(busy.value||pending.value)return
 if(face.value==='detail'){detail.value=null;face.value='records';return}
 if(face.value==='entry'){face.value=entryOrigin.value;error.value='';return}
 face.value=props.customer?'overview':'records';error.value=''
}
watch(detail,row=>{if(row)face.value='detail';else if(face.value==='detail')face.value='records'},{flush:'sync'})
watch(result,row=>{if(row)face.value='receipt'},{flush:'sync'})
const error=ref(''),walletError=ref(''),listError=ref('')
const bonusItems=ref<S['CouponGrantLine'][]>([])
const principal=ref(''),bonus=ref(''),note=ref(''),method=ref(0),mobile=ref(''),period=ref(0)
const now=()=>displayTime(new Date().toISOString())
const from=ref(now().slice(0,10)),to=ref(from.value),happenedDay=ref(from.value),happenedTime=ref(now().slice(11,16))
const periodNames=['今天','昨天','本月','自定义'],paymentLabels=['微信','支付宝','现金','其他']
const methods=['wechat','alipay','cash','other'] as const
watch(note,v=>{if(!pending.value&&v.trim()&&error.value==='赠送余额或优惠券时必须填写备注。')error.value=''},{flush:'sync'})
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
defineExpose({blocked:()=>busy.value||!!pending.value,readAfterRefund:(customer:string)=>inScope()&&props.customer?.id===customer?refresh():Promise.resolve()})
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
    if(current()){if(data?.customer_id!==customer||![data.available_balance,data.principal_balance,data.bonus_balance].every(v=>typeof v==='string'&&/^\d+\.\d{2}$/.test(v)))throw Error('未能核实当前顾客的钱包，请刷新。');wallet.value=data;emit('summary',props.store,customer,data)}
  }catch(e){
    if(current()){wallet.value=null;walletError.value=(e as Error).message;emit('summary',props.store,customer,null)}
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
.wallet-title{font-size:33rpx;font-weight:600;margin:12rpx 0}.wallet-row.fd-card{padding:16px;border:1px solid var(--np-color-border-subtle)}.wallet-row.fd-recharge-entry{margin-bottom:calc(80px + env(safe-area-inset-bottom))}.fd-recharge-entry .np-field{width:100%;box-sizing:border-box}.fd-recharge-entry .fd-recharge-boundary{display:block;margin-top:14px}.fd-staff-wallet .fd-recharge-record.np-action{display:flex;align-items:center;gap:12px;text-align:left;justify-content:flex-start}.fd-recharge-record .fd-grow{min-width:0}.fd-recharge-record .fd-menu-name,.fd-recharge-record .fd-muted{display:block;overflow-wrap:anywhere}.fd-recharge-record .fd-muted{font-weight:400}.fd-recharge-record .fd-chevron{flex-shrink:0}.fd-recharge-icon{flex-shrink:0}.fd-staff-wallet .fd-text-link{background:transparent;color:var(--np-color-text-secondary);border:0;min-height:44px;font:inherit}.muted{color:var(--np-color-text-secondary)}
</style>
