<template>
  <view v-if="mayStart || pending || receipt || message" class="fd-card fd-snacks" :class="{'fd-snack-choosing':!!mode}">
    <view class="fd-section-name" :class="{'fd-off':!!mode}"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bed"/></view>寄养加餐</view>
    <text>这是商品购买需求，不是付款或喂食指令。门店实际喂食仍按本次寄养要求办理。</text>
    <template v-if="mayStart && !pending && !retryBlocked">
      <button class="secondary np-action np-secondary" :class="{'fd-off':mode==='direct'}" :disabled="busy" @click="w.start('direct')">{{mode?'重新选择本店加餐商品':'提交加餐购买需求'}}</button>
      <template v-if="mode==='direct'"><text class="fd-section-name">可选商品</text><view v-for="p in catalogue" :key="p.sku_id" class="fd-snack-item"><view class="fd-between"><view class="fd-grow"><text class="fd-menu-name">{{p.product_name}}</text><text class="fd-muted">{{p.sku_spec_values?.label || '本店商品'}} · 有货</text></view><text class="fd-menu-name">¥{{p.sale_price}}</text></view><view class="fd-snack-count">
          <button :aria-label="'少选一份：'+p.product_name" :disabled="busy||!selected.some(r=>r.sku_id===p.sku_id)" @click="w.changeQuantity(p.sku_id,-1)">−</button><text>{{selected.find(r=>r.sku_id===p.sku_id)?.quantity??0}}</text><button :aria-label="'多选一份：'+p.product_name" :disabled="busy" @click="w.changeQuantity(p.sku_id,1)">＋</button></view></view>
        <button class="fd-snack-options" @click="advanced=!advanced">{{advanced?'收起数量与更多选项':'其他选择方式与精确数量'}}</button>
        <picker class="np-field np-picker" :class="{'fd-off':!advanced}" :range="labels" :value="0" :disabled="busy || !catalogue.length" @change="pickSku">
          可售加餐商品（{{catalogue.length}} 种）
        </picker>
        <text class="np-empty" v-if="!loading && !catalogue.length">本店暂无可售加餐商品。</text>
        <view v-for="line in selected" :key="line.sku_id" class="row np-row" :class="{'fd-off':!advanced}">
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
      <button class="secondary np-action np-secondary" :class="{'fd-off':!mode||mode==='cart'||!advanced}" :disabled="busy" @click="w.start('cart')">查看本店购物车作为加餐需求</button>
      <template v-if="mode">
        <text class="fd-muted">核对本次商品、数量与备注。只有门店实际记录喂食才会产生照护动态。</text><textarea aria-label="购买备注（选填）" class="np-field np-area" v-model="note" :disabled="busy" maxlength="500" placeholder="购买备注（选填）"/>
        <button class="np-action np-primary fd-snack-commit" :disabled="busy || (mode==='cart'?!cartReady:!selected.length)" @click="w.submit()">提交加餐购买需求</button>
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
import {computed,ref,watch} from 'vue'
import type {BoardingSnacks} from './boarding-snacks'
const props=defineProps<{work:BoardingSnacks}>()
const w=props.work
const emit=defineEmits<{(e:'order',id:string):void,(e:'refresh'):void}>()
const {mayStart,busy,loading,mode,catalogue,selected,note,cart,cartReady,pending,receipt,message,error,retryBlocked}=w
const advanced=ref(false);watch(mode,()=>{advanced.value=false})
const labels=computed(()=>['请选商品',...catalogue.value.map(p=>p.product_name+(p.sku_spec_values?' · '+p.sku_spec_values.label:'')+' · ¥'+p.sale_price)])
function pickSku(e:{detail:{value:string|number}}){
  const p=catalogue.value[Number(e.detail.value)-1]
  if(p)w.add(p.sku_id)
}
</script>
