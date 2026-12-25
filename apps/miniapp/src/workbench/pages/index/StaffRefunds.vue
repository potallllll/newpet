<template>
  <view v-if="enabled && target" class="card">
    <view class="heading">{{target.kind==='order'?'消费退款 · 原结算':'充值退款 · 原充值'}}</view>
    <view>{{target.kind==='order'?'订单':'顾客'}} {{target.parent}}　{{target.kind==='order'?'结算批次':'原充值单'}} {{target.id}}</view>
    <button class="secondary" :disabled="busy||!!pending" @click="work.close()">关闭核对页</button>
    <button class="secondary" :disabled="reading||busy" @click="work.refresh()">刷新原记录</button>
    <text v-if="reading">正在核对原始记录…</text>
    <text v-if="readError" class="notice">{{readError}}</text>
    <view v-if="a">
      <view>本批合计还可退 ¥{{a.total_refundable_amount}}</view>
      <view v-for="c in a.channels" :key="c.payment_method" class="row">
        <view>{{channelName[c.payment_method]}}：原实付 ¥{{c.paid_amount}}，已退 ¥{{c.refunded_amount}}，还可退 ¥{{c.remaining_refundable_amount}}</view>
        <input v-if="writable && c.remaining_refundable_amount!=='0.00'" v-model="amounts[c.payment_method]" :disabled="blocked" type="digit" placeholder="本次原路退款金额（元）"/>
      </view>
      <view v-if="draft">待确认草稿 {{draft.refund_request_id}}，合计 ¥{{draft.refund_requested_amount}}。草稿不占用额度。</view>
      <view v-else>本批没有待确认退款草稿。</view>
      <view v-if="writable && !receipt">
        <button v-if="a.total_refundable_amount!=='0.00'" :disabled="blocked" @click="work.act(draft?'edit':'create')">{{draft?'保存草稿修改':'创建退款草稿'}}</button>
        <button v-if="draft" class="secondary" :disabled="blocked" @click="work.act('close')">关闭草稿，不退款</button>
      </view>
    </view>
    <view v-if="b">
      <view>原充值实收 ¥{{b.recharge_paid_amount}}，原赠送 ¥{{b.recharge_bonus_amount}}</view>
      <view>累计退本金 ¥{{b.cumulative_returned_principal}}，已收回赠送 ¥{{b.cumulative_recalled_bonus}}</view>
      <view>本单剩余本金 ¥{{b.recharge_remaining_principal}}；结合当前钱包，本次最多可退 ¥{{b.max_refundable_principal}}</view>
      <view>原赠送余额{{b.bonus_ever_used?'曾使用':'未曾使用'}}；原赠券{{b.gift_coupon_ever_used?'曾核销':'未曾核销'}}。</view>
      <view v-if="b.final_refund_blocked_by_coupon_lock" class="notice">{{work.lockHint}}</view>
      <view v-if="used" class="notice">{{work.manualHint}}</view>
      <view class="heading">本笔充值的退款历史</view>
      <view v-if="!b.refunds.length">尚无已登记退款。</view>
      <view v-for="h in b.refunds" :key="h.recharge_refund_id" class="row">
        <view>{{h.refund_mode==='owner_manual'?'老板手工':'标准退款'}} · 回执 {{h.recharge_refund_id}} · 退本金 ¥{{h.returned_principal}}，收回赠送 ¥{{h.recalled_bonus}}</view>
        <view>实际发生 {{displayTime(h.occurred_at)}} · 录入 {{displayTime(h.created_at)}}</view>
      </view>
      <button v-if="b.next_cursor" class="secondary" :disabled="reading||busy" @click="work.refresh(true)">更多本单退款</button>
      <template v-if="writable && !receipt && b.max_refundable_principal!=='0.00'">
        <view v-if="owner && used"><button class="secondary" :disabled="blocked" @click="manual=!manual">{{manual?'已明确选择：老板手工；点此取消':'另选老板手工，仅退本金'}}</button></view>
        <view v-if="!manual">当前模式：标准退款。部分退本金不动未用赠券。</view>
        <input v-model="principal" :disabled="blocked" type="digit" placeholder="本次退还本金（元）"/>
      </template>
    </view>
    <view v-if="writable && !receipt && ((a && draft) || (b && b.max_refundable_principal!=='0.00'))" class="row">
      <input v-model="reason" maxlength="255" :disabled="blocked" placeholder="实际退款原因（店内核对用）"/>
      <picker mode="date" :value="day" :disabled="blocked" @change="day=$event.detail.value">实际退款日期：{{day||'请选择'}}</picker>
      <picker mode="time" :value="time" :disabled="blocked" @change="time=$event.detail.value">实际退款时间（北京）：{{time||'请选择'}}</picker>
      <input v-model="second" :disabled="blocked" type="number" maxlength="2" placeholder="实际发生秒数（0–59，留空为 00）"/>
      <button :disabled="blocked||(!!b && used && !manual)" @click="work.act(b?'record':'confirm')">{{b?'核对并登记本笔充值退款':'核对原渠道并确认草稿'}}</button>
    </view>
    <view v-if="!writable">当前仅核对记录，不可新办退款。</view>
    <view v-if="pending"><text>结果未确认。不要另行打款或重复登记。</text><button :disabled="busy" @click="work.retry()">核实上次提交（同一笔）</button></view>
    <view v-if="receipt" class="row">
      <view>已核实{{receipt.kind==='order'?'消费退款':'充值退款'}}回执 {{receipt.id}}，金额 ¥{{receipt.amount}}。{{receipt.kind==='order'?'结算批次':'原充值单'}} {{receipt.source}}。</view>
      <button v-if="writable" class="secondary" :disabled="busy||reading||!!readError||(!a&&!b)" @click="work.restart()">回执已核对，另办一笔</button>
    </view>
    <text v-if="error" class="notice">{{error}}</text>
  </view>
</template>
<script setup lang="ts">
import {displayTime} from '../../../../../shared/k2'
import {channelName,type refundWork} from './refund-work'
const props=defineProps<{work:ReturnType<typeof refundWork>}>()
const {enabled,writable,target,a,b,draft,pending,receipt,amounts,principal,reason,day,time,second,manual,owner,used,reading,busy,blocked,error,readError}=props.work
</script>
