<template>
  <view v-if="enabled && target" class="fd-refund-work">
    <view class="fd-navtitle"><button class="secondary np-action np-secondary fd-back" aria-label="关闭核对页" :class="{'fd-off':reviewing||editing}" :disabled="busy||!!pending" @click="work.close()"><view class="np-glyph np-i-back"/></button><button v-if="reviewing||editing" class="fd-back" aria-label="返回退款草稿" :disabled="blocked" @click="leaveReview"><view class="np-glyph np-i-back"/></button><text>{{refundTitle}}</text></view>
    <view class="fd-card fd-refund-source"><text class="fd-section-name">{{target.kind==='order'?'原订单':'本店顾客'}} {{target.parent}}</text><text class="fd-muted">{{target.kind==='order'?'本次仅限原结算批次':'充值退款仅对原充值'}} {{target.id}}。这里记录已核实的实际操作，不在微信代为打款。</text></view>
    <button class="secondary np-action np-secondary" :disabled="reading||busy" @click="work.refresh()">刷新原记录</button>
    <text class="np-loading" v-if="reading">正在核对原始记录…</text>
    <text aria-live="polite" v-if="readError" class="notice np-feedback">{{readError}}</text>
    <view v-if="a" class="fd-card fd-refund-allocation"><view class="fd-between"><text class="fd-section-name">本批合计还可退</text><text class="fd-wallet-sum">¥{{a.total_refundable_amount}}</text></view>
      <view v-for="c in a.channels" :key="c.payment_method" class="fd-actual-channel" :class="{'fd-off':reviewing||!!draft&&!editing&&!showChannels}"><text class="fd-menu-name">{{channelName[c.payment_method]}}</text><view class="fd-between"><text>原实付</text><text>¥{{c.paid_amount}}</text></view><view class="fd-between"><text>已退</text><text>¥{{c.refunded_amount}}</text></view><view class="fd-between"><text>本渠道可退</text><text>¥{{c.remaining_refundable_amount}}</text></view>
        <text class="fd-muted" v-if="writable&&!receipt&&(!draft||editing)">本次拟退（元）</text><input :class="{'fd-off':!!draft&&!editing||!!receipt}" aria-label="本次原路退款金额（元）" class="np-field" v-if="writable && c.remaining_refundable_amount!=='0.00'" v-model="amounts[c.payment_method]" :disabled="blocked" type="digit" placeholder="本次原路退款金额（元）"/>
      </view>
      <view v-if="draft" class="fd-card fd-refund-draft"><view class="fd-between"><text class="fd-menu-name">当前草稿 {{draft.refund_request_id}}</text><text class="fd-flag wait">待确认</text></view><view class="fd-between" v-for="d in draft.refund_allocations" :key="d.refund_method"><text>{{channelName[d.refund_method]}}</text><text>¥{{d.refund_method_amount}}</text></view><view class="fd-between"><text>本次拟退</text><text class="fd-money">¥{{draft.refund_requested_amount}}</text></view><text class="fd-muted">草稿不占用额度，不是实际退款或退货记录。</text></view>
      <text class="fd-muted" v-else>本批没有待确认退款草稿。草稿只保存原渠道金额，实际退款原因与时间在下一步核对。</text>
      <view v-if="writable && !receipt"><button v-if="!draft||editing" class="fd-card-button" :disabled="blocked||a.total_refundable_amount==='0.00'" @click="fillRemaining">填入各原渠道可退金额</button>
        <view v-if="draft&&!reviewing&&!editing" class="fd-refund-actions"><button class="fd-card-button" :disabled="busy||reading" @click="showChannels=!showChannels">{{showChannels?'收起原渠道上限':'查看原渠道上限'}}</button><button class="fd-card-button" :disabled="blocked" @click="editing=true">修改草稿分配</button><button class="fd-card-button fd-primary" :disabled="blocked" @click="reviewing=true">继续核对本次退款</button></view>
        <button class="np-action np-primary fd-refund-stage-action" v-if="a.total_refundable_amount!=='0.00'" :class="{'fd-off':!!draft&&!editing}" :disabled="blocked" @click="work.act(draft?'edit':'create')">{{draft?'保存草稿修改':'创建退款草稿'}}</button>
        <button v-if="draft" class="secondary np-action np-secondary" :class="{'fd-off':reviewing||editing}" :disabled="blocked" @click="work.act('close')">关闭草稿，不退款</button>
      </view>
    </view>
    <view v-if="b" class="fd-card fd-recharge-refund">
      <text class="fd-section-name">核对原充值</text><view class="fd-between"><text>原实收本金</text><text>¥{{b.recharge_paid_amount}}</text></view><view class="fd-between"><text>原赠送金额</text><text>¥{{b.recharge_bonus_amount}}</text></view>
      <view>累计退本金 ¥{{b.cumulative_returned_principal}}，已收回赠送 ¥{{b.cumulative_recalled_bonus}}</view>
      <view class="fd-between"><text>本单剩余本金</text><text>¥{{b.recharge_remaining_principal}}</text></view><view class="fd-between"><text>结合钱包最多可退</text><text>¥{{b.max_refundable_principal}}</text></view>
      <view>原赠送余额{{b.bonus_ever_used?'曾使用':'未曾使用'}}；原赠券{{b.gift_coupon_ever_used?'曾核销':'未曾核销'}}。</view>
      <view aria-live="polite" v-if="b.final_refund_blocked_by_coupon_lock" class="notice np-feedback">{{work.lockHint}}</view>
      <view aria-live="polite" v-if="used" class="notice np-feedback">{{work.manualHint}}</view>
      <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-wallet"/></view>本笔充值的退款历史</view>
      <view class="np-empty" v-if="!b.refunds.length">尚无已登记退款。</view>
      <view v-for="h in b.refunds" :key="h.recharge_refund_id" class="row np-row">
        <view>{{h.refund_mode==='owner_manual'?'老板手工':'标准退款'}} · 回执 {{h.recharge_refund_id}} · 退本金 ¥{{h.returned_principal}}，收回赠送 ¥{{h.recalled_bonus}}</view>
        <view>实际发生 {{displayTime(h.occurred_at)}} · 录入 {{displayTime(h.created_at)}}</view>
      </view>
      <button v-if="b.next_cursor" class="secondary np-action np-secondary" :disabled="reading||busy" @click="work.refresh(true)">更多本单退款</button>
      <template v-if="writable && !receipt && b.max_refundable_principal!=='0.00'">
        <view v-if="owner && used"><button class="secondary np-action np-secondary" :disabled="blocked" @click="manual=!manual">{{manual?'已明确选择：老板手工；点此取消':'另选老板手工，仅退本金'}}</button></view>
        <view v-if="!manual">当前模式：标准退款。部分退本金不动未用赠券。</view>
        <text class="fd-field-label">本次退还本金（元）</text><input aria-label="本次退还本金（元）" class="np-field" v-model="principal" :disabled="blocked" type="digit" placeholder="本次退还本金（元）"/>
      </template>
    </view>
    <view class="fd-card fd-refund-confirm" :class="{'fd-off':!!a&&!reviewing}" v-if="writable && !receipt && ((a && draft) || (b && b.max_refundable_principal!=='0.00'))">
      <text class="fd-field-label">实际退款原因（必填）</text><input aria-label="实际退款原因（店内核对用）" class="np-field" v-model="reason" maxlength="255" :disabled="blocked" placeholder="实际退款原因（店内核对用）"/>
      <picker class="np-field np-picker" mode="date" :value="day" :disabled="blocked" @change="day=$event.detail.value">实际退款日期：{{day||'请选择'}}</picker>
      <picker class="np-field np-picker" mode="time" :value="time" :disabled="blocked" @change="time=$event.detail.value">实际退款时间（北京）：{{time||'请选择'}}</picker>
      <input aria-label="实际发生秒数（0–59，留空为 00）" class="np-field" v-model="second" :disabled="blocked" type="number" maxlength="2" placeholder="实际发生秒数（0–59，留空为 00）"/>
      <button class="np-action np-primary fd-refund-stage-action fd-refund-post" :disabled="blocked||(!!b && used && !manual)" @click="work.act(b?'record':'confirm')">{{b?'核对并登记本笔充值退款':'核对原渠道并确认草稿'}}</button>
    </view>
    <view v-if="!writable">当前仅核对记录，不可新办退款。</view>
    <view v-if="pending"><text>结果未确认。不要另行打款或重复登记。</text><button class="np-action np-primary" :disabled="busy" @click="work.retry()">核实上次提交（同一笔）</button></view>
    <view v-if="receipt" class="fd-card fd-refund-result">
      <view>已核实{{receipt.kind==='order'?'消费退款':'充值退款'}}回执 {{receipt.id}}，金额 ¥{{receipt.amount}}。{{receipt.kind==='order'?'结算批次':'原充值单'}} {{receipt.source}}。</view>
      <button v-if="writable" class="secondary np-action np-secondary" :disabled="busy||reading||!!readError||(!a&&!b)" @click="work.restart()">回执已核对，另办一笔</button>
    </view>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
  </view>
