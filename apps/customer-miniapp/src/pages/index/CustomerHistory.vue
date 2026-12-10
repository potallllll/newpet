<template>
  <view class="card">
    <view class="heading">本店消费历史</view>
    <button v-if="!opened" class="secondary" @click="w.first()">查看消费历史</button>
    <template v-else>
      <text>查看本店订单和邀请码领券记录。金额以原单登记为准。</text>
      <view class="history-filters">
        <button v-for="f in historyFilters" :key="f.label" size="mini" class="secondary"
          :class="{active:filter===f.id}" :aria-label="f.label" @click="w.choose(f.id)">{{f.label}}</button>
      </view>
      <text v-if="busy">正在读取消费历史…</text>
      <text v-if="error" class="notice">{{error}}</text>
      <button v-if="error" class="secondary" @click="w.first()">重新读取首页</button>
      <text v-if="loaded && !busy && !error && !rows.length">{{filter?'本店暂无此类订单。':'本店暂无消费历史。'}}</text>
      <view v-for="row in rows" :key="row.key" class="history-row" :data-history-key="row.key">
        <view class="heading">{{row.title}}</view>
        <view>{{row.when}}</view>
        <view v-for="(line,index) in row.lines" :key="index">{{line}}</view>
        <button v-if="row.orderId" class="secondary" :data-history-detail="row.key" @click="w.detail(row.key)">{{row.linkLabel}}</button>
      </view>
      <text v-if="detailError" class="notice">{{detailError}}</text>
      <button v-if="cursor && !error" class="secondary" :disabled="busy" @click="w.more()">加载更多消费历史</button>
      <button v-if="loaded && !error" class="secondary" :disabled="busy" @click="w.first()">刷新消费历史</button>
      <button class="secondary" @click="w.close()">收起消费历史</button>
    </template>
  </view>
</template>
<script setup lang="ts">
import {historyFilters,type CustomerHistory} from './consumption-history'
const props=defineProps<{work:CustomerHistory}>()
const w=props.work
const {opened,busy,loaded,filter,error,rows,cursor,detailError}=w
</script>
<style scoped>
.history-row{padding:18rpx 0;border-bottom:1rpx solid #dfe8e3}
.history-filters{display:flex;flex-wrap:wrap;gap:10rpx;margin:12rpx 0}
.history-filters .active{font-weight:700;border-color:#24614b;color:#195139}
</style>
