<template>
  <view class="coupon-picker np-widget">
    <button class="secondary np-action np-secondary" :disabled="disabled" @click="openPicker()">{{opened?'刷新可赠模板':'选择赠券模板'}}{{modelValue.length?'（已选 '+modelValue.length+' 种）':''}}</button>
    <view v-if="opened">
      <text class="np-loading" v-if="loading">正在读取本店启用模板…</text>
      <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
      <text class="np-empty" v-if="loaded&&!rows.length&&!error">本店暂无启用模板</text>
      <view v-for="t in rows" :key="t.coupon_template_id" class="coupon-line">
        <button class="secondary np-action np-secondary" :disabled="disabled||!t.coupon_enabled" @click="toggle(t.coupon_template_id)">
          {{chosen(t.coupon_template_id)?'已选':'选择'}} · {{t.coupon_name}}
        </button>
        <view>{{termsLabel(t.terms)}} · 领取后 {{t.terms.validity_days}} 天有效</view>
        <input aria-label="赠送张数" class="np-field" v-if="chosen(t.coupon_template_id)" type="number" :disabled="disabled" :value="String(chosen(t.coupon_template_id)?.coupon_grant_quantity||'')" placeholder="赠送张数" @input="setQuantity(t.coupon_template_id,numberInput($event))"/>
      </view>
      <button v-if="next" class="secondary np-action np-secondary" :disabled="disabled||loading" @click="list.load(true)">更多启用模板</button>
      <button v-if="modelValue.length" class="secondary np-action np-secondary" :disabled="disabled" @click="emit('update:modelValue',[])">清除已选赠券</button>
    </view>
  </view>
</template>
<script setup lang="ts">
import {numberInput} from './input-event'
import {ref} from 'vue'
import {useCouponPage,useLifetime,staffScope,termsLabel} from './coupon-tools'
import type {Api,S} from './coupon-tools'
const props=defineProps<{api:Api,store:string,modelValue:S['CouponGrantLine'][],disabled?:boolean}>()
const emit=defineEmits<{(e:'update:modelValue',v:S['CouponGrantLine'][]):void}>()
const initial=staffScope(props.api,props.store),current=useLifetime(()=>!!initial&&initial===staffScope(props.api,props.store))
const list=useCouponPage<S['CouponTemplate']>(props.api,()=>'/staff/coupon-templates?template_state=active',current)
const {rows,next,busy:loading,error,loaded}=list,opened=ref(false)
async function openPicker(){if(!current()||props.disabled)return;opened.value=true;await list.load()}
const chosen=(id:string)=>props.modelValue.find(x=>x.coupon_template_id===id)
function setQuantity(id:string,raw:string|number){
  if(!current()||props.disabled||!rows.value.some(t=>t.coupon_template_id===id&&t.coupon_enabled))return
  const n=/^[1-9]\d*$/.test(String(raw))?Number(raw):0
  emit('update:modelValue',chosen(id)?props.modelValue.map(x=>x.coupon_template_id===id?{coupon_template_id:id,coupon_grant_quantity:n}:x):[...props.modelValue,{coupon_template_id:id,coupon_grant_quantity:n}])
}
function toggle(id:string){
  if(!current()||props.disabled)return
  if(chosen(id))emit('update:modelValue',props.modelValue.filter(x=>x.coupon_template_id!==id))
  else setQuantity(id,1)
}
</script>
<style scoped>.coupon-line{margin:12rpx 0;padding:8rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}</style>
