<template>
  <view class="fd-performance" :class="{'fd-perf-open':!!mode}">
    <button v-if="surface==='me'" :class="{'fd-off':!!mode}" class="secondary np-action np-secondary np-link-row" @click="show('me')"><view class="np-glyph np-i-chart" aria-hidden="true"/>我的业绩</button>
    <button v-if="surface==='store' && owner" :class="{'fd-off':!!mode}" class="secondary np-action np-secondary np-link-row" @click="show('store')"><view class="np-glyph np-i-chart" aria-hidden="true"/>经营统计</button>
    <template v-if="mode">
      <view v-if="ordersOpen" class="fd-navtitle fd-report-nav"><button class="fd-back" aria-label="返回业绩概览" @click="closeOrders"><view class="np-glyph np-i-back"/></button><text>本人归属订单</text></view>
      <view class="fd-card fd-perf-hero" :class="{'fd-off':ordersOpen}"><view class="fd-between"><text class="fd-section-name">{{mode==='store'?'本店账面统计':'按原单归属统计'}}</text><text class="fd-flag">{{['今天','昨天','本月','自定义'][period]}}</text></view><text class="fd-muted">按实际收退日期统计。开单、未结算和免单不当作收入；充值本金另计。</text><template v-if="mode==='me' && loaded"><view class="fd-perf-shortcuts" :class="{'fd-off':ordersOpen}">
        <button class="fd-card-button" :class="{'fd-off':ordersOpen}" @click="openOrders">本人归属订单</button>
        <button class="fd-card-button" :disabled="busy" @click="openStoreList">查看本店订单</button>
      </view></template></view>
      <view class="fd-between fd-report-range"><text>{{from || '不限开始'}} 至 {{to || '不限结束'}}</text><button class="fd-text-link" @click="filters=!filters">{{filters?'收起筛选':'筛选条件'}}</button></view>
      <view class="fd-card fd-report-filters" :class="{'fd-off':!filters}">      <picker class="np-field np-picker" :range="['今天','昨天','本月','自定义']" :value="period" @change="setPeriod(Number($event.detail.value))">期间　{{['今天','昨天','本月','自定义'][period]}}</picker>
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
        <input aria-label="或输入历史员工编号" class="np-field" v-model="historical" type="text" inputmode="numeric" maxlength="20" placeholder="或输入历史员工编号" @input="invalidate()"/>
        <text aria-live="polite" class="np-feedback" v-if="teamError">{{teamError}}</text>
      </template>
      </view><button class="secondary np-action np-secondary fd-report-search" :disabled="busy" @click="search()">查询</button>
      <text v-if="busy" class="fd-muted">正在核对本次查询…</text>
      <view v-if="total" class="fd-card fd-perf-total" :class="{'fd-off':ordersOpen}">
        <view class="fd-between"><text>消费实收</text><text>¥{{total.consumption_paid}}</text></view>
        <view class="fd-between"><text>已退</text><text>¥{{total.consumption_refunded}}</text></view>
        <view class="fd-between fd-perf-net"><text>净消费</text><text>¥{{total.net_consumption}}</text></view>
        <view class="fd-between"><text>{{mode==='store' && !historical.trim() && !staffIndex?'全店充值实收':'经办充值实收'}}</text><text>¥{{total.recharge_paid}}</text></view>
        <text class="fd-muted">充值只计实收本金，不含赠金，不计入净消费。</text>
      </view>
      <template v-if="mode==='me' && loaded">

        <view class="fd-perf-orders" :class="{'fd-off':!ordersOpen}"><text class="fd-section-name">已限定本人 · 按开单日期</text>
        <view class="fd-seg fd-perf-seg"><button v-for="tab in stateTabs" :key="tab.id" class="fd-seg-btn" :class="{'fd-on':group===tab.id}" @click="group=tab.id">{{tab.name}}</button></view>
        <text class="fd-muted">状态取自最近核对的原单；金额为 0 不等同于免单。</text>
        <button v-for="r in rows" :key="r.order_id" class="secondary np-action np-secondary fd-card fd-perf-record" :class="{'fd-off':group!=='all'&&facts[r.order_id]?.kind!==group}" :aria-label="'查看本人原单 '+r.order_id" :disabled="busy" @click="open(r.order_id)">
          <view class="fd-between"><text class="fd-menu-name">{{r.item_names.join('、') || '原单项目'}}</text><text class="fd-flag">{{facts[r.order_id]?.name || '状态待核对'}}</text></view>
          <text class="fd-muted">{{displayTime(r.created_at)}} · 原单 {{r.order_id}}</text><text>{{r.customer_name || '散客'}}</text>
          <view class="fd-between"><text>应收 {{r.final_receivable_amount===null?'待确认':'¥'+r.final_receivable_amount}}</text><text>实收 ¥{{r.paid_amount}}</text></view>
        </button>
        <text class="np-empty" v-if="!rows.length">没有符合条件的订单</text>
        <text v-if="rows.length && group!=='all' && !rows.some(r=>facts[r.order_id]?.kind===group)" class="fd-muted">当前已核对的记录中没有此状态；可在“全部”打开原单。</text>
        <button v-if="next" class="secondary np-action np-secondary" :disabled="busy" @click="more()">查看更多</button></view>
      </template>
      <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
      <button class="secondary np-action np-secondary" :class="{'fd-off':ordersOpen}" @click="close()">收起</button>
    </template>
  </view>
