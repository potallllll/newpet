<template>
  <view class="fd-coupon-sheet">
    <button class="fd-coupon-refresh" aria-label="刷新本店优惠券" @click="load()">刷新</button>
    <view v-if="opened">
      <view class="fd-seg fd-coupon-tabs">
        <button class="secondary np-action np-secondary np-inline fd-seg-btn" size="mini" :class="{'fd-on':tab==='current'}" @click="tab='current'">可使用</button>
        <button class="secondary np-action np-secondary np-inline fd-seg-btn" size="mini" :class="{'fd-on':tab==='history'}" @click="tab='history'">历史券</button>
      </view>
      <text class="np-loading" v-if="busy">正在读取本店优惠券…</text><text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
      <button v-if="error" class="secondary np-action np-secondary" :disabled="busy" @click="load(!!next)">重试读取优惠券</button>
      <view v-for="c in visible" :key="c.coupon_instance_id" class="coupon-line fd-card">
        <view class="fd-between fd-coupon-head"><text class="fd-coupon-value">{{face(c.terms)}}</text><text class="fd-flag" :class="c.coupon_status==='available'?'yes':c.coupon_status==='locked'?'wait':'neutral'">{{states[c.coupon_status]}}</text></view>
        <text class="fd-coupon-name">{{c.coupon_name}}</text><text v-if="c.terms" class="fd-muted">{{termsText(c.terms)}}</text>
        <text v-if="c.terms" class="fd-muted">适用：{{scopeText(c.terms)}}</text>
        <text class="fd-muted">{{displayTime(c.valid_from)}} 至 {{displayTime(c.valid_until)}}</text>
        <text v-if="c.invite_code_activity_description" class="fd-muted">{{c.invite_code_activity_description}}</text>
        <text class="fd-coupon-origin">{{sources[c.coupon_source_type]}} · 券号 {{c.coupon_instance_id}}</text>
      </view>
      <text class="fd-muted fd-coupon-empty" v-if="loaded&&!busy&&!error&&!visible.length">{{next?'已加载的券中没有此类，可继续加载。':(tab==='current'?'暂无可使用的本店优惠券。':'暂无本店历史券。')}}</text>
      <button v-if="next" class="secondary np-action np-secondary" :disabled="busy" @click="load(true)">加载更多优惠券</button>
    </view>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,unref,watch,onBeforeUnmount} from 'vue'
import {displayTime} from '../../../../shared/k2'
import type {miniapp} from '../../../../shared/k2'
import type {components} from '../../../../../contracts/generated/openapi'
type S=components['schemas']
const props=defineProps<{api:ReturnType<typeof miniapp>,store:string,active?:boolean}>()
const who=()=>unref(props.api.context)?.platform_user_id,initialUser=who(),store=props.store
let active=true,seq=0
const current=()=>active&&!!initialUser&&initialUser===who()&&store===props.store
const rows=ref<S['Coupon'][]>([]),next=ref<string|null>(null),opened=ref(false),busy=ref(false),error=ref(''),loaded=ref(false)
const tab=ref<'current'|'history'>('current')
const states={available:'可使用',locked:'结算锁定中，暂不可另用',used:'已使用',expired:'已过期',removed:'已删除'} as const
const sources={manual_grant:'门店赠送',recharge_gift:'充值赠券',invite_code:'邀请码领取'} as const
const cat={wash:'洗护',groom:'美容',other:'护理',boarding:'寄养',product:'商品'} as const
const visible=computed(()=>rows.value.filter(c=>(c.coupon_status==='available'||c.coupon_status==='locked')===(tab.value==='current')))
function scopeText(t:S['CouponTerms']){
  const s=t.applicable_scope,parts=[s.business_types.map(k=>cat[k]).join('、')]
  if(s.service_item_ids?.length)parts.push('限服务项目 '+s.service_item_ids.join('、'))
  if(s.sku_ids?.length)parts.push('限商品 SKU '+s.sku_ids.join('、'))
  return parts.join('；')
}
function face(t:S['CouponTerms']|null|undefined){
 if(!t)return '券面额待核对'
 if(t.coupon_type==='percentage_discount')return t.discount_rate&&Number(t.discount_rate)>0?(Math.round(Number(t.discount_rate)*10000)/1000)+' 折':'折扣待核对'
 return t.discount_amount!=null?'¥'+t.discount_amount:'面额待核对'
}
function termsText(t:S['CouponTerms']){
  const min=t.minimum_spend&&Number(t.minimum_spend)>0?'满 ¥'+t.minimum_spend:'不限金额'
  return min+'，'+(t.coupon_type==='percentage_discount'?(Math.round(Number(t.discount_rate)*10000)/1000)+' 折'+(t.max_discount_amount?'，最多省 ¥'+t.max_discount_amount:''):'减 ¥'+t.discount_amount)
}
async function load(more=false){
  if(!current()||(more&&(busy.value||!next.value)))return
  const id=++seq,cursor=more?next.value:null,valid=()=>current()&&id===seq
  opened.value=true;busy.value=true;error.value=''
  if(!more){rows.value=[];next.value=null;loaded.value=false}
  try{
    const p=await props.api.call<S['CouponList']>('/customer/stores/'+store+'/coupons?limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
    if(valid()){rows.value=more?[...rows.value,...p.items]:p.items;next.value=p.next_cursor;loaded.value=true}
  }catch(e){if(valid())error.value=(e as Error).message}
  finally{if(valid())busy.value=false}
}
onBeforeUnmount(()=>{active=false})
watch(()=>props.active,active=>{if(active)void load()},{immediate:true})
</script>