</template>
<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {displayTime} from '../../../../../shared/k2'
import {channelName,type refundWork} from './refund-work'
const props=defineProps<{work:ReturnType<typeof refundWork>}>()
const {enabled,writable,target,a,b,draft,pending,receipt,amounts,principal,reason,day,time,second,manual,owner,used,reading,busy,blocked,error,readError}=props.work
const editing=ref(false),reviewing=ref(false),showChannels=ref(false)
const refundTitle=computed(()=>receipt.value?'退款回执':target.value?.kind==='recharge'?'核对充值原单':reviewing.value?'核对退款':draft.value&&!editing.value?'退款草稿':'原路退款')
watch([()=>target.value?.parent,()=>target.value?.id,()=>draft.value?.refund_request_id,()=>draft.value?.refund_request_version],()=>{editing.value=false;reviewing.value=false;showChannels.value=false},{flush:'sync'})
function leaveReview(){if(blocked.value)return;editing.value=false;reviewing.value=false;if(draft.value)amounts.value=Object.fromEntries(draft.value.refund_allocations.map(r=>[r.refund_method,r.refund_method_amount]))}
function fillRemaining(){if(blocked.value||!writable.value||!a.value||draft.value&&!editing.value)return
 amounts.value=Object.fromEntries(a.value.channels.filter(c=>c.remaining_refundable_amount!=='0.00').map(c=>[c.payment_method,c.remaining_refundable_amount]))
}
</script>
