<template>
  <view class="fd-card fd-attribution">
    <view class="fd-between"><text class="fd-section-name">整单业绩归属</text><text class="fd-flag" :class="canChange?'go':'hint'">{{canChange?'可办理更正':'只读'}}</text></view>
    <text class="fd-muted">原单 {{order.order.order_id}} · {{order.items.map(r=>r.item_name).join('、') || '本店订单'}}</text>
    <view class="fd-between"><text>当前归属</text><text>{{order.order_performance_staff_id ? (order.order_performance_staff_id===person()?.staff_context?.staff_id?'本人 · ':'员工 ' )+'#'+order.order_performance_staff_id : '尚无已登记归属'}}</text></view>
    <view class="fd-between"><text>本单已登记实收</text><text>¥{{order.order.paid_amount}}</text></view>
    <text class="fd-muted">业绩归属与收款经办分开。更正不会改变实收、库存、付款人或原经办记录。</text>
    <text v-if="!order.order_performance_staff_id">未确认的商品需求请通过原确认流程选择员工；历史缺失记录不在这里补填。</text>
    <button v-if="canChange && !editing && !pending" class="secondary np-action np-secondary" @click="begin()">更正业绩归属</button>
    <template v-if="editing && canChange && !pending">
      <text>仅调整业绩归属，不改收退款、余额、库存或经办记录。</text>
      <picker class="np-field np-picker" v-if="owner && team.length" :range="labels" :value="pick" @change="choose(Number($event.detail.value))">选择本店员工　{{labels[pick]}}</picker>
      <text class="fd-field-label">目标归属员工编号</text><input aria-label="目标员工编号" class="np-field" v-model="target" type="text" maxlength="20" placeholder="目标员工编号" @input="pick=0"/>
      <text>{{owner?'历史纠错只可恢复该原单审计中有明确归属记录的本店历史员工。':'只能把当前归属自己的订单转给本店有效员工。'}}</text>
      <text aria-live="polite" class="np-feedback" v-if="teamError">{{teamError}}</text>
      <text class="fd-field-label">更正说明（选填）</text><textarea aria-label="更正原因（选填）" class="np-field np-area" v-model="reason" maxlength="255" placeholder="更正原因（选填）"/>
      <button class="np-action np-primary" :disabled="working" @click="submit()">保存归属</button>
      <button class="secondary np-action np-secondary" :disabled="working" @click="editing=false">取消</button>
    </template>
    <template v-if="pending">
      <text>正在核实上次更正：原单 #{{pending.order}}，目标员工 #{{pending.body.order_performance_staff_id}}。请勿重新发起。</text>
      <button class="secondary np-action np-secondary" :disabled="working" @click="retry()">核实上次更正</button>
    </template>
    <text v-if="notice">{{notice}}</text>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <button v-if="error || notice" class="secondary np-action np-secondary" :disabled="working" @click="refresh()">刷新原单归属</button>
  </view>
</template>
<script setup lang="ts">
import {computed,onBeforeUnmount,ref,unref,watch} from 'vue'
import {rejectedWrite,actionKey,type miniapp} from '../../../../../shared/k2'
import {isId} from '../../../../../shared/product-sales'
import type {components} from '../../api-types'
type S=components['schemas']
type Intent={scope:string,order:string,key:string,body:S['PerformanceAttribution']}
const props=defineProps<{api:ReturnType<typeof miniapp>,order:S['StaffOrder']}>()
const emit=defineEmits<{(e:'fresh',order:S['StaffOrder']):void,(e:'editor',order:string):void}>()
const person=()=>unref(props.api.context)
const identity=()=>{const c=person(),m=c?.staff_context;return c&&m?[c.platform_user_id,m.store_id,m.staff_id,m.role_key].join(':'):''}
const scope=identity(),id=props.order.order.order_id
const ownsOriginal=()=>!!scope && identity()===scope && props.order.order.store_id===person()?.staff_context?.store_id && props.order.order.order_id===id
const owner=computed(()=>person()?.staff_context?.role_key==='merchant_owner')
const canChange=computed(()=>ownsOriginal() && !!props.order.order_performance_staff_id &&
  (owner.value || props.order.order_performance_staff_id===person()?.staff_context?.staff_id))
const working=ref(false),editing=ref(false),target=ref(''),reason=ref(''),notice=ref(''),error=ref(''),teamError=ref(''),pick=ref(0)
const team=ref<{staff_id:string,staff_display_name:string}[]>([])
const labels=computed(()=>['请选择',...team.value.map(s=>s.staff_display_name+' #'+s.staff_id)])
function leaveEditor(){if(working.value||pending.value)return false;editing.value=false;return true}
defineExpose({leaveEditor,working})
const pending=ref<Intent|null>(null),storage='newpet:order-attribution:'+scope+':'+id
let active=true,epoch=0,editVersion=''
const live=()=>active && ownsOriginal()
const key=actionKey()
/* A lost response can have committed and transferred the order away. Keep the exact key and
   version under the original identity and order; only a matching receipt resolves the attempt. */
