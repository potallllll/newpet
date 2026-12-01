<template>
  <view class="screen">
    <K2Login :phase="phase" :message="message" @login="login" @phone="phone" @retry="refresh"/>
    <template v-if="phase==='ready' && context?.staff_context">
      <view class="card">
        <view class="heading">预约管理</view>
        <picker :range="labels" @change="switchView">{{ labels[views.indexOf(view)] }}</picker>
        <picker :range="typeLabels" @change="filterType">预约类型　{{ typeLabels[typeKeys.indexOf(typeFilter)] }}</picker>
        <picker mode="date" :value="dateFilter" @change="filterDate">预约日期　{{ dateFilter || (view==='day_slots'?'今天':'全部日期') }}</picker>
        <button class="secondary" v-if="dateFilter" @click="dateFilter='';load()">清除日期</button>
        <button class="secondary" @click="refresh">刷新预约</button>
        <view v-for="item in appointments" :key="item.appointment_id" class="row" @click="open(item.appointment_id)">
          {{ displayTime(item.confirmed_start_at || item.requested_start_at) }}　{{ item.customer_name }} · {{ item.items.map(p=>p.pet_name).join('、') }}
        </view>
        <text v-if="!loading && !error && !appointments.length">暂无此类预约</text>
      </view>
      <view v-if="detail" class="card">
        <view class="heading">{{ detail.customer_name }}的预约</view>
        <view>{{ statusLabel(detail.appointment_status) }} · {{ displayTime(detail.requested_start_at) }}</view>
        <view v-if="detail.boarding_checkout_at">预计离店　{{ displayTime(detail.boarding_checkout_at) }}</view>
        <view v-for="pet in detail.items" :key="pet.pet_id" class="row">
          {{ pet.pet_name }} · {{ pet.pet_breed || petTypes[pet.pet_type] }} · {{ pet.service_item_id ? serviceNames[pet.service_item_id] || '项目 '+pet.service_item_id : '寄养' }}
        </view>
        <view v-if="detail.customer_contact_mobile" class="row" @click="dial">电话　{{ detail.customer_contact_mobile }}</view>
        <view v-if="detail.customer_contact_wechat">微信　{{ detail.customer_contact_wechat }}</view>
        <view v-if="detail.special_request">本次要求　{{ detail.special_request }}</view>
        <view v-if="detail.appointment_status==='pending'">共享提醒暂不可用，可继续。</view>
        <button v-if="detail.appointment_status==='pending'" :disabled="busy" @click="confirm">确认预约</button>
        <button v-if="detail.appointment_status==='confirmed' && detail.appointment_type!=='boarding' && !serviceIds.length" :disabled="serviceBusy" @click="convertVisit">到店转服务单</button>
        <button v-for="(id,index) in serviceIds" :key="id" class="secondary" :disabled="serviceBusy" @click="selectService(id)">{{detail.items[index]?.pet_name || '宠物'}} · 查看服务</button>
      </view>
      <view v-if="detail && service" class="card">
        <view class="heading">{{service.service_type==='groom'?'美容':'洗护'}} · {{serviceStatus[service.service_internal_status]}}</view>
        <view v-for="part in parts" :key="part.key" class="row">
          <picker v-if="service.service_internal_status==='not_started'" :range="part.tags" @change="work.choose(part.key,Number($event.detail.value))">
            {{part.label}}　{{checkLabel(part.key)}}
          </picker>
          <text v-else>{{part.label}}　{{checkLabel(part.key)}}</text>
          <input v-if="service.service_internal_status==='not_started' && checks[part.key]" v-model="checks[part.key].note" maxlength="500" :placeholder="checks[part.key].result==='no_obvious_issue'?'说明（选填）':'检查情况（必填）'"/>
          <text v-else-if="checks[part.key]?.note">{{checks[part.key].note}}</text>
        </view>
        <view v-if="hasFlags">主人决定　{{decision==='continue'?'同意继续':decision==='stop'?'停止':'请选择'}}</view>
        <picker v-if="hasFlags && service.service_internal_status==='not_started'" :range="['同意继续','停止']" @change="decision=Number($event.detail.value)===0?'continue':'stop'">选择主人决定</picker>
        <button v-if="service.service_internal_status==='not_started'" :disabled="serviceBusy" @click="work.change(true)">开始服务</button>
        <template v-if="service.service_internal_status==='in_progress'">
          <picker :range="['未发现新增异常','有新增异常']" @change="abnormal=Number($event.detail.value)===1">复检　{{abnormal===null?'请选择':abnormal?'有新增异常':'无新增异常'}}</picker>
          <textarea v-if="abnormal" v-model="postNote" maxlength="500" placeholder="新增异常说明"/>
          <textarea v-model="serviceSummary" maxlength="2500" placeholder="服务小结（选填）"/>
          <button :disabled="serviceBusy" @click="work.change(false)">完成服务</button>
        </template>
        <view v-if="service.service_internal_status==='completed'">复检　{{abnormal?'有新增异常':'无新增异常'}}　{{postNote}}<view v-if="serviceSummary">{{serviceSummary}}</view></view>
        <button v-if="service.service_internal_status==='completed'" class="secondary" :disabled="payBusy" @click="cashier.open(service.order_id)">查看原单与收款</button>
        <view v-if="bill && settlement && bill.order.order_id===service.order_id">
          <view class="heading">订单 {{bill.order.order_id}}</view>
          <view>应收 ¥{{settlement.final_receivable_amount}}　实收 ¥{{settlement.paid_amount}}</view>
          <template v-if="settlement.settlement_status==='pending' && bill.order.customer_visible_status==='pending_settlement'">
            <view>本单实收（元）</view>
            <input type="digit" v-model="receivedAmount" placeholder="填写本单实收" maxlength="20"/>
            <picker :range="methodLabels" :value="method<0?0:method" @change="method=Number($event.detail.value)">实际收款渠道　{{methodLabels[method] || '请选择'}}</picker>
            <picker mode="date" :value="payDay" @change="payDay=$event.detail.value">实际收款日期　{{payDay}}</picker>
            <picker mode="time" :value="payTime" @change="payTime=$event.detail.value">实际收款时间　{{payTime}}</picker>
            <button :disabled="payBusy" @click="cashier.record()">登记已收款 ¥{{settlement.final_receivable_amount}}</button>
          </template>
          <view v-else-if="settlement.settled_at">已结算　{{displayTime(settlement.settled_at)}}</view>
          <view v-else>待本单服务完成后收款</view>
        </view>
        <text v-if="payError" class="notice">{{payError}}</text>
        <view class="heading">洗护前后照片（选填）</view>
        <view v-for="part in photoParts" :key="part.key" class="row">
          <text>{{part.label}}</text>
          <view v-for="side in stages" :key="side">
            <text>{{side==='before'?'洗前':'洗后'}}　{{photoSlot(part.key,side)}}</text>
            <template v-if="service.service_internal_status==='not_started' || service.service_internal_status==='in_progress'">
              <button class="secondary" size="mini" :disabled="serviceBusy" @click="work.choosePhoto(part.key,side)">选图</button>
              <button v-if="photoDrafts[service.service_record_id]?.[part.key+':'+side]" class="secondary" size="mini" :disabled="serviceBusy" @click="work.removePhoto(part.key,side)">移除</button>
            </template>
          </view>
        </view>
      </view>
    </template>
    <view class="card" v-else-if="phase==='ready'">当前账号没有有效门店身份。</view>
    <text v-if="serviceError" class="notice">{{ serviceError }}</text>
    <text v-if="error" class="notice">{{ error }}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,watch,computed} from 'vue'
