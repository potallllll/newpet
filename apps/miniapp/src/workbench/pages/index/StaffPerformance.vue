<template>
  <view class="card np-widget np-card">
    <button v-if="surface==='me'" class="secondary np-action np-secondary np-link-row" @click="show('me')"><view class="np-glyph np-i-chart" aria-hidden="true"/>我的业绩</button>
    <button v-if="surface==='store' && owner" class="secondary np-action np-secondary np-link-row" @click="show('store')"><view class="np-glyph np-i-chart" aria-hidden="true"/>经营统计</button>
    <template v-if="mode">
      <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-chart"/></view>{{mode==='store'?'本店经营统计':'我的业绩'}}</view>
      <picker class="np-field np-picker" :range="['今天','昨天','本月','自定义']" :value="period" @change="setPeriod(Number($event.detail.value))">期间　{{['今天','昨天','本月','自定义'][period]}}</picker>
      <picker class="np-field np-picker" mode="date" :value="from" @change="period=3;from=$event.detail.value;invalidate()">开始　{{from || '不限'}}</picker>
      <picker class="np-field np-picker" mode="date" :value="to" @change="period=3;to=$event.detail.value;invalidate()">结束　{{to || '不限'}}</picker>
      <view class="row np-row" v-if="from || to">
        <button v-if="from" class="secondary np-action np-secondary np-inline" size="mini" @click="period=3;from='';invalidate()">不限开始日期</button>
        <button v-if="to" class="secondary np-action np-secondary np-inline" size="mini" @click="period=3;to='';invalidate()">不限结束日期</button>
      </view>
      <template v-if="mode==='me'">
        <input aria-label="本店顾客联系手机号（筛选订单）" class="np-field" v-model="phone" maxlength="24" placeholder="本店顾客联系手机号（筛选订单）" @input="invalidate()"/>
        <picker class="np-field np-picker" :range="typeLabels" :value="kind" @change="kind=Number($event.detail.value);invalidate()">订单类型　{{typeLabels[kind]}}</picker>
      </template>
      <template v-else>
        <picker class="np-field np-picker" :range="staffLabels" :value="staffIndex" @change="staffIndex=Number($event.detail.value);historical='';invalidate()">归属员工　{{staffLabels[staffIndex]}}</picker>
        <input aria-label="或输入历史员工编号" class="np-field" v-model="historical" type="number" placeholder="或输入历史员工编号" @input="invalidate()"/>
        <text aria-live="polite" class="np-feedback" v-if="teamError">{{teamError}}</text>
      </template>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="search()">查询</button>
      <view v-if="total" class="row np-row">
        <view>消费实收 ¥{{total.consumption_paid}}　已退 ¥{{total.consumption_refunded}}</view>
        <view>净消费 ¥{{total.net_consumption}}　{{mode==='store' && !historical.trim() && !staffIndex?'全店充值实收':'经办充值实收'}} ¥{{total.recharge_paid}}</view>
        <text>收退款按实际发生日期统计；充值只计实收本金，不含赠金，不计入净消费。</text>
      </view>
      <template v-if="mode==='me' && loaded">
        <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-calendar"/></view>本人归属订单（按开单日期）</view>
        <button v-for="r in rows" :key="r.order_id" class="secondary np-action np-secondary" :disabled="busy" @click="open(r.order_id)">
          {{displayTime(r.created_at)}} · #{{r.order_id}} · {{r.customer_name || '散客'}} · {{r.item_names.join('、') || '无项目'}}
          应收 {{r.final_receivable_amount===null?'待确认':'¥'+r.final_receivable_amount}}　实收 ¥{{r.paid_amount}}
        </button>
        <text class="np-empty" v-if="!rows.length">没有符合条件的订单</text>
        <button v-if="next" class="secondary np-action np-secondary" :disabled="busy" @click="more()">查看更多</button>
      </template>
      <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
      <button class="secondary np-action np-secondary" @click="close()">收起</button>
    </template>
  </view>
