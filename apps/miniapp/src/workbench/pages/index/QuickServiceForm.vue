<template>
  <view class="quick-service np-widget">
    <template v-if="pending">
      <text>上次开单尚未确认，请先核实原单，不要重复开单。</text>
      <button class="np-action np-primary" :disabled="busy" @click="run(()=>submit(false))">核实上次开单</button>
    </template>
    <template v-else-if="!blocked">
    <picker class="np-field np-picker" :range="customers" range-key="customer_name" @change="selectCustomer(customers[Number($event.detail.value)]?.customer_id)">
      选择本店顾客　{{selected?.customer_name || '请选择'}}
    </picker>
    <input aria-label="搜索本店顾客" class="np-field" v-model="query" placeholder="搜索本店顾客"/>
    <button class="secondary np-action np-secondary" :disabled="busy" @click="run(search)">查询顾客</button>
    <template v-if="mode==='temporary' && !selected">
      <input aria-label="临时顾客称呼" class="np-field" v-model="draft.name" placeholder="临时顾客称呼"/>
      <input aria-label="手机号" class="np-field" v-model="draft.mobile" placeholder="手机号"/>
      <input aria-label="微信号" class="np-field" v-model="draft.wechat" placeholder="微信号"/>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="run(createCustomer)">新增临时顾客</button>
    </template>
    <template v-if="selected">
      <view v-for="pet in selected.pets" :key="pet.pet_id" class="row np-row">
        <button class="secondary np-action np-secondary" :disabled="busy" @click="togglePet(pet.pet_id)">
          {{draft.pets[pet.pet_id]?'移出本单':'加入本单'}} · {{pet.pet_name}}
        </button>
        <template v-if="draft.pets[pet.pet_id]">
          <view>{{pet.pet_name}} · {{pet.pet_breed?.trim() || '品种待补齐'}}</view>
          <input aria-label="补齐品种（不明确可填不详）" class="np-field" v-if="!pet.pet_breed?.trim()" v-model="draft.pets[pet.pet_id].breed"
            placeholder="补齐品种（不明确可填不详）" maxlength="64"/>
          <picker class="np-field np-picker" :range="categories" @change="chooseCategory(pet.pet_id,$event.detail.value)">
            服务类型　{{labels[draft.pets[pet.pet_id].category]}}
          </picker>
          <picker class="np-field np-picker" :range="options(pet.pet_id)" range-key="service_item_name" @change="chooseItem(pet.pet_id,$event.detail.value)">
            服务项目　{{caption(pet.pet_id)}}
          </picker>
          <input aria-label="本次开单价（元）" class="np-field" v-model="draft.pets[pet.pet_id].price" type="digit" placeholder="本次开单价（元）" maxlength="20"/>
          <view v-for="part in inspections(pet.pet_id)" :key="part.key" class="row np-row">
            <picker class="np-field np-picker" :range="part.tags" @change="chooseCheck(pet.pet_id,part.key,part.tags,Number($event.detail.value))">
              {{part.label}}　{{draft.pets[pet.pet_id].checks[part.key]?.tags?.[0] || '请选择'}}
            </picker>
            <input class="np-field" v-if="draft.pets[pet.pet_id].checks[part.key]" v-model="draft.pets[pet.pet_id].checks[part.key].note"
              maxlength="500" :placeholder="draft.pets[pet.pet_id].checks[part.key].result==='no_obvious_issue'?'说明（选填）':'检查情况（必填）'"/>
          </view>
          <picker class="np-field np-picker" v-if="hasFinding(pet.pet_id)" :range="decisions" @change="draft.pets[pet.pet_id].decision=decisions[Number($event.detail.value)]">
            主人决定　{{draft.pets[pet.pet_id].decision || '请选择'}}
          </picker>
        </template>
      </view>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="addingPet=!addingPet">新增宠物</button>
      <template v-if="addingPet">
        <input aria-label="宠物昵称" class="np-field" v-model="draft.petName" placeholder="宠物昵称"/>
        <picker class="np-field np-picker" :range="petTypes" @change="draft.petType=Number($event.detail.value)">宠物类型　{{petTypes[draft.petType]}}</picker>
        <input aria-label="品种（不明确可填不详）" class="np-field" v-model="draft.petBreed" placeholder="品种（不明确可填不详）"/>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="run(createPet)">保存宠物</button>
      </template>
      <template v-if="matches.length">
        <view>本次可能已有预约，请核对。</view>
        <button v-for="row in matches" :key="row.appointment_id" class="secondary np-action np-secondary" :disabled="busy"
          @click="leaveForAppointment(row.appointment_id)">查看原预约 · {{displayTime(row.confirmed_start_at || row.requested_start_at)}}</button>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="run(()=>submit(true))">确认是另一次服务并开单</button>
      </template>
      <button class="np-action np-primary" v-else :disabled="busy" @click="run(()=>submit(false))">开单并开始服务</button>
    </template>
    </template>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
  </view>
