<template>
  <view v-if="visible" class="row np-widget np-row">
    <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-list"/></view>本地合成现金补记</view>
    <text>只登记已收到的合成现金。一张收据全额归本次原批；不收款、不扣款、不改变原应收。</text>
    <button v-if="canStart && !form && !pending" class="secondary np-action np-secondary" :disabled="busy" @click="w.begin()">登记本地现金补记</button>
    <template v-if="canStart && form && !pending">
      <input aria-label="已核对的折后差额事实引用" class="np-field" v-model="fact" maxlength="191" placeholder="已核对的折后差额事实引用" :disabled="busy"/>
      <input aria-label="本批合成现金收据编号" class="np-field" v-model="voucher" type="text" maxlength="20" placeholder="本批合成现金收据编号" :disabled="busy"/>
      <input aria-label="该收据实收全额（元）" class="np-field" v-model="amount" type="digit" maxlength="20" placeholder="该收据实收全额（元）" :disabled="busy"/>
      <picker class="np-field np-picker" mode="date" :value="day" :disabled="busy" @change="day=$event.detail.value">实际现金日期（北京时间）　{{day}}</picker>
      <input aria-label="实际收款时间 HH:mm:ss" class="np-field" v-model="time" type="text" maxlength="12" placeholder="实际收款时间 HH:mm:ss" :disabled="busy"/>
      <textarea aria-label="补记说明（选填）" class="np-field np-area" v-model="reason" maxlength="255" placeholder="补记说明（选填）" :disabled="busy"/>
      <button class="np-action np-primary" :disabled="busy" @click="w.submit()">确认登记已收现金</button>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="form=false">取消</button>
    </template>
    <template v-if="pending">
      <text>上次登记状态未确认。核实只读取原结算及原流水，不会重新登记。</text>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.verify()">核实原现金补记</button>
    </template>
    <view v-if="receipt">补记流水 #{{receipt.payment_record_id}}</view>
    <text v-if="notice">{{notice}}</text>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
  </view>
</template>
<script setup lang="ts">
import type {LocalSupplementWork} from './local-supplement'
const props=defineProps<{work:LocalSupplementWork}>()
const w=props.work
const {visible,canStart,busy,pending,receipt,form,amount,fact,voucher,day,time,reason,error,notice}=w
</script>