</template>
<script setup lang="ts">
import {computed,onBeforeUnmount,ref,unref} from 'vue'
import {displayTime,type miniapp} from '../../../../../shared/k2'
import type {components} from '../../../../../../contracts/generated/openapi'
type S=components['schemas']
const props=defineProps<{api:ReturnType<typeof miniapp>,surface:'me'|'store'}>()
const emit=defineEmits<{(e:'order',row:S['StaffOrder']):void}>()
const ctx=()=>unref(props.api.context)?.staff_context
const owner=computed(()=>ctx()?.role_key==='merchant_owner')
const scope=()=>[unref(props.api.context)?.platform_user_id,ctx()?.store_id,ctx()?.staff_id,ctx()?.role_key].join(':')
const initial=scope()
const mode=ref<''|'me'|'store'>(''),period=ref(0),from=ref(''),to=ref(''),kind=ref(0),phone=ref('')
const typeLabels=['全部','洗美','独立护理','寄养','商品'],types=['','wash_groom','independent_care','boarding','product']
const staff=ref<S['StaffDirectoryEntry'][]>([]),staffIndex=ref(0),historical=ref(''),teamError=ref('')
const staffLabels=computed(()=>['全店',...staff.value.map(s=>s.staff_display_name+' #'+s.staff_id)])
const total=ref<S['Performance']|null>(null),rows=ref<S['StatsOrder'][]>([]),next=ref<string|null>(null)
const busy=ref(false),error=ref(''),loaded=ref(false)
let seq=0,session=0,active=true
const valid=(n:number)=>active&&!!ctx()&&initial===scope()&&n===seq
function invalidate(){seq++;busy.value=false;loaded.value=false;rows.value=[];total.value=null;next.value=null;error.value=''}
function close(){session++;invalidate();mode.value='';staff.value=[];teamError.value='';historical.value='';staffIndex.value=0}
onBeforeUnmount(()=>{active=false;session++;seq++})
function setPeriod(n:number){
  period.value=n
  const today=displayTime(new Date().toISOString()).slice(0,10)
  if(n!==3){
    const end=n===1?new Date(Date.parse(today+'T00:00:00Z')-86400000).toISOString().slice(0,10):today
    to.value=end;from.value=n===2?end.slice(0,8)+'01':end
  }
  invalidate()
}
async function show(which:'me'|'store'){
  if(which!==props.surface || !ctx() || initial!==scope() || (which==='store'&&!owner.value))return
  close();mode.value=which;phone.value='';kind.value=0;setPeriod(0)
  const s=session
  if(which==='store')void props.api.all<S['StaffDirectoryEntry']>('/owner/staff').then(items=>{
    if(active&&s===session&&scope()===initial)staff.value=items
  }).catch(()=>{if(active&&s===session&&scope()===initial)teamError.value='员工名单未加载，可按全店查询或输入员工编号。'})
  await search()
}
function query(filters:Record<string,string|null|undefined>){
  return Object.entries(filters).filter(([,v])=>v!==''&&v!=null).map(([k,v])=>k+'='+encodeURIComponent(v!)).join('&')
}
function orderQuery(cursor:string|null){return '/staff/performance/me/orders?'+query({date_from:from.value,date_to:to.value,order_type:types[kind.value],customer_mobile:phone.value.trim(),cursor})}
async function search(){
  invalidate();const n=seq;if(!mode.value||!valid(n))return
  if(from.value && to.value && from.value>to.value){error.value='请核对起止日期。';return}
  const store=mode.value==='store',selected=historical.value.trim() || staff.value[staffIndex.value-1]?.staff_id
  if(store&&(!owner.value || (selected&&!/^[1-9]\d{0,19}$/.test(selected)))){error.value='请核对员工编号。';return}
  busy.value=true
  try{
    const sums=props.api.call<S['Performance']>((store?'/owner/performance':'/staff/performance/me')+'?'+query({date_from:from.value,date_to:to.value,staff_id:store?selected:null}))
    const [s,list]=await Promise.all([sums,store?null:props.api.call<S['StatsOrders']>(orderQuery(null))])
    if(valid(n)){total.value=s;rows.value=list?.items || [];next.value=list?.next_cursor || null;loaded.value=true}
  }catch(e){if(valid(n))error.value=(e as Error).message}
  finally{if(valid(n))busy.value=false}
}
async function more(){
  if(busy.value||!next.value||mode.value!=='me'||!valid(seq))return
  const n=seq;busy.value=true;error.value=''
  try{const page=await props.api.call<S['StatsOrders']>(orderQuery(next.value))
    if(valid(n)){rows.value.push(...page.items);next.value=page.next_cursor}
  }catch(e){if(valid(n))error.value=(e as Error).message}finally{if(valid(n))busy.value=false}
}
async function open(id:string){
  if(!valid(seq)||busy.value||mode.value!=='me')return
  const n=seq;busy.value=true;error.value=''
  try{const order=await props.api.call<S['StaffOrder']>('/staff/orders/'+id);if(valid(n))emit('order',order)}
  catch(e){if(valid(n))error.value=(e as Error).message}finally{if(valid(n))busy.value=false}
}
defineExpose({openOwnReport:()=>show('me')})
</script>
