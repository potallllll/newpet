<template>
  <view class="screen">
    <view class="card">
      <view class="heading">预约门店</view>
      <picker :range="stores" range-key="store_name" @change="chooseStore">
        {{ shop?.store_name || '选择门店' }}
      </picker>
      <text v-if="shop">{{ shop.store_address }}</text>
      <button v-if="openHours" class="secondary" @click="showHours=!showHours">{{showHours?'收起营业时间':'查看营业时间'}}</button>
      <view v-if="showHours && openHours">
        <view v-for="row in openHours.store_business_hours" :key="row.weekday+row.local_start">周{{'一二三四五六日'[row.weekday-1]}}　{{row.local_start}}–{{row.local_end}}</view>
        <view v-if="!openHours.store_business_hours.length">门店尚未设置营业时段</view>
        <view v-for="row in openHours.store_temporary_closures" :key="row.starts_at">临休　{{displayTime(row.starts_at)}} 至 {{displayTime(row.ends_at)}}</view>
      </view>
      <button class="secondary" @click="refresh">刷新</button>
      <button v-if="phase==='ready'" class="secondary" @click="inbox.load()">消息</button>
    </view>
    <K2Login :phase="phase" :message="message" @login="login" @phone="phone" @retry="refresh" @rebind="rebind"/>
    <template v-if="phase==='ready'">

      <view class="card" v-if="inboxVisible">
        <view class="heading">消息</view>
        <label class="row">仅看重要通知 <switch :checked="inboxImportant" @change="inboxImportant=$event.detail.value;inbox.load()"/></label>
        <button v-for="row in inboxRows" :key="row.message_id" class="secondary" :disabled="inboxBusy" @click="inbox.open(row)">
          {{row.read_status?'已读':'未读'}} · {{row.message_priority==='important'?'重要通知':'普通通知'}} · {{row.message_title}}
        </button>
        <view v-if="inboxSelected" class="row">
          <view>{{inboxSelected.message_title}}</view>
          <text>{{inboxSelected.message_summary}}</text>
          <button class="secondary" v-if="inboxSelected.jump_target" @click="jumpCustomerMessage(inboxSelected.jump_target)">查看关联记录</button>
        </view>
        <button class="secondary" v-if="inboxCursor" :disabled="inboxBusy" @click="inbox.load(true)">更多消息</button>
        <view v-if="!inboxBusy && !inboxRows.length">暂无消息</view>
        <text class="notice" v-if="inboxProblem">{{inboxProblem}}</text>
      </view>
      <view v-if="context?.staff_context" class="card">你在门店有经营身份，可从店员小程序进入工作台。</view>
      <view class="card">
        <view class="heading">我的宠物</view>
        <view v-for="pet in pets" :key="pet.pet_id" class="row">
          {{ pet.pet_name }} · {{ pet.pet_breed || speciesName[pet.pet_type] }}
          <button class="secondary" size="mini" @click="editPet(pet)">编辑</button>
        </view>
        <button class="secondary" @click="adding=!adding">{{ adding?'收起':'新增宠物' }}</button>
        <view v-if="adding">
          <view v-if="editing">编辑 {{editing.pet_name}}</view>
          <input v-model="petName" placeholder="宠物昵称" maxlength="64"/>
          <picker :range="['狗','猫','其他']" @change="petType=['dog','cat','other'][$event.detail.value]">{{ speciesName[petType] }}</picker>
          <input v-model="breed" placeholder="品种（选填）" maxlength="64"/>
          <button :disabled="busy" @click="savePet">保存宠物</button>
          <button class="secondary" @click="resetPetForm">关闭表单</button>
        </view>
      </view>
      <view v-if="shop" class="card">
        <view class="heading">提交预约</view>
        <picker :range="['洗护','美容','寄养']" @change="setType">{{ types[kind] }}</picker>
        <checkbox-group @change="selected=$event.detail.value">
          <label v-for="pet in pets" :key="pet.pet_id" class="row"><checkbox :value="pet.pet_id" :checked="selected.includes(pet.pet_id)"/>{{ pet.pet_name }}</label>
        </checkbox-group>
        <template v-if="kind!=='boarding'">
          <picker v-for="pet in chosen" :key="pet.pet_id" :range="options" range-key="service_item_name" @change="choices[pet.pet_id]=options[$event.detail.value]?.service_item_id">
            {{ pet.pet_name }} · {{ serviceLabel(pet.pet_id) }}
          </picker>
        </template>
        <picker mode="date" :value="day" @change="day=$event.detail.value">到店日期　{{ day || '请选择' }}</picker>
        <picker mode="time" :value="time" @change="time=$event.detail.value">到店时间　{{ time || '请选择' }}</picker>
        <template v-if="kind==='boarding'">
          <picker mode="date" :value="endDay" @change="endDay=$event.detail.value">离店日期　{{ endDay || '请选择' }}</picker>
          <picker mode="time" :value="endTime" @change="endTime=$event.detail.value">离店时间　{{ endTime || '请选择' }}</picker>
        </template>
        <textarea v-model="note" maxlength="500" placeholder="本次特殊要求（选填）"/>
        <button :disabled="busy" @click="submit">提交给门店确认</button>
      </view>
      <view v-if="shop" class="card">
        <view class="heading">我的预约</view>
        <button class="secondary" @click="loadOwnAppointments()">查看本店预约</button>
        <button v-for="row in ownAppointments" :key="row.appointment_id" class="secondary" @click="readBack(row.appointment_id)">
          {{displayTime(row.confirmed_start_at || row.requested_start_at)}} · {{statusLabel(row.appointment_status)}}
        </button>
        <button class="secondary" v-if="apptCursor" @click="loadOwnAppointments(true)">更多预约</button>
      </view>
      <view v-if="appointment" class="card">
        <view class="heading">预约详情</view>
        <view>{{ statusLabel(appointment.appointment_status) }} · {{ types[appointment.appointment_type] }}</view>
        <view>到店时间　{{ displayTime(appointment.confirmed_start_at || appointment.requested_start_at) }}</view>
        <view v-if="appointment.appointment_cancel_reason==='no_show'">未到店</view>
        <view v-if="appointment.store_response_reason">门店说明　{{appointment.store_response_reason}}</view>
        <view v-if="appointment.active_proposal">
          <view>建议到店　{{displayTime(appointment.active_proposal.requested_start_at)}}</view>
          <view>回应截止　{{displayTime(appointment.active_proposal.reschedule_proposal_expires_at)}}</view>
          <view v-if="appointment.active_proposal.boarding_checkout_at">建议离店　{{displayTime(appointment.active_proposal.boarding_checkout_at)}}</view>
          <view v-for="pet in appointment.active_proposal.items" :key="pet.pet_id" class="row">
            {{pets.find(row=>row.pet_id===pet.pet_id)?.pet_name || '宠物 '+pet.pet_id}} · {{pet.service_item_id ? services.find(row=>row.service_item_id===pet.service_item_id)?.service_item_name || '项目 '+pet.service_item_id : '寄养'}}
          </view>
          <view v-if="appointment.active_proposal.store_response_reason">{{appointment.active_proposal.store_response_reason}}</view>
          <template v-if="appointment.active_proposal.reschedule_proposed_by_actor_type==='staff'">
            <button :disabled="changeBusy" @click="appointmentAction('accept')">接受新时间</button>
            <button class="secondary" :disabled="changeBusy" @click="appointmentAction('decline')">保留原预约</button>
          </template>
          <button v-else class="secondary" :disabled="changeBusy" @click="appointmentAction('withdraw')">撤回申请</button>
        </view>
        <view v-if="apptEditable">
          <button v-if="!appointment.active_proposal" class="secondary" @click="beginReschedule">{{showReschedule?'收起改期':'修改预约'}}</button>
          <button class="secondary" :disabled="changeBusy" @click="cancelAppointment">取消预约</button>
          <template v-if="showReschedule">
            <picker mode="date" :value="changeDay" @change="changeDay=$event.detail.value">新到店日期　{{changeDay}}</picker>
            <picker mode="time" :value="changeTime" @change="changeTime=$event.detail.value">新到店时间　{{changeTime}}</picker>
            <template v-if="appointment.appointment_type==='boarding'">
              <picker mode="date" :value="changeEndDay" @change="changeEndDay=$event.detail.value">新离店日期　{{changeEndDay}}</picker>
              <picker mode="time" :value="changeEndTime" @change="changeEndTime=$event.detail.value">新离店时间　{{changeEndTime}}</picker>
            </template>
            <checkbox-group @change="replacePets=$event.detail.value.includes('yes')">
              <label><checkbox value="yes" :checked="replacePets"/>同时调整宠物或项目</label>
            </checkbox-group>
            <template v-if="replacePets">
              <checkbox-group @change="changePets=$event.detail.value">
                <label v-for="pet in pets" :key="pet.pet_id" class="row"><checkbox :value="pet.pet_id" :checked="changePets.includes(pet.pet_id)"/>{{pet.pet_name}}</label>
              </checkbox-group>
              <picker v-for="pet in revisedPets" :key="pet.pet_id" v-show="appointment.appointment_type!=='boarding'"
                :range="revisionServices" range-key="service_item_name" @change="changeItems[pet.pet_id]=revisionServices[$event.detail.value]?.service_item_id">
                {{pet.pet_name}} · {{revisionLabel(pet.pet_id)}}
              </picker>
            </template>
            <button :disabled="changeBusy" @click="appointmentAction('reschedule-proposals')">提交修改</button>
          </template>
        </view>
        <text v-if="changeError" class="notice">{{changeError}}</text>
        <button class="secondary" v-for="(id,index) in linkedServices" :key="id" @click="readService(appointment.store_id,id)">查看服务{{ linkedServices.length>1?' '+(index+1):'' }}</button>
        <button class="secondary" @click="readBack()">查看最新状态</button>
      </view>
      <view v-if="shop" class="card">
        <view class="heading">我的寄养</view>
        <button class="secondary" @click="loadBoardings()">查看本店寄养</button>
        <button class="secondary" v-for="row in boardingRows" :key="row.boarding_id" @click="readBoarding(row.boarding_id)">
          {{boardingName(row.pet_id)}} · {{boardingStatus[row.boarding_status]}} · {{displayTime(row.check_in_at)}}
        </button>
        <button class="secondary" v-if="boardingCursor" @click="loadBoardings(true)">更多记录</button>
        <view v-if="boardingLoaded && !boardingRows.length">暂无本店寄养</view>
      </view>
      <view v-if="ownBoarding" class="card">
        <view class="heading">{{boardingName(ownBoarding.pet_id)}} · {{boardingStatus[ownBoarding.boarding_status]}}</view>
        <view>入住　{{displayTime(ownBoarding.check_in_at)}}</view>
        <view>预计离店　{{displayTime(ownBoarding.expected_checkout_at)}}</view>
        <view v-if="ownBoarding.actual_checkout_at">实际离店　{{displayTime(ownBoarding.actual_checkout_at)}} · {{ownBoarding.boarding_billable_nights}} 晚</view>
        <button class="secondary" v-if="shop" @click="openBill(shop.store_id,ownBoarding.order_id)">查看寄养原单</button>
        <view class="heading">寄养动态</view>
        <view v-for="event in ownBoarding.care_timeline" :key="event.boarding_event_id" class="row">
          {{displayTime(event.occurred_at)}} · {{boardingCareLabels[event.boarding_event_type]}}
          <view v-if="event.boarding_event_content">{{event.boarding_event_content}}</view>
          <view v-if="event.boarding_event_media_refs.length">{{event.boarding_event_media_refs.length}} 张照护照片</view>
        </view>
        <view v-if="!ownBoarding.care_timeline.length">暂无照护动态</view>
      </view>

      <view v-if="ownResult" class="card">
        <view class="heading">{{ pets.find(p=>p.pet_id===ownResult.pet_id)?.pet_name || '宠物' }}的服务</view>
        <view>{{resultStatus[ownResult.service_customer_status]}}</view>
        <view v-if="ownResult.service_summary">{{ownResult.service_summary}}</view>
        <view v-for="photo in ownResult.media" :key="photo.comparison_group+photo.media_stage">{{partNames[photo.comparison_group]}} · {{photo.media_stage==='before'?'洗前':'洗后'}}照片已记录</view>
        <button v-if="viewAckFailed" class="secondary" @click="acknowledgeResult()">重试确认已查看</button>
        <button v-if="resultStore" class="secondary" @click="openBill(resultStore,ownResult.order_id)">查看服务原单</button>
      </view>
      <view v-if="shop" class="card">
        <view class="heading">我的订单</view>
        <button class="secondary" @click="loadBills()">查看本店订单</button>
        <view v-if="billsLoaded && !billRows.length">暂无订单</view>
        <button v-for="row in billRows" :key="row.order_id" class="secondary" @click="openBill(row.store_id,row.order_id)">
          {{displayTime(row.created_at)}} · {{payLabels[row.payment_status]}} · 实收 ¥{{row.paid_amount}}
        </button>
        <button v-if="billCursor" class="secondary" @click="loadBills(true)">更多订单</button>
      </view>
      <view v-if="ownBill" class="card">
        <view class="heading">订单 {{ownBill.order.order_id}}</view>
        <view>{{orderLabels[ownBill.order.customer_visible_status]}}</view>
        <view v-for="item in ownBill.items" :key="item.order_item_id">{{item.item_name}} × {{item.confirmed_quantity ?? item.requested_quantity}}</view>
        <view>{{payLabels[ownBill.order.payment_status]}}　应收 ¥{{ownBill.order.final_receivable_amount ?? '待确认'}}　实收 ¥{{ownBill.order.paid_amount}}</view>
        <view v-if="ownBill.order.refund_amount!=='0.00'">已退 ¥{{ownBill.order.refund_amount}}</view>
        <view v-if="ownBill.order.order_type==='boarding'">
          <view v-for="batch in ownBill.settlements" :key="batch.settlement_id" class="row">
            批次 {{batch.settlement_id}} · {{payLabels[batch.payment_status]}} · 应收 ¥{{batch.final_receivable_amount ?? '待确认'}} · 实收 ¥{{batch.paid_amount}}
          </view>
          <button class="secondary" @click="loadBoardings()">查看寄养记录</button>
        </view>
        <button v-for="(id,index) in billServices" :key="id" class="secondary"
          @click="readService(ownBill.order.store_id,id)">查看服务{{billServices.length>1?' '+(index+1):''}}</button>
        <button class="secondary" @click="openBill(ownBill.order.store_id,ownBill.order.order_id)">刷新原单</button>
      </view>
      <button class="secondary" @click="inbox.load()">我的消息</button>
      <button class="secondary" @click="signOut">退出登录</button>
    </template>
    <text class="notice" v-if="error">{{ error }}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,watch,nextTick} from 'vue'
