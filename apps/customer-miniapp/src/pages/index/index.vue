<template>
  <view class="screen">
    <view class="card">
      <view class="heading">预约门店</view>
      <picker :range="stores" range-key="store_name" @change="chooseStore">
        {{ shop?.store_name || '选择门店' }}
      </picker>
      <text v-if="shop">{{ shop.store_address }}</text>
      <button class="secondary" @click="refresh">刷新</button>
    </view>
    <K2Login :phase="phase" :message="message" @login="login" @phone="phone" @retry="refresh"/>
    <template v-if="phase==='ready'">
      <view v-if="context?.staff_context" class="card">你在门店有经营身份，可从店员小程序进入工作台。</view>
      <view class="card">
        <view class="heading">我的宠物</view>
        <view v-for="pet in pets" :key="pet.pet_id" class="row">{{ pet.pet_name }} · {{ pet.pet_breed || speciesName[pet.pet_type] }}</view>
        <button class="secondary" @click="adding=!adding">{{ adding?'收起':'新增宠物' }}</button>
        <view v-if="adding">
          <input v-model="petName" placeholder="宠物昵称" maxlength="64"/>
          <picker :range="['狗','猫','其他']" @change="petType=['dog','cat','other'][$event.detail.value]">{{ speciesName[petType] }}</picker>
          <input v-model="breed" placeholder="品种（选填）" maxlength="64"/>
          <button :disabled="busy" @click="savePet">保存宠物</button>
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
      <view v-if="appointment" class="card">
        <view class="heading">我的预约</view>
        <view>{{ statusLabel(appointment.appointment_status) }} · {{ types[appointment.appointment_type] }}</view>
        <view>到店时间　{{ displayTime(appointment.confirmed_start_at || appointment.requested_start_at) }}</view>
        <button class="secondary" v-for="(id,index) in linkedServices" :key="id" @click="readService(appointment.store_id,id)">查看服务{{ linkedServices.length>1?' '+(index+1):'' }}</button>
        <button class="secondary" @click="readBack">查看最新状态</button>
      </view>
      <view v-if="ownResult" class="card">
        <view class="heading">{{ pets.find(p=>p.pet_id===ownResult.pet_id)?.pet_name || '宠物' }}的服务</view>
        <view>{{resultStatus[ownResult.service_customer_status]}}</view>
        <view v-if="ownResult.service_summary">{{ownResult.service_summary}}</view>
        <view v-for="photo in ownResult.media" :key="photo.comparison_group+photo.media_stage">{{partNames[photo.comparison_group]}} · {{photo.media_stage==='before'?'洗前':'洗后'}}照片已记录</view>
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
        <button class="secondary" @click="openBill(ownBill.order.store_id,ownBill.order.order_id)">刷新原单</button>
      </view>
    </template>
    <text class="notice" v-if="error">{{ error }}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,watch} from 'vue'