import {onShow} from '@dcloudio/uni-app'
import K2Login from '../../components/K2Login.vue'
import {miniapp,actionKey,displayTime,statusLabel} from '../../../../shared/k2'
import type {components} from '../../api-types'
import {settlementWork,methodLabels} from './settlement'
import {serviceWork,parts,photoParts} from './service'
type S=components['schemas']
const api=miniapp('staff')
const cashier=settlementWork(api)
const {order:bill,current:settlement,day:payDay,time:payTime,amount:receivedAmount,method,busy:payBusy,error:payError}=cashier
const work=serviceWork(api)
const stages=['before','after'] as const
const {record:service,photoDrafts,services:serviceIds,checks,decision,abnormal,note:postNote,summary:serviceSummary,error:serviceError,busy:serviceBusy}=work
const hasFlags=computed(()=>Object.values(checks.value).some(c=>c.result!=='no_obvious_issue'))
const serviceStatus={not_started:'待开始',in_progress:'服务中',completed:'已完成',interrupted:'已中止',cancelled:'已取消'}
function checkLabel(part:string){return checks.value[part]?.tags?.join('、') || ({no_obvious_issue:'未见明显异常',abnormal:'异常',unable_to_check:'无法检查'} as Record<string,string>)[checks.value[part]?.result] || '请选择'}
function photoSlot(part:string,side:string){if(service.value && photoDrafts.value[service.value.service_record_id]?.[part+':'+side])return '已选，待提交';return service.value?.media.some(p=>p.comparison_group===part && p.media_stage===side)?'已记录':'暂无'}
async function convertVisit(){
  const visit=detail.value
  if(!visit)return
  await work.convert(visit)
  const failure=serviceError.value
  if(failure && detail.value?.appointment_id===visit.appointment_id){
    await open(visit.appointment_id)
    if(!serviceIds.value.length)serviceError.value=failure
  }
}
async function selectService(id:string){try{await work.openService(id)}catch(e){error.value=(e as Error).message}}
const {phase,context,message}=api
const appointments=ref<S['StaffAppointmentSummary'][] >([]),detail=ref<S['StaffAppointmentDetail']|null>(null)
const error=ref(''),busy=ref(false),loading=ref(true),view=ref('pending'),serviceNames=ref<Record<string,string>>({})
const labels=['待处理','已确认','今日时段','历史预约'],views=['pending','confirmed','day_slots','history']
const petTypes:Record<string,string>={dog:'狗',cat:'猫',other:'其他'}
const key=actionKey()
const dateFilter=ref(''),typeFilter=ref('')
const typeLabels=['全部','洗护','美容','寄养'],typeKeys=['','wash','groom','boarding']
let revision=0,detailRequest=0
async function load(){
  const member=context.value?.staff_context
  if(!member)return
  const version=++revision;loading.value=true
  try{
    const [rows,services]=await Promise.all([
      api.all<S['StaffAppointmentSummary']>('/staff/appointments?view='+view.value
        +(dateFilter.value?'&business_date='+dateFilter.value:'')+(typeFilter.value?'&appointment_type='+typeFilter.value:'')),
      api.all<S['PublicServiceItem']>('/stores/'+member.store_id+'/appointment-services')])
    if(version===revision && context.value?.staff_context?.staff_id===member.staff_id){
      appointments.value=rows;serviceNames.value=Object.fromEntries(services.map(item=>[item.service_item_id,item.service_item_name]))
    }
  }catch(e){error.value=(e as Error).message}finally{if(version===revision)loading.value=false}
}
async function open(id:string){
  const seq=++detailRequest
  try{
    error.value='';detail.value=null;work.reset();cashier.reset()
    const {data:row,ids}=await api.appointmentDetail<S['StaffAppointmentDetail']>('/staff/appointments/'+id,'/staff')
    if(seq===detailRequest && context.value?.staff_context){detail.value=row;await work.appointment(id,ids)}
  }catch(e){error.value=(e as Error).message}
}
async function refresh(){
  const previous=context.value?.staff_context
  error.value='';await api.boot()
  const current=context.value?.staff_context
  if(!current || previous?.staff_id!==current.staff_id || previous?.store_id!==current.store_id)clearPrivate()
  await load()
}
async function login(){await api.login();await load()}
async function phone(code:string){await api.phone(code);await load()}
function switchView(e:any){detailRequest++;detail.value=null;appointments.value=[];view.value=views[Number(e.detail.value)];error.value='';load()}
function filterType(e:any){typeFilter.value=typeKeys[Number(e.detail.value)];detailRequest++;detail.value=null;load()}
function filterDate(e:any){dateFilter.value=e.detail.value;detailRequest++;detail.value=null;load()}
function dial(){if(detail.value?.customer_contact_mobile)uni.makePhoneCall({phoneNumber:detail.value.customer_contact_mobile})}
async function confirm(){
  if(busy.value || !detail.value)return
  busy.value=true;error.value=''
  const {appointment_id:id,appointment_version:version}=detail.value
  try{
    await api.call('/staff/appointments/'+id+'/confirm','POST',{appointment_version:version},key([id,version]))
    await open(id);await load()
  }catch(e){
    const message=(e as Error).message
    await open(id);error.value=message
  }finally{busy.value=false}
}
function clearPrivate(){cashier.reset();work.reset();revision++;detailRequest++;appointments.value=[];detail.value=null;serviceNames.value={}}
watch(phase,p=>{if(p!=='ready' && p!=='checking')clearPrivate()})
onShow(refresh)
</script>
<style src="../../../../shared/k2.css"></style>
