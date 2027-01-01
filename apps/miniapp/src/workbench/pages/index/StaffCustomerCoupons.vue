<template>
  <view class="fd-member-coupons">
    <view class="fd-card fd-member-coupon-hero"><text class="fd-section-name">{{customer.name}}</text><view class="fd-between"><text>{{face==='grant'?'本次拟赠入顾客券夹':face==='remove'?'仅选择该顾客未用券':'本店可用'}}</text><text class="fd-wallet-sum">{{face==='grant'?proposedCount:face==='remove'?selected.length+' 张':loaded?(next?'已加载 ':'')+rows.filter(c=>c.coupon_status==='available').length+' 张':'待核对'}}</text></view></view>
    <view class="fd-seg fd-coupon-seg" :class="{'fd-off':face!=='list'||!!pending}"><button class="fd-seg-btn" :class="{'fd-on':!historical}" @click="historical=false">可使用</button><button class="fd-seg-btn" :class="{'fd-on':historical}" @click="historical=true">历史券</button></view>
    <view :class="{'fd-off':face==='grant'||!!pending}">
    <button class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="refresh()">刷新持券</button>
    <text class="np-loading" v-if="loading">正在读取本店顾客持券…</text>
    <text aria-live="polite" v-if="listError" class="notice np-feedback">{{listError}}</text>
    <text v-if="loaded&&!rows.length&&!listError">该顾客暂无本店优惠券</text>
    <checkbox-group @change="selected=$event.detail.value">
      <label v-for="c in rows" :key="c.coupon_instance_id" class="coupon-line fd-card" :class="{'fd-off':face==='remove'?c.coupon_status!=='available':historical?['available','locked'].includes(c.coupon_status):!['available','locked'].includes(c.coupon_status)}">
        <checkbox :class="{'fd-off':face!=='remove'}" v-if="c.coupon_status==='available'" :value="c.coupon_instance_id" :checked="selected.includes(c.coupon_instance_id)" :disabled="busy||!!pending"/>
        <view class="fd-between"><text class="fd-coupon-value">{{c.terms?.discount_amount?'¥'+c.terms.discount_amount:c.terms?.discount_rate?'折扣比例 '+c.terms.discount_rate:'本店权益'}}</text><text class="fd-flag" :class="c.coupon_status==='available'?'go':c.coupon_status==='locked'?'wait':'neutral'">{{stateNames[c.coupon_status]}}</text></view><text class="fd-menu-name">{{c.coupon_name}}</text>
        <text class="fd-muted fd-coupon-terms">{{termsLabel(c.terms)||c.invite_code_activity_description}} · 有效至 {{displayTime(c.valid_until)}}</text>
        <text class="fd-muted">{{sources[c.coupon_source_type]}} · 券号 {{c.coupon_instance_id}}</text>
      </label>
    </checkbox-group>
    <button v-if="next" class="secondary np-action np-secondary" :disabled="loading||busy||!!pending" @click="list.load(true)">更多持券</button>
    <text v-if="loaded&&rows.length&&face==='list'&&!rows.some(c=>historical?!['available','locked'].includes(c.coupon_status):['available','locked'].includes(c.coupon_status))" class="fd-muted">本次已读取的记录中暂无此状态。</text></view>
    <view :class="{'fd-off':face!=='list'||!!pending}"><button class="fd-card-button" @click="chooseFace('grant')">单独赠送优惠券</button><button class="fd-card-button" @click="chooseFace('remove')">减少未用券</button></view>
    <view class="fd-card" :class="{'fd-off':face==='list'||!!pending}"><text class="fd-section-name">{{face==='grant'?'手动赠券':'减少未用券'}}</text><text class="fd-muted">仅办理此顾客的本店权益，不改变钱包余额或充值记录。</text>
    <input aria-label="本次操作原因（选填）" class="np-field" v-model="reason" maxlength="255" :disabled="busy||!!pending" placeholder="本次操作原因（选填）"/>
    <CouponPicker :class="{'fd-off':face!=='grant'}" v-model="gifts" :api="api" :store="store" :disabled="busy||!!pending"/>
    <button class="np-action np-primary" :class="{'fd-off':face!=='grant'}" :disabled="busy||!!pending||!gifts.length" @click="grant()">确认赠券</button>
    <button class="secondary np-action np-secondary" :class="{'fd-off':face!=='remove'}" :disabled="busy||!!pending||!selected.length" @click="removeSelected()">删除所选未用券（{{selected.length}} 张）</button></view>
    <button class="np-action np-primary" v-if="pending" :disabled="busy" @click="retry()">核实上次{{pending.description}}</button>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text><text v-if="notice">{{notice}}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,watch,onMounted} from 'vue'