</template>
<script setup lang="ts">
import {computed,onBeforeUnmount,ref,unref} from 'vue'
import {displayTime,type miniapp} from '../../../../../shared/k2'
import type {components} from '../../../../../../contracts/generated/openapi'
type S=components['schemas']
const props=defineProps<{api:ReturnType<typeof miniapp>,surface:'me'|'store'}>()
const emit=defineEmits<{(e:'order',row:S['StaffOrder']):void,(e:'report',active:boolean):void,(e:'store-orders'):void}>()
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
type Group='all'|'due'|'paid'|'waived'
type Fact={kind:Exclude<Group,'all'>|'other',name:string}
const filters=ref(false),ordersOpen=ref(false),group=ref<Group>('all'),facts=ref<Record<string,Fact>>({})
const stateTabs=[{id:'all',name:'全部'},{id:'due',name:'待结算'},{id:'paid',name:'已结算'},{id:'waived',name:'免单'}] as const
let seq=0,session=0,inspect=0,active=true
function closeOrders(){inspect++;ordersOpen.value=false;group.value='all';filters.value=false;facts.value={}}
function openOrders(){if(mode.value!=='me'||!loaded.value||!valid(seq))return;ordersOpen.value=true;group.value='all';void detailFacts()}
function matches(row:S['StaffOrder'],id:string){const staff=ctx();return !!staff && row?.order?.store_id===staff.store_id && row.order.order_id===id && (row.order_performance_staff_id===staff.staff_id || row.order_performance_staff_id===null&&staff.role_key==='merchant_owner')}
async function detailFacts(){
 const view=++inspect,n=seq,ready=()=>valid(n)&&view===inspect&&ordersOpen.value&&mode.value==='me'
 if(!ready())return
 // Only rows returned by the current actor's own report, with at most 2 reads
 // in flight, 15 fresh IDs per page. Unknown is not inferred from zero money.
 const ids=rows.value.filter(r=>!facts.value[r.order_id]).slice(0,15).map(r=>r.order_id)
 async function worker(){while(ids.length&&ready()){const id=ids.shift();if(!id)return
  try{const row=await props.api.call<S['StaffOrder']>('/staff/orders/'+id)
   if(!ready()||!matches(row,id))continue
   let fact:Fact;const pay=row.order.payment_status
   if(pay==='waived')fact={kind:'waived',name:'已免单'}
   else if(['paid','partially_refunded','refunded'].includes(pay))fact={kind:'paid',name:pay==='paid'?'已结算':pay==='refunded'?'已全退':'部分退款'}
   else if(pay==='unpaid'&&row.settlements.some(s=>s.settlement_status==='pending'))fact={kind:'due',name:'待结算'}
   else fact={kind:'other',name:'状态见原单'}
   facts.value={...facts.value,[id]:fact}
  }catch{/* Row detail may have changed or be unavailable. Do not invent a status. */}
 }}
 await Promise.all([worker(),worker()])
}
const valid=(n:number)=>active&&!!ctx()&&initial===scope()&&n===seq
function invalidate(){seq++;inspect++;facts.value={};busy.value=false;loaded.value=false;rows.value=[];total.value=null;next.value=null;error.value=''}
function close(){session++;closeOrders();filters.value=false;if(mode.value==='store')emit('report',false);invalidate();mode.value='';staff.value=[];teamError.value='';historical.value='';staffIndex.value=0}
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
  close();mode.value=which;if(which==='store')emit('report',true);phone.value='';kind.value=0;setPeriod(0)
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
    if(valid(n)){total.value=s;rows.value=list?.items || [];next.value=list?.next_cursor || null;loaded.value=true;if(ordersOpen.value)void detailFacts()}
  }catch(e){if(valid(n))error.value=(e as Error).message}
  finally{if(valid(n))busy.value=false}
}
async function more(){
  if(busy.value||!next.value||mode.value!=='me'||!valid(seq))return
  const n=seq;busy.value=true;error.value=''
  try{const page=await props.api.call<S['StatsOrders']>(orderQuery(next.value))
    if(valid(n)){rows.value.push(...page.items);next.value=page.next_cursor;if(ordersOpen.value)void detailFacts()}
  }catch(e){if(valid(n))error.value=(e as Error).message}finally{if(valid(n))busy.value=false}
}
async function open(id:string){
  if(!valid(seq)||busy.value||mode.value!=='me'||!rows.value.some(r=>r.order_id===id))return
  const n=seq;busy.value=true;error.value=''
  try{const order=await props.api.call<S['StaffOrder']>('/staff/orders/'+id);if(valid(n)){if(!matches(order,id))throw Error('该原单归属已变，请重新查询。');emit('order',order)}}
  catch(e){if(valid(n))error.value=(e as Error).message}finally{if(valid(n))busy.value=false}
}
function captureOverview(){
 if(mode.value!=='me'||ordersOpen.value||busy.value||!loaded.value||!valid(seq))return null
 return {scope:initial,period:period.value,from:from.value,to:to.value,phone:phone.value,kind:kind.value,group:group.value}
}
function openStoreList(){if(props.surface==='me'&&captureOverview())emit('store-orders')}
function captureReport(){
 if(mode.value!=='me'||!ordersOpen.value||!valid(seq))return null
 return {scope:initial,period:period.value,from:from.value,to:to.value,phone:phone.value,kind:kind.value,group:group.value}
}
async function restoreReport(saved:NonNullable<ReturnType<typeof captureReport>>,restoreOrders=true){
 if(saved.scope!==initial || initial!==scope() || props.surface!=='me')return
 close();mode.value='me';period.value=saved.period;from.value=saved.from;to.value=saved.to;phone.value=saved.phone;kind.value=saved.kind
 ordersOpen.value=restoreOrders;group.value=saved.group;await search()
}
defineExpose({openOwnReport:()=>show('me'),closeReport:close,ordersOpen,captureReport,captureOverview,restoreReport})
</script>