</template>

<script setup lang="ts">
import {onBeforeUnmount, onMounted, ref, shallowRef} from 'vue'
import type {components} from '../../api-types'
import {actionKey, rejectedWrite, displayTime, miniapp} from '../../../../../shared/k2'
import {careTags, parts, matchesServiceOrder} from './service'
import {moneyValue} from './settlement'

type S=components['schemas']
type PetDraft={category:S['ServiceCategory'],item:string,price:string,checks:Record<string,S['Inspection']>,decision:string,breed?:string}
type Draft={customer:string,pets:Record<string,PetDraft>,name:string,mobile:string,wechat:string,petName:string,petType:number,petBreed:string}
type Pending={key:string,body:S['QuickOrder']}
const props=defineProps<{api:ReturnType<typeof miniapp>,mode:'temporary'|'member',initialCustomerId?:string}>()
const emit=defineEmits<{(e:'created',value:S['StaffOrder']):void,(e:'appointment',id:string):void}>()
const categories=['洗护','美容','其他'],kinds=['wash','groom','other'] as const
const labels={wash:'洗护',groom:'美容',other:'其他'}
const petTypes=['狗','猫','其他'],species=['dog','cat','other'] as const
const decisions=['同意继续','停止']
const staff=props.api.context.value?.staff_context
const cache='newpet:quick:'+staff?.store_id+':'+staff?.staff_id+':'+props.mode
const blank:Draft={customer:'',pets:{},name:'',mobile:'',wechat:'',petName:'',petType:0,petBreed:''}
// Never persist or restore unsubmitted input. Only an exact sent attempt can survive a cold start.
const draft=ref<Draft>(blank)
const pending=shallowRef<Pending>(),blocked=ref(false)
let alive=true
const customers=ref<S['StoreCustomer'][] >([]),selected=ref<S['StoreCustomer']|null>(null)
const catalog=ref<S['ServiceItem'][] >([]),matches=ref<S['MatchAppointmentHint']['items']>([])
const query=ref(''),busy=ref(false),error=ref(''),addingPet=ref(false)
const customerKey=actionKey(),petKey=actionKey(),orderKey=actionKey()
function loadAttempt(){
  const row=uni.getStorageSync(cache)
  const p=row?.pending as Pending|undefined
  if(p && (typeof p.key!=='string'||!/^k2-[a-z0-9-]+$/.test(p.key)||
    p.body?.entry_kind!==props.mode||!p.body.customer_id||!Array.isArray(p.body.items)||!p.body.items.length))
    throw Error('原开单记录无法读取，请先核实。')
  if(row?.draft){
    if(p)uni.setStorageSync(cache,{pending:{key:p.key,body:p.body}})
    else uni.removeStorageSync(cache)
  }
  if(pending.value&&pending.value.key!==p?.key)
    throw Error('原开单记录已变化，请先核实。')
  pending.value=p
}
onBeforeUnmount(()=>{alive=false})
async function run(action:()=>Promise<void>){
  if(busy.value)return
  error.value='';busy.value=true
  try{await action()}catch(e){if(alive)error.value=(e as Error).message}
  finally{if(alive)busy.value=false}
}
async function search(){
  const filter=query.value.trim()
  const rows=await props.api.all<S['StoreCustomer']>('/staff/customers'+(filter?'?query='+encodeURIComponent(filter):''))
  if(alive)customers.value=rows
}
async function loadCustomer(id:string){
  const row=await props.api.call<S['StoreCustomer']>('/staff/customers/'+id)
  if(!alive)return
  if(row?.customer_id!==id||!Array.isArray(row.pets))throw Error('未取得所选本店顾客的完整资料。')
  if(draft.value.customer!==id){draft.value.pets={};matches.value=[]}
  selected.value=row;draft.value.customer=id
}
function selectCustomer(id?:string){if(id)void run(()=>loadCustomer(id))}
async function createCustomer(){
  const body={customer_name:draft.value.name.trim(),customer_contact_mobile:draft.value.mobile.trim() || undefined,
    customer_contact_wechat:draft.value.wechat.trim() || undefined}
  if(!body.customer_name || (!body.customer_contact_mobile && !body.customer_contact_wechat))
    throw new Error('请填写顾客称呼，以及手机号或微信号。')
  const row=await props.api.call<S['StoreCustomer']>('/staff/customers','POST',body,customerKey(body))
  if(alive){draft.value.name='';draft.value.mobile='';draft.value.wechat='';await loadCustomer(row.customer_id)}
}
async function createPet(){
  const body={pet_name:draft.value.petName.trim(),pet_type:species[draft.value.petType],pet_breed:draft.value.petBreed.trim()}
  if(!body.pet_name || !body.pet_breed)throw new Error('请补齐宠物昵称和品种。')
  const id=draft.value.customer
  const row=await props.api.call<S['StoreCustomer']['pets'][number]>('/staff/customers/'+id+'/pets','POST',body,petKey([id,body]))
  if(alive){draft.value.petName='';draft.value.petBreed='';addingPet.value=false;await loadCustomer(id);togglePet(row.pet_id)}
}
function togglePet(id:string){
  if(draft.value.pets[id])delete draft.value.pets[id]
  else draft.value.pets[id]={category:'wash',item:'',price:'',checks:{},decision:'',breed:''}
  matches.value=[]
}
function chooseCategory(id:string,index:string){
  draft.value.pets[id]={category:kinds[Number(index)],item:'',price:'',checks:{},decision:'',breed:draft.value.pets[id].breed}
}
function options(id:string){return catalog.value.filter(row=>row.business_item_category===draft.value.pets[id].category)}
function chooseItem(id:string,index:string){
  const item=options(id)[Number(index)]
  if(item){draft.value.pets[id].item=item.service_item_id;draft.value.pets[id].price=item.reference_price}
}
function caption(id:string){return options(id).find(row=>row.service_item_id===draft.value.pets[id].item)?.service_item_name || '请选择'}
function inspections(id:string){return draft.value.pets[id].category==='other'?[{key:'general',label:'护理前检查',tags:careTags}]:parts}
function chooseCheck(id:string,key:string,tags:readonly string[],index:number){
  draft.value.pets[id].checks[key]={result:index===0?'no_obvious_issue':index===tags.length-1?'unable_to_check':'abnormal',tags:[tags[index]]}
  draft.value.pets[id].decision=''
}
function hasFinding(id:string){return Object.values(draft.value.pets[id].checks).some(check=>check.result!=='no_obvious_issue')}
function orderBody():S['QuickOrder']{
  const person=selected.value
  if(!person || !Object.keys(draft.value.pets).length)throw new Error('请选择顾客和至少一只宠物。')
  const items=Object.entries(draft.value.pets).map(([id,row])=>{
    const pet=person.pets.find(p=>p.pet_id===id)
    if(!pet)throw new Error('该宠物已不在顾客档案中，请重新选择。')
    const existing=pet.pet_breed?.trim(), entered=row.breed?.trim()
    if(!existing && !entered)throw new Error('请在本单补齐所选宠物的品种。')
    // Keep the original payload available for retry after the breed was saved by this request.
    const breed=(!existing || existing===entered) ? entered : undefined
    const price=moneyValue(row.price)
    if(!row.item || !price)throw new Error('请选择服务项目并填写开单价。')
    const keys=inspections(id).map(part=>part.key)
    if(keys.some(key=>!row.checks[key]))throw new Error('请完成每只宠物的服务前检查。')
    if(hasFinding(id) && (row.decision!=='同意继续' ||
        keys.some(key=>row.checks[key].result!=='no_obvious_issue' && !row.checks[key].note?.trim())))
      throw new Error('异常或无法检查时须填写说明，并记录主人同意继续。')
    const checks=Object.fromEntries(keys.map(key=>[key,{...row.checks[key],note:row.checks[key].note?.trim() || undefined}]))
    const pre={check_kind:row.category==='other'?'independent_care':'wash_groom',...checks,
      ...(hasFinding(id)?{owner_decision:'continue'}:{})} as S['StartablePrecheck']
    return {pet_id:id,service_item_id:row.item,item_original_unit_price:price,pre_service_check_items:pre,
      ...(breed ? {pet_breed:breed} : {})}
  })
  return {customer_id:person.customer_id,entry_kind:props.mode,items}
}
let matchToken:string|null=null,matchSignature=''
async function submit(confirmed:boolean){
  if(blocked.value||!alive)return
  loadAttempt()
  let attempt=pending.value
  const fresh=!attempt
  if(!attempt){
    const body=orderBody(), signature=JSON.stringify(body)
    if(!confirmed || matchSignature!==signature || !matchToken){
      const check=await props.api.call<S['MatchAppointmentHint']>('/staff/appointments/match','POST',
        {customer_id:body.customer_id,pet_ids:body.items.map(item=>item.pet_id),arrival_at:new Date().toISOString()})
      if(!alive)return
      matches.value=check.items;matchToken=check.match_token;matchSignature=signature
      if(check.items.length)return
    }else{
      body.match_token=matchToken
      body.different_visit_confirmed=true
    }
    attempt={key:orderKey(body,true),body}
    uni.setStorageSync(cache,{pending:attempt})
    pending.value=attempt
  }
  try{
    const order=await props.api.call<S['StaffOrder']>('/staff/service-orders','POST',attempt.body,attempt.key)
    if(!alive)return
    if(!matchesServiceOrder(order,staff?.store_id,attempt.body.customer_id,attempt.body.items))
      throw Error('未收到匹配的开单回执，请核实原单。')
    if(uni.getStorageSync(cache)?.pending?.key===attempt.key)uni.removeStorageSync(cache)
    pending.value=undefined;alive=false;emit('created',order)
  }catch(e){
    if(alive && rejectedWrite(e,fresh) && uni.getStorageSync(cache)?.pending?.key===attempt.key){
      uni.removeStorageSync(cache);pending.value=undefined;matches.value=[];matchToken=null
    }
    throw e
  }
}
function leaveForAppointment(id:string){emit('appointment',id)}
onMounted(()=>void run(async()=>{
  try{loadAttempt()}catch{blocked.value=true;throw Error('无法读取原开单记录，请重新打开并核实。')}
  if(pending.value)return
  const [items]=await Promise.all([props.api.all<S['ServiceItem']>('/staff/service-items'),search()])
  if(!alive)return
  catalog.value=items.filter(row=>row.service_item_enabled)
  const initial=props.mode==='member'?props.initialCustomerId:''
  if(initial&&/^[1-9]\d{0,19}$/.test(initial))await loadCustomer(initial)
  else if(draft.value.customer)await loadCustomer(draft.value.customer)
}))
</script>
<style scoped>
.quick-service .row { display: block; }
</style>
