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
      </view>
    </template>
    <view class="card" v-else-if="phase==='ready'">当前账号没有有效门店身份。</view>
    <text v-if="error" class="notice">{{ error }}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,watch} from 'vue'
import {onShow} from '@dcloudio/uni-app'
import K2Login from '../../components/K2Login.vue'
import {miniapp,actionKey,displayTime,statusLabel} from '../../../../shared/k2'
import type {components} from '../../api-types'
type S=components['schemas']
const api=miniapp('staff')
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
    error.value='';detail.value=null
    const row=await api.call<S['StaffAppointmentDetail']>('/staff/appointments/'+id)
    if(seq===detailRequest && context.value?.staff_context)detail.value=row
  }catch(e){error.value=(e as Error).message}
}
async function refresh(){error.value='';await api.boot();await load()}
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
watch(phase,p=>{if(p!=='ready'){revision++;detailRequest++;appointments.value=[];detail.value=null;serviceNames.value={}}})
onShow(refresh)
</script>
<style src="../../../../shared/k2.css"></style>