import {onShow,onLoad} from '@dcloudio/uni-app'
import type {components} from '../../api-types'
import {appointmentActions} from '../../../../shared/appointment-actions'
import K2Login from '../../components/K2Login.vue'
import {messageInbox} from '../../../../shared/inbox'
import {miniapp,actionKey,displayTime,statusLabel} from '../../../../shared/k2'
type S=components['schemas']
const api=miniapp('customer')
const {context,phase,message}=api
const openHours=ref<S['BusinessHours']|null>(null),showHours=ref(false)
const change=appointmentActions(api,'customer')
const {busy:changeBusy,error:changeError,day:changeDay,time:changeTime,endDay:changeEndDay,endTime:changeEndTime}=change
const showReschedule=ref(false),replacePets=ref(false),changePets=ref<string[]>([]),changeItems=ref<Record<string,string>>({})
const ownAppointments=ref<S['AppointmentSummary'][] >([]),apptCursor=ref<string|null>(null)
const editing=ref<S['OwnerPet']|null>(null)
let apptSeq=0

const stores=ref<S['StoreBrief'][] >([]),shop=ref<S['StoreBrief'] | null>(null)

const inbox=messageInbox(api,()=>shop.value?.store_id)
const {visible:inboxVisible,busy:inboxBusy,important:inboxImportant,messages:inboxRows,
  selected:inboxSelected,cursor:inboxCursor,problem:inboxProblem}=inbox
