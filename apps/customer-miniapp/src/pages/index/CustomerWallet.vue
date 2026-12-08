<template>
  <view class="card">
    <view class="wallet-title">我的 · 本店会员资产</view>
    <view v-if="summary">
      <view class="total">可用余额 ¥{{summary.available_balance}}</view>
      <view>本金 ¥{{summary.principal_balance}} · 赠送 ¥{{summary.bonus_balance}} · 优惠券 {{summary.available_coupon_count}} 张</view>
    </view>
    <text v-if="busy">正在读取钱包…</text><text v-if="error" class="notice">{{error}}</text>
    <button class="secondary" :disabled="busy" @click="refresh()">刷新余额</button>
    <button class="secondary" :disabled="ledgerBusy" @click="ledger()">查看余额明细</button>
    <view v-if="opened">
      <view class="wallet-title">余额明细</view>
      <view v-for="entry in rows" :key="entry.balance_ledger_id" class="wallet-row">
        <view>{{types[entry.balance_change_type]}} · {{displayTime(entry.occurred_at)}} · ¥{{entry.balance_delta}}</view>
        <view>本金变动 ¥{{entry.principal_delta}} · 赠送变动 ¥{{entry.bonus_delta}} · 当时余额 ¥{{entry.balance_after}}</view>
        <button v-if="entry.order_id" class="secondary" @click="viewOrder(entry.order_id)">查看原单 {{entry.order_id}}</button>
      </view>
      <text v-if="loaded&&!rows.length">暂无余额流水</text><text v-if="ledgerError" class="notice">{{ledgerError}}</text>
      <button v-if="next" class="secondary" :disabled="ledgerBusy" @click="ledger(true)">更多流水</button>
    </view>
  </view>
</template>
<script setup lang="ts">
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {displayTime} from '../../../../shared/k2'
import type {miniapp} from '../../../../shared/k2'
import type {components} from '../../../../../contracts/generated/openapi'
type S=components['schemas']
const props=defineProps<{api:ReturnType<typeof miniapp>,store:string}>()
const emit=defineEmits<{(e:'order',id:string):void}>()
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
.wallet-row{padding:14rpx 0;border-bottom:1rpx solid #dfe8e3}
</style>
