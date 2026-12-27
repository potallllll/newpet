<template>
  <view class="card np-widget np-card">
    <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-coupon"/></view>{{customer.name}} · 会员资产 · 优惠券</view>
    <button class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="refresh()">刷新持券</button>
    <text class="np-loading" v-if="loading">正在读取本店顾客持券…</text>
    <text aria-live="polite" v-if="listError" class="notice np-feedback">{{listError}}</text>
    <text v-if="loaded&&!rows.length&&!listError">该顾客暂无本店优惠券</text>
    <checkbox-group @change="selected=$event.detail.value">
      <label v-for="c in rows" :key="c.coupon_instance_id" class="coupon-line">
        <checkbox v-if="c.coupon_status==='available'" :value="c.coupon_instance_id" :checked="selected.includes(c.coupon_instance_id)" :disabled="busy||!!pending"/>
        {{c.coupon_name}} · {{stateNames[c.coupon_status]}}
        <view>{{termsLabel(c.terms)||c.invite_code_activity_description}} · 有效至 {{displayTime(c.valid_until)}}</view>
        <view>券号 {{c.coupon_instance_id}}</view>
      </label>
    </checkbox-group>
    <button v-if="next" class="secondary np-action np-secondary" :disabled="loading||busy||!!pending" @click="list.load(true)">更多持券</button>
    <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-coupon"/></view>赠送或删除</view>
    <input aria-label="本次操作原因（选填）" class="np-field" v-model="reason" maxlength="255" :disabled="busy||!!pending" placeholder="本次操作原因（选填）"/>
    <CouponPicker v-model="gifts" :api="api" :store="store" :disabled="busy||!!pending"/>
    <button class="np-action np-primary" :disabled="busy||!!pending||!gifts.length" @click="grant()">确认赠券</button>
    <button class="secondary np-action np-secondary" :disabled="busy||!!pending||!selected.length" @click="removeSelected()">删除所选未用券（{{selected.length}} 张）</button>
    <button class="np-action np-primary" v-if="pending" :disabled="busy" @click="retry()">核实上次{{pending.description}}</button>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text><text v-if="notice">{{notice}}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,onMounted} from 'vue'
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
async function refresh(){selected.value=[];await list.load()}
async function done(){gifts.value=[];reason.value='';await refresh()}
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
<style scoped>.coupon-line{display:block;padding:12rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}</style>