const boardingRows=ref<S['CustomerBoarding'][] >([]), boardingCursor=ref<string|null>(null),boardingLoaded=ref(false)
const ownBoarding=ref<S['CustomerBoarding']|null>(null)
const boardingStatus={boarding:'寄养中',pending_settlement:'待结算',completed:'已完成',cancelled:'已取消'}
const boardingCareLabels={feeding:'喂食',walking:'遛狗',cage_cleaning:'清扫笼子',other:'其他'}
let boardingPage=0, boardingRead=0
const boardingName=(id:string)=>pets.value.find(p=>p.pet_id===id)?.pet_name||'我的宠物'
function clearBoardings(){
  boardingPage++;boardingRead++;boardingRows.value=[];boardingCursor.value=null;boardingLoaded.value=false;ownBoarding.value=null
  inbox.reset()
}
async function loadBoardings(more=false){
  const store=shop.value?.store_id,user=context.value?.platform_user_id,seq=++boardingPage
  if(!store || !user || (more && !boardingCursor.value))return
  try{
    const query=more?'?cursor='+encodeURIComponent(boardingCursor.value!):''
    const data=await api.call<S['CustomerBoardingList']>('/customer/stores/'+store+'/boardings'+query)
    if(seq!==boardingPage || shop.value?.store_id!==store || context.value?.platform_user_id!==user)return
    boardingRows.value=more?[...boardingRows.value,...data.items]:data.items
    boardingCursor.value=data.next_cursor;boardingLoaded.value=true
  }catch(e){if(seq===boardingPage)error.value=(e as Error).message}
}
async function readBoarding(id:string){
  const store=shop.value?.store_id,user=context.value?.platform_user_id,seq=++boardingRead
  if(!store || !user)return
  ownBoarding.value=null
  try{
    const row=await api.call<S['CustomerBoarding']>('/customer/stores/'+store+'/boardings/'+id)
    if(seq===boardingRead && shop.value?.store_id===store && context.value?.platform_user_id===user)ownBoarding.value=row
  }catch(e){if(seq===boardingRead)error.value=(e as Error).message}
}
async function jumpCustomerMessage(target:S['MessageTarget']){
  if(target.store_id!==shop.value?.store_id){error.value='请切换到关联门店查看。';return}
  switch(target.kind){
    case 'appointment': return readBack(target.appointment_id)
    case 'service': return readService(target.store_id,target.service_record_id)
    case 'boarding': return readBoarding(target.boarding_id)
    case 'order': return openBill(target.store_id,target.order_id)
  }
}
const pets=ref<S['OwnerPet'][] >([]),services=ref<S['PublicServiceItem'][] >([])
const appointment=ref<S['CustomerAppointmentDetail']|null>(null)
const linkedServices=ref<string[]>([])
const ownResult=ref<S['CustomerService']|null>(null)
const resultStore=ref('')
const ownBill=ref<S['CustomerOrder']|null>(null),billRows=ref<S['OrderListRow'][]>([])
const billServices=ref<string[]>([])
const billCursor=ref<string|null>(null),billsLoaded=ref(false)
const orderLabels={pending:'待处理',in_progress:'进行中',pending_settlement:'待结算',completed:'已完成',cancelled:'已取消',interrupted:'服务异常，已终止'}
const payLabels={unpaid:'未收款',paid:'已收款',waived:'已免单',partially_refunded:'部分退款',refunded:'已退款'}
let listRequest=0,billRequest=0
function clearBills(){
  listRequest++;billRequest++;ownBill.value=null;billServices.value=[];billRows.value=[];billCursor.value=null;billsLoaded.value=false
}
async function loadBills(more=false){
  const store=shop.value?.store_id,user=context.value?.platform_user_id
  if(!store || !user || (more && !billCursor.value))return
  const seq=++listRequest
  try{
    const query=more?'?cursor='+encodeURIComponent(billCursor.value!):''
    const data=await api.call<S['CustomerOrderList']>('/customer/stores/'+store+'/orders'+query)
    if(seq!==listRequest || shop.value?.store_id!==store || context.value?.platform_user_id!==user)return
    billRows.value=more?[...billRows.value,...data.items]:data.items;billCursor.value=data.next_cursor;billsLoaded.value=true
  }catch(e){if(seq===listRequest)error.value=(e as Error).message}
}
async function openBill(store:string,id:string){
  const seq=++billRequest,user=context.value?.platform_user_id
  if(!user || !store)return
  ownBill.value=null;billServices.value=[]
  try{
    const prefix='/customer/stores/'+store
    const {data,ids}=await api.detailWithServices<S['CustomerOrder']>(prefix+'/orders/'+id,prefix)
    if(seq===billRequest && context.value?.platform_user_id===user){ownBill.value=data;billServices.value=ids}
  }catch(e){if(seq===billRequest)error.value=(e as Error).message}
}
const resultStatus={pending:'待开始',in_progress:'服务中',completed:'已完成',cancelled:'服务异常，已终止',interrupted:'服务异常，已终止'}
const partNames={skin:'皮肤',ears:'耳朵',eyes:'眼睛',mouth:'口腔',nails:'趾甲',coat:'被毛',full_body:'全身'}
let target:{store:string,id:string}|null=null
onLoad((options:any)=>{
  if(options && /^[1-9][0-9]{0,19}$/.test(options.store_id) && /^[1-9][0-9]{0,19}$/.test(options.service_record_id))
    target={store:options.store_id,id:options.service_record_id}
})
let serviceRead=0
const viewAckFailed=ref(false),viewAckKey=actionKey()
async function acknowledgeResult(){
  const row=ownResult.value,store=resultStore.value, seq=serviceRead
  if(!row || row.service_customer_status!=='completed' || !row.service_result_version || !store)return
  const path='/customer/stores/'+store+'/service-records/'+row.service_record_id+'/viewed'
  const body={service_result_version:row.service_result_version}
  try{
    await api.call<S['Ack']>(path,'POST',body,viewAckKey([path,body]))
    if(seq===serviceRead)viewAckFailed.value=false
  }catch(e){if(seq===serviceRead)viewAckFailed.value=true}
}
async function readService(store:string,id:string){
  const seq=++serviceRead
  const user=context.value?.platform_user_id
  if(!user)return
  ownResult.value=null;viewAckFailed.value=false
  try{
    const row=await api.call<S['CustomerService']>('/customer/stores/'+store+'/service-records/'+id)
    if(seq===serviceRead && context.value?.platform_user_id===user){
      ownResult.value=row;resultStore.value=store
      await nextTick()
      if(seq===serviceRead && context.value?.platform_user_id===user)await acknowledgeResult()
    }
  }catch(e){error.value=(e as Error).message}
}
const day=ref(''),time=ref(''),endDay=ref(''),endTime=ref(''),note=ref('')
const petName=ref(''),petType=ref('dog'),breed=ref(''),kind=ref('wash'),adding=ref(false),busy=ref(false),error=ref('')
const selected=ref<string[]>([]),choices=ref<Record<string,string>>({})
const speciesName:Record<string,string>={dog:'狗',cat:'猫',other:'其他'}
const types:Record<string,string>={wash:'洗护',groom:'美容',boarding:'寄养'}
const options=computed(()=>services.value.filter(s=>s.service_category===kind.value))
const chosen=computed(()=>pets.value.filter(p=>selected.value.includes(p.pet_id)))
const revisionServices=computed(()=>services.value.filter(s=>s.service_category===appointment.value?.appointment_type))
const revisedPets=computed(()=>pets.value.filter(p=>changePets.value.includes(p.pet_id)))
const apptEditable=computed(()=>!!appointment.value && ['pending','confirmed','awaiting_customer','awaiting_store'].includes(appointment.value.appointment_status))
function revisionLabel(id:string){
  const key=changeItems.value[id]
  return revisionServices.value.find(s=>s.service_item_id===key)?.service_item_name || (key?'保留原项目':'选择项目')
}
function beginReschedule(){
  const row=appointment.value
  if(!row)return
  showReschedule.value=!showReschedule.value
  if(showReschedule.value){
    change.setDates(row);replacePets.value=false;changePets.value=row.items.map(x=>x.pet_id)
    changeItems.value=Object.fromEntries(row.items.filter(x=>x.service_item_id).map(x=>[x.pet_id,x.service_item_id!]))
  }
}
async function appointmentAction(action:string){
  const row=appointment.value
  if(!row)return
  let items: {pet_id:string,service_item_id?:string}[]|undefined
  if(action==='reschedule-proposals' && replacePets.value){
    if(!changePets.value.length || (row.appointment_type!=='boarding' && changePets.value.some(p=>!changeItems.value[p]))){
      changeError.value='请选择宠物及对应服务项目。';return
    }
    items=changePets.value.map(p=>({pet_id:p,...(row.appointment_type==='boarding'?{}:{service_item_id:changeItems.value[p]})}))
  }
  await change.submit(row,row.store_id,action,async()=>{await readBack();await loadOwnAppointments()},items)
}
async function cancelAppointment(){
  if((await uni.showModal({title:'取消这笔预约？'})).confirm)await appointmentAction('cancel')
}
async function loadOwnAppointments(more=false){
  const store=shop.value?.store_id,user=context.value?.platform_user_id
  if(!store || !user || (more && !apptCursor.value))return
  const seq=++apptSeq
  try{
    const result=await api.call<S['AppointmentList']>('/customer/stores/'+store+'/appointments'+(more?'?cursor='+encodeURIComponent(apptCursor.value!):''))
    if(seq!==apptSeq || context.value?.platform_user_id!==user || store!==shop.value?.store_id)return
    ownAppointments.value=more?[...ownAppointments.value,...result.items]:result.items;apptCursor.value=result.next_cursor
  }catch(e){if(seq===apptSeq)error.value=(e as Error).message}
}
function editPet(row:S['OwnerPet']){
  editing.value=row;adding.value=true;petName.value=row.pet_name;petType.value=row.pet_type;breed.value=row.pet_breed || ''
}
function resetPetForm(){
  editing.value=null;adding.value=false;petName.value='';breed.value='';petType.value='dog'
}
const petKey=actionKey(),bookingKey=actionKey()
let shopLoad=0,loadedUser=''
function serviceLabel(pet:string){
  const item=options.value.find(s=>s.service_item_id===choices.value[pet])
  return item ? item.service_item_name+'　¥'+item.reference_price : '选择服务项目'
}
function setType(e:any){kind.value=['wash','groom','boarding'][Number(e.detail.value)];choices.value={}}
async function loadShop(id:string){
  if(shop.value?.store_id!==id){clearBoardings();clearBills();serviceRead++;ownResult.value=null;apptSeq++;apptCursor.value=null;ownAppointments.value=[]}
  const version=++shopLoad
  shop.value=null;services.value=[];choices.value={}
  const [store,items,hours]=await Promise.all([api.call<S['StoreBrief']>('/stores/'+id),
    api.all<S['PublicServiceItem']>('/stores/'+id+'/appointment-services'),api.call<S['BusinessHours']>('/stores/'+id+'/business-hours')])
  if(version===shopLoad){shop.value=store;services.value=items;openHours.value=hours}
}
async function chooseStore(e:any){try{await loadShop(stores.value[Number(e.detail.value)].store_id)}catch(e){error.value=(e as Error).message}}
function receipt(){return 'newpet:customer:last-appointment:'+context.value?.platform_user_id}
async function readBack(apptId?:string){
  if(!context.value)return
  const user=context.value.platform_user_id
  const refId=apptId?{store:shop.value?.store_id,id:apptId}:uni.getStorageSync(receipt())
  if(!refId?.store || !refId?.id)return
  try{
    const {data:current,ids}=await api.detailWithServices<S['CustomerAppointmentDetail']>('/customer/stores/'+refId.store+'/appointments/'+refId.id,'/customer/stores/'+refId.store)
    if(context.value?.platform_user_id===user){appointment.value=current;linkedServices.value=ids;showReschedule.value=false;uni.setStorageSync(receipt(),refId)}
  }catch(e){error.value=(e as Error).message}
}
async function loadPrivate(){
  const id=context.value?.platform_user_id
  if(!id)return
  if(id!==loadedUser){
    selected.value=[];petName.value='';breed.value='';note.value='';choices.value={};loadedUser=id
  }
  const rows=await api.all<S['OwnerPet']>('/customer/pets')
  if(id!==context.value?.platform_user_id)return
  pets.value=rows;await readBack();if(target)await readService(target.store,target.id)
}
async function safe(task:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await task()}catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
async function refresh(){
  error.value=''
  const catalog=async()=>{
    const list=await api.all<S['StoreBrief']>('/stores')
    stores.value=list
    const id=list.find(s=>s.store_id===shop.value?.store_id)?.store_id || list[0]?.store_id
    if(id)await loadShop(id);else {shop.value=null;services.value=[]}
  }
  try{await Promise.all([catalog(),api.boot().then(loadPrivate)])}catch(e){error.value=(e as Error).message}
}
async function login(){await safe(async()=>{await api.login();await loadPrivate()})}
async function phone(code:string){await safe(async()=>{await api.phone(code);await loadPrivate()})}
async function rebind(){await safe(async()=>{await api.rebind();await loadPrivate()})}
async function signOut(){await safe(api.logout)}
watch(phase,p=>{if(p!=='ready'){clearBoardings();clearBills();resetPetForm();apptSeq++;ownAppointments.value=[];apptCursor.value=null;serviceRead++;pets.value=[];appointment.value=null;linkedServices.value=[];ownResult.value=null}})
function savePet(){return safe(async()=>{
  const body={pet_name:petName.value.trim(),pet_type:petType.value,...(breed.value.trim()?{pet_breed:breed.value.trim()}:{})}
  if(!body.pet_name)throw new Error('请填写宠物昵称。')
  const row=editing.value
  const payload=row?{...body,row_version:row.row_version,pet_breed:breed.value.trim() || null}:body
  const path='/customer/pets'+(row?'/'+row.pet_id:'')
  const pet=await api.call<S['OwnerPet']>(path,row?'PATCH':'POST',payload,petKey([path,payload]))
  petKey([path,payload],true);resetPetForm()
  await loadPrivate();selected.value=[...new Set([...selected.value,pet.pet_id])]
})}
function submit(){return safe(async()=>{
  if(!shop.value || !chosen.value.length || !day.value || !time.value)throw new Error('请选择宠物及到店时间。')
  if(kind.value!=='boarding' && chosen.value.some(p=>!options.value.some(s=>s.service_item_id===choices.value[p.pet_id]))) throw new Error('请为每只宠物选择服务项目。')
  if(kind.value==='boarding' && (!endDay.value || !endTime.value))throw new Error('请选择离店时间。')
  const body={appointment_type:kind.value,requested_start_at:day.value+'T'+time.value+':00+08:00',
    items:chosen.value.map(p=>({pet_id:p.pet_id,...(kind.value!=='boarding'?{service_item_id:choices.value[p.pet_id]}:{})})),
    ...(kind.value==='boarding'?{boarding_checkout_at:endDay.value+'T'+endTime.value+':00+08:00'}:{}),
    ...(note.value.trim()?{special_request:note.value.trim()}:{})}
  const store=shop.value.store_id
  const result=await api.call<S['AppointmentSummary']>('/customer/stores/'+store+'/appointments','POST',body,bookingKey({store,body}))
  uni.setStorageSync(receipt(),{store,id:result.appointment_id});bookingKey({store,body},true)
  selected.value=[];note.value='';await readBack()
  uni.showToast({title:'已提交，等待门店确认',icon:'none'})
})}
onShow(refresh)
</script>
<style src="../../../../shared/k2.css"></style>