import {displayTime} from '../../../../../shared/k2'
import {checkLines,staffScope,stateNames,termsLabel,useCouponPage,useCouponWrite,useLifetime} from './coupon-tools'
import type {Api,S} from './coupon-tools'
import CouponPicker from './CouponPicker.vue'
const props=defineProps<{api:Api,store:string,customer:{id:string,name:string}}>()
const who=props.customer.id,initial=staffScope(props.api,props.store),current=useLifetime(()=>!!initial&&who===props.customer.id&&initial===staffScope(props.api,props.store))
const base='/staff/customers/'+who+'/coupons',list=useCouponPage<S['Coupon']>(props.api,()=>base,current)
const {rows,next,loaded,error:listError,busy:loading}=list
const op=useCouponWrite(props.api,initial+':customer-coupons:'+who,current),{pending,error,notice}=op
const confirming=ref(false),busy=computed(()=>confirming.value||op.busy.value)
const gifts=ref<S['CouponGrantLine'][]>([]),selected=ref<string[]>([]),reason=ref('')
const face=ref<'list'|'grant'|'remove'>('list'),historical=ref(false)
const title=computed(()=>face.value==='grant'?'手动赠券':face.value==='remove'?'减少未用券':'顾客的本店券')
const proposedCount=computed(()=>{try{return checkLines(gifts.value).reduce((n,g)=>n+g.coupon_grant_quantity,0)+' 张'}catch{return '数量待核对'}})
watch(gifts,()=>{if(!pending.value&&error.value==='每种券的张数须为正整数。'){try{checkLines(gifts.value,true);error.value=''}catch{/* retain incomplete quantities */}}},{deep:true,flush:'sync'})
const sources={manual_grant:'门店赠送',recharge_gift:'充值赠券',invite_code:'邀请码兑换'}
function chooseFace(next:'grant'|'remove'){if(!current()||busy.value||pending.value)return;gifts.value=[];selected.value=[];reason.value='';error.value='';notice.value='';face.value=next}
function stepBack(){if(busy.value||pending.value)return true;if(face.value==='list')return false;face.value='list';selected.value=[];gifts.value=[];reason.value='';return true}
defineExpose({title,stepBack})
async function refresh(){selected.value=[];await list.load()}
async function done(){face.value='list';gifts.value=[];reason.value='';await refresh()}
async function retry(){await op.retry(done)}
async function grant(){
  if(!current()||busy.value||pending.value)return
  error.value='';notice.value='';confirming.value=true
  try{const items=checkLines(gifts.value,true),audit_reason=reason.value.trim()||null
    const r=await uni.showModal({title:'确认赠券',content:'向'+props.customer.name+'赠送 '+items.reduce((a,x)=>a+x.coupon_grant_quantity,0)+' 张券，不影响余额。'})
    if(r.confirm&&current())await op.start(base+'/grants','POST',{items,audit_reason},'赠券',done)
  }catch(e){if(current())error.value=(e as Error).message}finally{if(current())confirming.value=false}
}
async function removeSelected(){
  if(!current()||busy.value||pending.value)return
  error.value='';notice.value='';confirming.value=true
  try{const ids=[...selected.value],audit_reason=reason.value.trim()||null
    if(!ids.length||ids.length>100||new Set(ids).size!==ids.length||ids.some(id=>!rows.value.some(c=>c.coupon_instance_id===id&&c.coupon_status==='available')))throw Error('请从当前顾客的可用券中选择 1 至 100 张。')
    const r=await uni.showModal({title:'删除未用券',content:'从'+props.customer.name+'的持券中删除已勾选的 '+ids.length+' 张？历史记录保留，不改变钱包余额。'})
    if(r.confirm&&current())await op.start(base+'/removals','POST',{coupon_instance_ids:ids,audit_reason},'删除未用券',done)
  }catch(e){if(current())error.value=(e as Error).message}finally{if(current())confirming.value=false}
}
onMounted(refresh)
</script>
<style scoped>.coupon-line.fd-card{display:block;padding:16px;border:1px solid var(--np-color-border-subtle)}.coupon-line .fd-menu-name,.fd-coupon-terms,.coupon-line .fd-muted{display:block}.coupon-line .fd-menu-name{margin-top:6px}.fd-coupon-terms{margin:8px 0 4px;overflow-wrap:anywhere}</style>
