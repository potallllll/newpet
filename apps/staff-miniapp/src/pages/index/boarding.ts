import {ref} from 'vue'
import type {components} from '../../api-types'
import {actionKey,displayTime,miniapp} from '../../../../shared/k2'
import {moneyValue} from './settlement'

type S=components['schemas']
const root='/staff/boardings'
export const boardingViews=['in_store','pending_settlement','history'] as const
export const boardingViewLabels=['在住','待结算','历史']
export const checks=['no_obvious_issue','abnormal','unable_to_check'] as const
export const checkLabels=['未见明显异常','发现异常','无法检查']
export const belongings=['food','bowl','bed','leash','toy','medicine'] as const
export const belongingsLabels=['主粮','碗','窝','牵引绳','玩具','药品']
export const careTypes=['feeding','walking','cage_cleaning','other'] as const
export const careLabels=['喂食','遛狗','清扫笼子','其他']
const healthValues=['provided','not_provided','unverified'] as const
export const healthLabels=['已提供','未提供','待核实']
const timeOf=(value:string)=>displayTime(value).slice(0,16).replace(' ','T')+new Date(value).toISOString().slice(16,23)
const now=()=>timeOf(new Date().toISOString())

type Intake={pet:string,name:string,inAt:string,outAt:string,price:string,check:number,accept:boolean,note:string,
  items:S['BoardingPetInput']['boarding_belongings'],location:string,health:number,special:string}
type CheckoutLine={stay:S['StoreBoarding'],included:boolean,inAt:string,outAt:string}
type CareForm={id:string,version:string,type:number,when:string,content:string,visible:boolean,notify:boolean,
  abnormal:boolean,handled:boolean,outcome:string,media:string[]}
const blankCare=():CareForm=>({id:'',version:'',type:-1,when:now(),content:'',visible:true,notify:false,
  abnormal:false,handled:false,outcome:'',media:[]})

function local(value:string){
  const iso=value.trim().replace(' ','T')
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,3})?)?$/.test(iso))throw new Error('请填写实际日期和时间。')
  return iso+(iso.length===16?':00':'')+'+08:00'
}
function nights(inAt:string,outAt:string){
  const day=86400000,shift=5*3600000
  return Math.floor((Date.parse(local(outAt))+shift)/day)-Math.floor((Date.parse(local(inAt))+shift)/day)
}