import {onShow,onLoad} from '@dcloudio/uni-app'
import type {components} from '../../api-types'
import K2Login from '../../components/K2Login.vue'
import {miniapp,actionKey,displayTime,statusLabel} from '../../../../shared/k2'
type S=components['schemas']
const api=miniapp('customer')
const {context,phase,message}=api
const stores=ref<S['StoreBrief'][] >([]),shop=ref<S['StoreBrief'] | null>(null)
const pets=ref<S['OwnerPet'][] >([]),services=ref<S['PublicServiceItem'][] >([])
const appointment=ref<S['CustomerAppointmentDetail']|null>(null)
const linkedServices=ref<string[]>([])
const ownResult=ref<S['CustomerService']|null>(null)
const resultStore=ref('')
const ownBill=ref<S['CustomerOrder']|null>(null),billRows=ref<S['OrderListRow'][]>([])
const billCursor=ref<string|null>(null),billsLoaded=ref(false)
const orderLabels={pending:'待处理',in_progress:'进行中',pending_settlement:'待结算',completed:'已完成',cancelled:'已取消',interrupted:'服务异常，已终止'}
const payLabels={unpaid:'未收款',paid:'已收款',waived:'已免单',partially_refunded:'部分退款',refunded:'已退款'}
let listRequest=0,billRequest=0
function clearBills(){
  listRequest++;billRequest++;ownBill.value=null;billRows.value=[];billCursor.value=null;billsLoaded.value=false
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
  ownBill.value=null
  try{
    const data=await api.call<S['CustomerOrder']>('/customer/stores/'+store+'/orders/'+id)
    if(seq===billRequest && context.value?.platform_user_id===user)ownBill.value=data
  }catch(e){if(seq===billRequest)error.value=(e as Error).message}
}
const resultStatus={pending:'待开始',in_progress:'服务中',completed:'已完成',cancelled:'已取消',interrupted:'服务异常，已终止'}
const partNames={skin:'皮肤',ears:'耳朵',eyes:'眼睛',mouth:'口腔',nails:'趾甲',coat:'被毛',full_body:'全身'}
let target:{store:string,id:string}|null=null
onLoad((options:any)=>{
  if(options && /^[1-9][0-9]{0,19}$/.test(options.store_id) && /^[1-9][0-9]{0,19}$/.test(options.service_record_id))
    target={store:options.store_id,id:options.service_record_id}
})
let serviceRead=0
async function readService(store:string,id:string){
  const seq=++serviceRead
  const user=context.value?.platform_user_id
  if(!user)return
  ownResult.value=null
  try{
    const row=await api.call<S['CustomerService']>('/customer/stores/'+store+'/service-records/'+id)
    if(seq===serviceRead && context.value?.platform_user_id===user){ownResult.value=row;resultStore.value=store}
  }catch(e){error.value=(e as Error).message}
}
const day=ref(''),time=ref(''),endDay=ref(''),endTime=ref(''),note=ref('')
const petName=ref(''),petType=ref('dog'),breed=ref(''),kind=ref('wash'),adding=ref(false),busy=ref(false),error=ref('')
const selected=ref<string[]>([]),choices=ref<Record<string,string>>({})
const speciesName:Record<string,string>={dog:'狗',cat:'猫',other:'其他'}
const types:Record<string,string>={wash:'洗护',groom:'美容',boarding:'寄养'}
const options=computed(()=>services.value.filter(s=>s.service_category===kind.value))
const chosen=computed(()=>pets.value.filter(p=>selected.value.includes(p.pet_id)))
const petKey=actionKey(),bookingKey=actionKey()
let shopLoad=0,loadedUser=''
function serviceLabel(pet:string){
  const item=options.value.find(s=>s.service_item_id===choices.value[pet])
  return item ? item.service_item_name+'　¥'+item.reference_price : '选择服务项目'
}
function setType(e:any){kind.value=['wash','groom','boarding'][Number(e.detail.value)];choices.value={}}
async function loadShop(id:string){
  if(shop.value?.store_id!==id){clearBills();serviceRead++;ownResult.value=null}
  const version=++shopLoad
  shop.value=null;services.value=[];choices.value={}
  const [store,items]=await Promise.all([api.call<S['StoreBrief']>('/stores/'+id),api.all<S['PublicServiceItem']>('/stores/'+id+'/appointment-services')])
  if(version===shopLoad){shop.value=store;services.value=items}
}
async function chooseStore(e:any){try{await loadShop(stores.value[Number(e.detail.value)].store_id)}catch(e){error.value=(e as Error).message}}
function receipt(){return 'newpet:customer:last-appointment:'+context.value?.platform_user_id}
async function readBack(){
  if(!context.value)return
  const user=context.value.platform_user_id, refId=uni.getStorageSync(receipt())
  if(!refId?.store || !refId?.id)return
  try{
    const {data:current,ids}=await api.appointmentDetail<S['CustomerAppointmentDetail']>('/customer/stores/'+refId.store+'/appointments/'+refId.id,'/customer/stores/'+refId.store)
    if(context.value?.platform_user_id===user){appointment.value=current;linkedServices.value=ids}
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
watch(phase,p=>{if(p!=='ready'){clearBills();serviceRead++;pets.value=[];appointment.value=null;linkedServices.value=[];ownResult.value=null}})
function savePet(){return safe(async()=>{
  const body={pet_name:petName.value.trim(),pet_type:petType.value,...(breed.value.trim()?{pet_breed:breed.value.trim()}:{})}
  if(!body.pet_name)throw new Error('请填写宠物昵称。')
  const pet=await api.call<S['OwnerPet']>('/customer/pets','POST',body,petKey(body))
  petKey(body,true);adding.value=false;petName.value='';breed.value=''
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