function stored():Intent|null {
  const p=uni.getStorageSync(storage) as Intent|undefined
  if(!p)return null
  if(p.scope!==scope || p.order!==id || !/^k2-[a-z0-9-]+$/.test(p.key) ||
     !isId(p.body?.order_performance_staff_id) || !isId(p.body?.order_amount_version))throw Error('待核实记录异常；请先核对原单。')
  return p
}
try{if(ownsOriginal())pending.value=stored()}catch(e){error.value=(e as Error).message}
onBeforeUnmount(()=>{active=false;++epoch})
watch(()=>props.order.order_amount_version,()=>{if(editing.value&&!pending.value) {
  editing.value=false;error.value='原单已变动，请按最新记录重新核对。'
}})
function choose(i:number){pick.value=i;target.value=team.value[i-1]?.staff_id || ''}
async function begin(){
  if(!live()||!canChange.value||working.value)return
  try{pending.value=stored()}catch(e){error.value=(e as Error).message;return}
  if(pending.value)return
  emit('editor',id);editing.value=true;editVersion=props.order.order_amount_version
  pick.value=0;target.value='';reason.value='';error.value='';notice.value='';teamError.value='';team.value=[]
  const n=++epoch
  if(owner.value){
    try{const items=await props.api.all<S['StaffDirectoryEntry']>('/owner/staff')
      if(live()&&n===epoch)team.value=items.filter(s=>s.staff_status==='active').map(({staff_id,staff_display_name})=>({staff_id,staff_display_name}))
    }catch{if(live()&&n===epoch)teamError.value='名单未加载，仍可输入已核对的员工编号。'}
  }
}
async function readFresh(){
  const current=await props.api.call<S['StaffOrder']>('/staff/orders/'+id)
  if(!live())return
  if(current?.order.order_id!==id || current.order.store_id!==person()?.staff_context?.store_id)throw Error('返回的不是本店原单，请重新打开。')
  emit('fresh',current)
}
async function refresh(){
  if(!live()||working.value)return
  working.value=true;error.value=''
  try{await readFresh()}catch(e){if(live())error.value=(e as Error).message}
  finally{if(live())working.value=false}
}
async function submit(){
  if(!live()||!canChange.value||!editing.value||working.value||pending.value)return
  const staff=target.value.trim(),why=reason.value.trim()
  if(!isId(staff) || [...why].length>255){error.value='请核对员工编号和原因（最多 255 字）。';return}
  if(editVersion!==props.order.order_amount_version){error.value='原单已变动，请重新打开更正。';editing.value=false;return}
  try{
    const existing=stored()
    if(existing){pending.value=existing;editing.value=false;return}
    const body:S['PerformanceAttribution']={order_amount_version:editVersion,order_performance_staff_id:staff,audit_reason:why||null}
    const p={scope,order:id,key:key([scope,id,body],true),body}
    uni.setStorageSync(storage,p);pending.value=p
  }catch{error.value='未能保存原单重试凭据，未发起更正。';return}
  editing.value=false;await retry(true)
}
function forget(p:Intent){
  const saved=stored()
  if(saved && saved.key!==p.key)throw Error('待核实操作已变化，请重新打开原单。')
  if(saved)uni.removeStorageSync(storage)
  pending.value=null
}
async function retry(fresh=false){
  const p=pending.value
  if(!p||!live()||working.value||p.scope!==scope||p.order!==id)return
  working.value=true;error.value='';notice.value=''
  try{
    const receipt=await props.api.call<S['StaffOrder']>('/staff/orders/'+id+'/performance-attribution','PATCH',p.body,p.key)
    if(!live())return
    if(!isId(receipt?.order_amount_version) || receipt?.order.order_id!==id || receipt.order.store_id!==person()?.staff_context?.store_id ||
       receipt.order_performance_staff_id!==p.body.order_performance_staff_id)throw Error('归属回执与原操作不一致。')
    forget(p)
    notice.value=receipt.order_amount_version===p.body.order_amount_version?'已核实：归属未改变。':'已核实：本次更正已记录。'
    // Never project an immutable replay snapshot as current. A later independent change may exist.
    try{await readFresh()}catch{if(live())error.value='本次结果已核实，当前原单读取失败，请刷新。'}
  }catch(e){
    if(!live())return
    // A 401 cannot rule out an earlier commit whose response never arrived.
    if(rejectedWrite(e,fresh)){
      try{forget(p)}catch{/* keep key for exact replay */}
      error.value=e.message
      if(e.code==='VERSION_CONFLICT')try{await readFresh()}catch{/* retain error; explicit refresh available */}
    }else error.value='尚未取得匹配的归属回执。请用“核实上次更正”重试同一笔操作。'
  }finally{if(live())working.value=false}
}
</script>