export function boardingWork(api:ReturnType<typeof miniapp>, onBatch:(order:string,batch:string)=>Promise<void>){
  const list=ref<S['StoreBoarding'][] >([]), cursor=ref<string|null>(null), view=ref<typeof boardingViews[number]>('in_store')
  const stay=ref<S['StoreBoarding']|null>(null), person=ref<S['StoreCustomer']|null>(null)
  const query=ref(''), customers=ref<S['StoreCustomer'][] >([])
  const active=ref(false), busy=ref(false), error=ref(''), form=ref<'walk_in'|'appointment'|''>('')
  const intake=ref<Intake[]>([]), appointment=ref<S['StaffAppointmentDetail']|null>(null), rate=ref(''), reason=ref('')
  const care=ref<CareForm|null>(null), lines=ref<CheckoutLine[]>([]), correcting=ref<S['Settlement']|null>(null)
  const admissionKey=actionKey(),editKey=actionKey()
  let epoch=0, listEpoch=0, openEpoch=0
  const current=()=>api.context.value?.staff_context?.store_id
  function reset(){
    epoch++;listEpoch++;openEpoch++;list.value=[];cursor.value=null;stay.value=null;person.value=null;query.value='';customers.value=[]
    active.value=false;busy.value=false;error.value='';form.value='';intake.value=[];appointment.value=null
    care.value=null;lines.value=[];correcting.value=null;rate.value='';reason.value=''
  }
  async function run(action:()=>Promise<void>){
    if(busy.value)return
    const seq=epoch
    busy.value=true;error.value=''
    try{await action()}catch(e){if(epoch===seq)error.value=(e as Error).message}
    finally{if(epoch===seq)busy.value=false}
  }
  async function load(more=false){
    const store=current(), seq=++listEpoch
    if(!store || (more && !cursor.value))return
    active.value=true
    try{
      const path=root+'?view='+view.value+(more?'&cursor='+encodeURIComponent(cursor.value!):'')
      const data=await api.call<S['StoreBoardingList']>(path)
      if(seq!==listEpoch || current()!==store)return
      list.value=more?[...list.value,...data.items]:data.items;cursor.value=data.next_cursor
    }catch(e){if(seq===listEpoch)error.value=(e as Error).message}
  }
  async function open(id:string){
    const seq=++openEpoch, store=current()
    if(!store)return
    const preserve=stay.value?.boarding_id===id
    if(!preserve){stay.value=null;care.value=null;lines.value=[];correcting.value=null}
    error.value=''
    try{
      const detail=await api.call<S['StoreBoarding']>(root+'/'+id)
      const owner=await api.call<S['StoreCustomer']>('/staff/customers/'+detail.customer_id)
      if(seq!==openEpoch || current()!==store)return
      stay.value=detail;person.value=owner;rate.value=detail.item_original_unit_price
      form.value='';active.value=true
    }catch(e){if(seq===openEpoch){stay.value=null;error.value=(e as Error).message}}
  }
  function draft(pet:string,name:string,end?:string):Intake{
    return {pet,name,inAt:now(),outAt:end?timeOf(end):timeOf(new Date(Date.now()+86400000).toISOString()),
      price:'',check:-1,accept:false,note:'',items:[],location:'',health:-1,special:''}
  }
  function startForm(visit?:S['StaffAppointmentDetail']){
    reset();active.value=true
    form.value=visit?'appointment':'walk_in';appointment.value=visit || null
    if(visit)intake.value=visit.items.map(pet=>draft(pet.pet_id,pet.pet_name,visit.boarding_checkout_at || undefined))
  }
  async function findCustomers(){
    const seq=epoch
    const rows=await api.all<S['StoreCustomer']>('/staff/customers?query='+encodeURIComponent(query.value.trim()))
    if(seq===epoch)customers.value=rows
  }
  async function selectCustomer(id:string){
    const seq=epoch
    const owner=await api.call<S['StoreCustomer']>('/staff/customers/'+id)
    if(seq===epoch){person.value=owner;intake.value=[]}
  }
  function togglePet(pet:S['StoreCustomer']['pets'][number]){
    intake.value=intake.value.some(row=>row.pet===pet.pet_id)?intake.value.filter(row=>row.pet!==pet.pet_id)
      :[...intake.value,draft(pet.pet_id,pet.pet_name)]
  }
  async function admit(){
    const visit=appointment.value, owner=person.value
    if((!visit && !owner) || !intake.value.length)throw new Error('请选择顾客和本次实际到店的宠物。')
    const items=intake.value.map(row=>{
      const amount=moneyValue(row.price)
      if(!amount || amount==='0.00')throw new Error('请逐只填写大于 0 的日价。')
      const check=checks[row.check]
      if(!check || !row.accept || (check!=='no_obvious_issue' && !row.note.trim()))
        throw new Error('请记录真实检查和接收决定，异常或无法检查时填写说明。')
      return {pet_id:row.pet,item_original_unit_price:amount,check_in_at:local(row.inAt),
        expected_checkout_at:local(row.outAt),boarding_admission_check_status:check,
        boarding_admission_decision:'accepted' as const,boarding_admission_notes:row.note.trim()||undefined,
        boarding_location_label:row.location.trim()||undefined,boarding_belongings:row.items,
        boarding_health_material_status:healthValues[row.health],special_care:row.special.trim()||undefined}
    })
    const path=visit?'/staff/appointments/'+visit.appointment_id+'/convert':'/staff/boarding-orders'
    const body=visit?{appointment_version:visit.appointment_version,boarded_pets:items}:{customer_id:owner!.customer_id,items}
    const seq=epoch
    const order=await api.call<S['StaffOrder']>(path,'POST',body,admissionKey([path,body]))
    if(seq!==epoch)return
    admissionKey([path,body],true)
    appointment.value=null
    await open(order.boarding_ids[0])
  }
  async function saveRate(){
    const row=stay.value,price=moneyValue(rate.value)
    if(!row || !price || price==='0.00')throw new Error('请填写大于 0 的日价。')
    const path=root+'/'+row.boarding_id+'/daily-rate'
    const body={row_version:row.row_version,order_amount_version:row.order_amount_version,
      item_original_unit_price:price,audit_reason:reason.value.trim()||null}
    const next=await api.call<S['StoreBoarding']>(path,'PATCH',body,editKey([path,body]))
    if(stay.value?.boarding_id===row.boarding_id){stay.value=next;rate.value=next.item_original_unit_price;reason.value=''}
  }
  function editCare(row?:S['BoardingCare']){
    care.value=row?{id:row.boarding_event_id,version:row.row_version,type:careTypes.indexOf(row.boarding_event_type),
      when:timeOf(row.occurred_at),content:row.boarding_event_content||'',visible:row.boarding_event_visibility==='customer_visible',
      notify:row.notify_customer||false,abnormal:!!row.boarding_abnormal_handling_status,
      handled:row.boarding_abnormal_handling_status==='handled',outcome:row.boarding_abnormal_handling_result||'',
      media:row.boarding_event_media_refs||[]}:blankCare()
  }
  async function saveCare(){
    const row=care.value,currentStay=stay.value
    if(!row || !currentStay || !careTypes[row.type])throw new Error('请选择照护动作和实际发生时间。')
    if(row.handled && !row.outcome.trim())throw new Error('请先填写实际处理结果。')
    const path=root+'/'+currentStay.boarding_id+'/care-events'+(row.id?'/'+row.id:'')
    const body={occurred_at:local(row.when),boarding_event_type:careTypes[row.type],
      boarding_event_visibility:row.visible?'customer_visible':'store_internal',notify_customer:row.notify,
      boarding_event_content:row.content.trim()||undefined,boarding_event_media_refs:row.media,
      ...(row.abnormal?{boarding_abnormal_handling_status:row.handled?'handled':'pending'}:{}),
      ...(row.id?{row_version:row.version,boarding_abnormal_handling_result:row.handled?row.outcome.trim():undefined}:{})}
    await api.call<S['BoardingCare']>(path,row.id?'PUT':'POST',body,editKey([path,body]))
    if(stay.value?.boarding_id===currentStay.boarding_id){care.value=null;await open(currentStay.boarding_id)}
  }
  async function prepareCheckout(batch?:S['Settlement']){
    const row=stay.value
    if(!row)return
    const seq=epoch
    const order=await api.call<S['StaffOrder']>('/staff/orders/'+row.order_id)
    const ids=batch?batch.boarding_ids:order.boarding_ids
    const rows=await Promise.all(ids.map(id=>api.call<S['StoreBoarding']>(root+'/'+id)))
    if(seq!==epoch)return
    correcting.value=batch||null
    lines.value=rows.filter(item=>batch?item.settlement_id===batch.settlement_id:item.boarding_status==='in_store')
      .map(item=>({stay:item,included:!!batch||item.boarding_id===row.boarding_id,inAt:timeOf(item.check_in_at),
        outAt:item.actual_checkout_at?timeOf(item.actual_checkout_at):now()}))
  }
  function preview(row:CheckoutLine){
    try{
      const count=nights(row.inAt,row.outAt)
      return Number.isFinite(count)&&count>=0 ? count+' 晚，¥'+(count*Number(row.stay.item_original_unit_price)).toFixed(2) : '请核对时间'
    }catch{return '请核对时间'}
  }
  async function checkout(){
    const row=stay.value, batch=correcting.value
    if(!row)return
    const selected=lines.value.filter(line=>line.included)
    if(!selected.length)throw new Error('请勾选本批实际接走的宠物。')
    const items=selected.map(line=>({boarding_id:line.stay.boarding_id,row_version:line.stay.row_version,
      check_in_at:local(line.inAt),actual_checkout_at:local(line.outAt)}))
    const path='/staff/orders/'+row.order_id+(batch?'/settlements/'+batch.settlement_id+'/boarding-times':'/boarding-checkouts')
    const body={order_amount_version:selected[0].stay.order_amount_version,items,...(batch?{audit_reason:reason.value.trim()||null}:{})}
    const next=await api.call<S['Settlement']>(path,batch?'PATCH':'POST',body,editKey([path,body]))
    if(stay.value?.order_id!==row.order_id)return
    lines.value=[];correcting.value=null;reason.value=''
    await open(items[0].boarding_id)
    await onBatch(row.order_id,next.settlement_id)
  }
  async function reopenCheckout(batch:S['Settlement']){
    if(!batch.boarding_ids.length)return
    if(stay.value?.boarding_id!==batch.boarding_ids[0])await open(batch.boarding_ids[0])
    await prepareCheckout(batch)
  }
  const petName=(id:string)=>person.value?.pets.find(p=>p.pet_id===id)?.pet_name||'宠物 '+id
  return {active,busy,error,list,cursor,view,stay,person,query,customers,form,intake,appointment,rate,reason,care,lines,correcting,
    reset,run,load,open,startForm,findCustomers,selectCustomer,togglePet,admit,saveRate,editCare,saveCare,prepareCheckout,
    preview,checkout,reopenCheckout,petName}
}
