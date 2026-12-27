<template>
  <view v-if="mayStart || pending || receipt || message" class="row np-widget np-row">
    <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bed"/></view>寄养加餐</view>
    <text>这是商品购买需求，不是付款或喂食指令。门店实际喂食仍按本次寄养要求办理。</text>
    <template v-if="mayStart && !pending && !retryBlocked">
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.start('direct')">{{mode?'重新选择本店加餐商品':'提交加餐购买需求'}}</button>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.start('cart')">查看本店购物车作为加餐需求</button>
      <template v-if="mode==='direct'">
        <picker class="np-field np-picker" :range="labels" :value="0" :disabled="busy || !catalogue.length" @change="pickSku">
          可售加餐商品（{{catalogue.length}} 种）
        </picker>
        <text class="np-empty" v-if="!loading && !catalogue.length">本店暂无可售加餐商品。</text>
        <view v-for="line in selected" :key="line.sku_id" class="row np-row">
          <view>{{w.bySku(line.sku_id)?.product_name}}</view>
          <input aria-label="购买数量（正整数）" class="np-field" v-model="line.quantity" type="number" :disabled="busy" placeholder="购买数量（正整数）"/>
          <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.drop(line.sku_id)">移除</button>
        </view>
      </template>
      <template v-else-if="mode==='cart' && cart">
        <view v-for="line in cart.items" :key="line.sku_id" class="row np-row">
          {{w.bySku(line.sku_id)?.product_name || '商品 #'+line.sku_id}} ×{{line.cart_quantity}}
          <text v-if="!catalogue.some(p=>p.sku_id===line.sku_id)"> · 当前不可作为加餐提交</text>
        </view>
        <text v-if="!cartReady">请在普通购物车移除不合格商品后回来刷新，或直接重新选择加餐商品。未提交不会清空购物车。</text>
        <text v-else>提交整张购物车，仅成功后清空；加餐数量沿用当前购物车。</text>
      </template>
      <template v-if="mode">
        <textarea aria-label="购买备注（选填）" class="np-field np-area" v-model="note" :disabled="busy" maxlength="500" placeholder="购买备注（选填）"/>
        <button class="np-action np-primary" :disabled="busy || (mode==='cart'?!cartReady:!selected.length)" @click="w.submit()">提交加餐购买需求</button>
      </template>
    </template>
    <template v-if="pending">
      <text>上一次需求结果待核实。只会重试本账户、本店、本次寄养的原请求。</text>
      <button v-if="!retryBlocked" class="secondary np-action np-secondary" :disabled="busy" @click="w.retry()">核实上次加餐购买需求</button>
    </template>
    <text v-if="message">{{message}}</text>
    <button v-if="receipt" class="secondary np-action np-secondary" @click="emit('order',receipt.order.order_id)">查看原商品需求 #{{receipt.order.order_id}}</button>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <button v-if="retryBlocked" class="secondary np-action np-secondary" @click="emit('refresh')">重新核对本次寄养</button>
  </view>
</template>
<script setup lang="ts">
import {computed} from 'vue'
import type {BoardingSnacks} from './boarding-snacks'
const props=defineProps<{work:BoardingSnacks}>()
const w=props.work
const emit=defineEmits<{(e:'order',id:string):void,(e:'refresh'):void}>()
const {mayStart,busy,loading,mode,catalogue,selected,note,cart,cartReady,pending,receipt,message,error,retryBlocked}=w
const labels=computed(()=>['请选商品',...catalogue.value.map(p=>p.product_name+(p.sku_spec_values?' · '+p.sku_spec_values.label:'')+' · ¥'+p.sale_price)])
function pickSku(e:{detail:{value:string|number}}){
  const p=catalogue.value[Number(e.detail.value)-1]
  if(p)w.add(p.sku_id)
}
</script>
