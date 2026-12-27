<template>
  <view class="card np-widget np-card fd-wallet-summary">
    <template v-if="summaryOnly">
      <view class="fd-between"><text class="fd-muted">当前可用余额</text><button aria-label="查看本店钱包明细" class="fd-all fd-arrow" @click="emit('open-wallet')">›</button></view>
      <text v-if="summary" class="fd-money">¥{{summary.available_balance}}</text>
      <view v-if="summary" class="fd-lines">
        <view class="fd-between"><text class="fd-muted">可用优惠券</text><text class="fd-value">{{summary.available_coupon_count}} 张</text></view>
        <view class="fd-between"><text class="fd-muted">本金余额</text><text class="fd-value">¥{{summary.principal_balance}}</text></view>
        <view class="fd-between"><text class="fd-muted">赠送余额</text><text class="fd-value">¥{{summary.bonus_balance}}</text></view>
      </view>
      <text v-if="busy" class="fd-muted">正在读取本店余额…</text>
      <view v-if="error" role="alert"><text>{{error}}</text><button class="fd-card-button" @click="refresh()">重新读取</button></view>
    </template>
    <view :class="{'fd-off':summaryOnly}">
    <view class="wallet-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view>我的 · 本店会员资产</view>
    <view v-if="summary" class="np-balance">
      <view class="total np-amount">可用余额 ¥{{summary.available_balance}}</view>
      <view>本金 ¥{{summary.principal_balance}} · 赠送 ¥{{summary.bonus_balance}} · 优惠券 {{summary.available_coupon_count}} 张</view>
    </view>
    <text class="np-loading" v-if="busy">正在读取钱包…</text><text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <button class="secondary np-action np-secondary" :disabled="busy" @click="refresh()">刷新余额</button>
    <button class="secondary np-action np-secondary np-link-row" :disabled="ledgerBusy" @click="ledger()"><view class="np-glyph np-i-wallet" aria-hidden="true"/>查看余额明细</button>
    <view v-if="opened">
      <view class="wallet-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-wallet"/></view>余额明细</view>
      <view v-for="entry in rows" :key="entry.balance_ledger_id" class="wallet-row">
        <view>{{types[entry.balance_change_type]}} · {{displayTime(entry.occurred_at)}} · ¥{{entry.balance_delta}}</view>
        <view>本金变动 ¥{{entry.principal_delta}} · 赠送变动 ¥{{entry.bonus_delta}} · 当时余额 ¥{{entry.balance_after}}</view>
        <button v-if="entry.order_id" class="secondary np-action np-secondary" @click="viewOrder(entry.order_id)">查看原单 {{entry.order_id}}</button>
      </view>
      <text class="np-empty" v-if="loaded&&!rows.length">暂无余额流水</text><text aria-live="polite" v-if="ledgerError" class="notice np-feedback">{{ledgerError}}</text>
      <button v-if="next" class="secondary np-action np-secondary" :disabled="ledgerBusy" @click="ledger(true)">更多流水</button>
    </view>
    </view>
  </view>
</template>
<script setup lang="ts">
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {displayTime} from '../../../../shared/k2'
import type {miniapp} from '../../../../shared/k2'
import type {components} from '../../../../../contracts/generated/openapi'
type S=components['schemas']
const props=defineProps<{api:ReturnType<typeof miniapp>,store:string,summaryOnly?:boolean}>()
const emit=defineEmits<{(e:'order',id:string):void;(e:'open-wallet'):void}>()
const summary=ref<S['CustomerWallet']|null>(null),rows=ref<S['OwnWalletLedgerRow'][]>([]),next=ref<string|null>(null)
const busy=ref(false),error=ref(''),ledgerBusy=ref(false),ledgerError=ref(''),loaded=ref(false),opened=ref(false)
const types={recharge:'门店充值',consumption:'余额消费',consumption_refund:'消费退款',recharge_refund:'充值退款'}
const store=props.store,path='/customer/stores/'+store+'/wallet'
let active=true
const user=props.api.context.value?.platform_user_id
const current=()=>active&&!!user&&props.api.context.value?.platform_user_id===user&&props.store===store
function viewOrder(id:string){if(current())emit('order',id)}
onBeforeUnmount(()=>{active=false})
async function refresh(){
  if(!current()||busy.value)return
  busy.value=true;summary.value=null;error.value=''
  try{
    const data=await props.api.call<S['CustomerWallet']>(path)
    if(current())summary.value=data
  }catch(e){if(current())error.value=(e as Error).message}finally{if(current())busy.value=false}
}
async function ledger(more=false){
  if(!current()||ledgerBusy.value||(more&&!next.value))return
  opened.value=true;ledgerBusy.value=true;ledgerError.value=''
  if(!more){loaded.value=false;rows.value=[];next.value=null}
  try{
    const page=await props.api.call<S['OwnWalletLedgerPage']>(path+'/ledger?limit=20'+(more?'&cursor='+encodeURIComponent(next.value!):''))
    if(!current())return
    rows.value=more?[...rows.value,...page.items]:page.items;next.value=page.next_cursor;loaded.value=true
  }catch(e){if(current())ledgerError.value=(e as Error).message}finally{if(current())ledgerBusy.value=false}
}
onMounted(refresh)
</script>
<style scoped>
.wallet-title{font-size:33rpx;font-weight:600;margin:12rpx 0}.total{font-size:40rpx;margin:10rpx 0}
.wallet-row{padding:14rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}
</style>
