import {computed,ref,watch} from 'vue'
import type {components} from '../../api-types'
import {recordWindow} from '../../../../../shared/record-window'
import {actionKey,miniapp} from '../../../../../shared/k2'
import {baseFee,localClock,nights,sumMoney,toInstant} from '../../../../../shared/boarding-clock'
import {admissionReceipt,batchReceipt,careReceipt,linkedStays,validBoardingOrder,validStay} from './boarding-receipts'
import {isId,oneVersionAfter} from '../../../../../shared/product-sales'
import {moneyValue} from './settlement'
import {choosePictures,preparePictures,type LocalPhoto} from './boarding-media'

type S=components['schemas']
type Row=S['StoreBoarding']
type Input=S['BoardingPetInput']
type Check=Input['boarding_admission_check_status']
type Care=S['BoardingCareInput']
type View='in_store'|'pending_settlement'|'history'
type PetDraft={petId:string,name:string,rate:string,check:Check|'',accepted:boolean,declined:boolean,checkIn:string,expected:string,
  notes:string,location:string,belongings:NonNullable<Input['boarding_belongings']>,health:NonNullable<Input['boarding_health_material_status']>|'',
  pictures:LocalPhoto[],special:string}
type Admission={owner:string,customer:string,customerName:string,appointment:string,version:string,pets:PetDraft[]}
type CareDraft={id:string,version:string,type:Care['boarding_event_type']|'',content:string,at:string,
  visibility:Care['boarding_event_visibility'],notify:boolean,abnormal:boolean,handled:boolean,outcome:string,
  wasAbnormal:boolean,wasHandled:boolean,refs:string[],pictures:LocalPhoto[]}
type Times={id:string,selected:boolean,version:string,checkIn:string,checkOut:string,rate:string,petId:string}
type Checkout={order:string,settlement:string,version:string,reason:string,items:Times[]}

// Leave room for the rest of the miniapp and stop scheduling abandoned reads.
async function relatedReads<T>(ids:string[],active:()=>boolean,read:(id:string)=>Promise<T>){
  const result:T[]=[]
  const width=4
  for(let i=0;i<ids.length&&active();i+=width)
    result.push(...await Promise.all(ids.slice(i,i+width).map(read)))
  return result
}

export function boardingWork(api:ReturnType<typeof miniapp>,openCashier:(order:string,batch:string)=>Promise<void>,
                             onAdmission:(order:S['StaffOrder'],source:string)=>void,onSelect:()=>void,
                             onDecline:(appointment:string)=>void){
  const rows=ref<Row[]>([]),row=ref<Row|null>(null),siblings=ref<Row[]>([]),order=ref<S['StaffOrder']|null>(null)
  const rate=ref(''),rateReason=ref(''),rateOpen=ref(false),view=ref<View>('in_store'),next=ref<string|null>(null),loaded=ref(false)
  const loading=ref(false),busy=ref(false),error=ref(''),listError=ref(''),info=ref('')
  const names=ref<Record<string,string>>({}),subtitles=ref<Record<string,string>>({}),admission=ref<Admission|null>(null),care=ref<CareDraft|null>(null)
  const checkout=ref<Checkout|null>(null),matches=ref<S['AppointmentSummary'][]>([])
  const admissionFocus=ref(''),admissionPosting=ref(false),followupSourceOpen=ref(false)
  function toggleFollowupSource(){if(!busy.value&&care.value?.id&&care.value.wasAbnormal)followupSourceOpen.value=!followupSourceOpen.value}
  function focusAdmissionPet(id:string){if(!busy.value&&admission.value?.pets.some(p=>p.petId===id))admissionFocus.value=id}
  const hasDeclined=computed(()=>admission.value?.pets.some(p=>p.declined)??false)
  const seen=recordWindow()
  let selection=0,listing=0
  const newKey=actionKey(),keys=new Map<string,string>()
  function scope(){
    const c=api.context.value,s=c?.staff_context
    return s?[c.platform_user_id,s.store_id,s.staff_id,s.role_key].join(':'):''
  }
  function active(seq:number,owner:string){return !!owner && seq===selection && owner===scope()}
  const missingOutcome='请填写实际处理结果。'
  let localOutcomeIssue:{draft:CareDraft,seq:number,owner:string}|null=null
  watch([()=>care.value?.handled,()=>care.value?.outcome],()=>{
    const i=localOutcomeIssue,d=care.value
    if(i&&d===i.draft&&active(i.seq,i.owner)&&error.value===missingOutcome&&(!d.handled||!!d.outcome.trim())){
      localOutcomeIssue=null;error.value=''
    }
  },{flush:'sync'})
  function clearSelection(){
    localOutcomeIssue=null;onSelect();selection++;row.value=null;siblings.value=[];order.value=null;rate.value='';rateReason.value='';rateOpen.value=false;busy.value=false
    admission.value=null;admissionFocus.value='';admissionPosting.value=false;followupSourceOpen.value=false;care.value=null;checkout.value=null;matches.value=[];error.value='';info.value=''
  }
  function reset(){
    clearSelection();listing++;seen.reset();view.value='in_store';rows.value=[];next.value=null;loaded.value=false
    loading.value=false;listError.value='';names.value={};subtitles.value={};keys.clear()
  }
  function petName(id:string){return names.value[id] || '宠物 '+id}
  function petSubtitle(id:string){return subtitles.value[id] || ''}
  function remember(c:S['StoreCustomer']){
    for(const p of c.pets){
      names.value[p.pet_id]=p.pet_name
      subtitles.value[p.pet_id]=[p.pet_breed,p.pet_type==='cat'?'猫':p.pet_type==='dog'?'犬':''].filter(Boolean).join(' · ')
    }
  }
  function closeRate(){if(!busy.value){rateOpen.value=false;rate.value=row.value?.item_original_unit_price || '';rateReason.value=''}}
  async function list(v:View=view.value,more=false){
    const cursor=more?next.value:null,owner=scope()
    if(!owner || (more && (v!==view.value || !cursor || loading.value)))return
    if(!more){seen.reset();rows.value=[];next.value=null;loaded.value=false}
    view.value=v;const seq=++listing
    loading.value=true;listError.value=''
    const ok=()=>seq===listing && owner===scope()
    try{
      const data=await api.call<S['StoreBoardingList']>('/staff/boardings?view='+v+'&limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
      if(!ok())return
      if(!seen.accept(data,r=>validStay(r,r?.boarding_id),r=>r.boarding_id)){
        next.value=null;listError.value='寄养列表未能核对，请重新读取。';return
      }
      rows.value=more?[...rows.value,...data.items]:data.items;next.value=data.next_cursor;loaded.value=true
      const ids=[...new Set(data.items.filter(r=>!names.value[r.pet_id]).map(r=>r.customer_id))]
      await relatedReads(ids,ok,async id=>{
        const c=await api.call<S['StoreCustomer']>('/staff/customers/'+id)
        if(!ok())return
        if(c?.customer_id!==id||!Array.isArray(c.pets))throw Error('无法核对寄养顾客，请重新读取。')
        remember(c)
      })
    }catch(e){if(ok())listError.value=(e as Error).message}
    finally{if(ok())loading.value=false}
  }
  function browse(v:View){clearSelection();return list(v)}
  async function open(id:string){
    clearSelection()
    const seq=selection,owner=scope(),store=api.context.value?.staff_context?.store_id
    if(!owner||!isId(id)||!isId(store))return false
    const current=()=>active(seq,owner)
    const changed='寄养记录和原单未能核对，请重新打开。'
    busy.value=true
    try{
      const original=await api.call<Row>('/staff/boardings/'+id)
      if(!current())return false
      if(!validStay(original,id))throw Error(changed)
      const [bill,c]=await Promise.all([api.call<S['StaffOrder']>('/staff/orders/'+original.order_id),
        api.call<S['StoreCustomer']>('/staff/customers/'+original.customer_id)])
      if(!current())return false
      if(!validBoardingOrder(bill,store,original.customer_id)||bill.order.order_id!==original.order_id||
        !bill.boarding_ids.includes(id)||c?.customer_id!==original.customer_id||!Array.isArray(c.pets))throw Error(changed)
      const stays=await relatedReads(bill.boarding_ids,current,k=>k===id?Promise.resolve(original):api.call<Row>('/staff/boardings/'+k))
      if(!current())return false
      if(!linkedStays(bill,stays))throw Error(changed)
      remember(c);row.value=original;order.value=bill;siblings.value=stays;rate.value=original.item_original_unit_price
      return true
    }catch(e){if(current())error.value=(e as Error).message;return false}
    finally{if(current())busy.value=false}
  }
  function prepare(customer:string,customerName:string,pets:{pet_id:string,pet_name:string}[],visit?:S['StaffAppointmentDetail']){
    clearSelection();if(!scope() || !pets.length){error.value='请先选择实际到店的顾客和宠物。';return}
    admission.value={owner:scope(),customer,customerName,appointment:visit?.appointment_id || '',version:visit?.appointment_version || '',
      pets:pets.map(p=>({petId:p.pet_id,name:p.pet_name,rate:'',check:'',accepted:false,declined:false,checkIn:localClock(),
        expected:visit?.boarding_checkout_at?localClock(visit.boarding_checkout_at):'',notes:'',location:'',belongings:[],
        health:'',pictures:[],special:''}))}
    admissionFocus.value=admission.value.pets[0]?.petId||''
  }
  function prepareVisit(v:S['StaffAppointmentDetail']){
    if(!v || v.appointment_type!=='boarding' || !v.confirmed_start_at || !['confirmed','awaiting_customer','awaiting_store'].includes(v.appointment_status)){
      clearSelection();error.value='请从有效且已确认的原寄养预约办理。';return
    }
    prepare(v.customer_id,v.customer_name,v.items,v)
  }
  function prepareWalkin(c:S['StoreCustomer'],ids:string[]){
    remember(c);prepare(c.customer_id,c.customer_name,c.pets.filter(p=>ids.includes(p.pet_id)))
  }
  // Same action + exact payload reuses its key after a lost response. Never reuse on another person, batch or form.
  async function write<T>(path:string,method:'POST'|'PUT'|'PATCH',body:unknown,verify:(result:T)=>boolean){
    const sig=JSON.stringify([scope(),method,path,body])
    const key=keys.get(sig) || newKey(sig,true); keys.set(sig,key)
    const out=await api.call<T>(path,method,body,key)
    if(!verify(out))throw new Error('寄养回执与原请求未能核对。请保持内容不变，重试核实。')
    keys.delete(sig);return out
  }
  async function run(op:(seq:number,owner:string)=>Promise<void>){
    const seq=selection,owner=scope();if(!owner || busy.value)return
    localOutcomeIssue=null;busy.value=true;error.value='';info.value=''
    try{await op(seq,owner)}catch(e){if(active(seq,owner))error.value=(e as Error).message || '操作未完成。'}
    finally{if(active(seq,owner))busy.value=false}
  }
  function credential(){try{return uni.getStorageSync('newpet:staff:token')||''}catch{return ''}}
  function admissionOwner(seq:number,owner:string,form:Admission){
    const session=credential(),ctx=api.context.value,phase=api.phase?.value
    return ()=>active(seq,owner) && admission.value===form && api.context.value===ctx && api.phase?.value===phase && credential()===session
  }
  // Local upload receipts may legitimately fill asset IDs; compare the chosen files, not their transport state.
  function admissionDraft(form:Admission){
    return JSON.stringify([form.customer,form.appointment,form.version,form.pets.map(({pictures,...p})=>[p,pictures.map(({path,key})=>[path,key])])])
  }
  function declineInput(form:Admission):Pick<Required<S['StaffAppointmentCancelInput']>,'appointment_version'|'declined_boarding_checks'>{
    if(form.owner!==scope() || !form.appointment || !form.version)throw new Error('请从已确认的原寄养预约记录不接收。')
    const selected=form.pets.filter(p=>p.declined)
    if(!selected.length)throw new Error('请明确勾选现场检查后不接收的宠物。')
    if(form.pets.some(p=>p.accepted))throw new Error('还有宠物勾选了接收入住，不能整笔取消。请先核对原预约。')
    return {appointment_version:form.version,declined_boarding_checks:selected.map(p=>{
      if(!p.check)throw new Error('请先填写'+p.name+'的入店检查结果。')
      const notes=p.notes.trim()
      if(p.check!=='no_obvious_issue' && !notes)throw new Error('请填写'+p.name+'的检查及沟通说明。')
      return {pet_id:p.petId,boarding_admission_check_status:p.check,boarding_admission_decision:'declined',
        ...(notes?{boarding_admission_notes:notes}:{})}
    })}
  }
  // The existing endpoint cancels the WHOLE booking. Do not infer refusal for unchecked pets,
  // upload health photos, or convert a walk-in into an appointment to store this evidence.
  function decline(){return run(async(seq,owner)=>{
    const form=admission.value;if(!form)return
    const current=admissionOwner(seq,owner,form),body=declineInput(form),id=form.appointment,store=api.context.value?.staff_context?.store_id
    if(!store)return
    const result=await uni.showModal({title:'取消整笔寄养预约？',confirmText:'确认取消',cancelText:'返回核对',
      content:'本预约共 '+form.pets.length+' 只宠物，只为勾选不接收的 '+body.declined_boarding_checks.length+' 只留存检查记录。整笔预约将取消，不办理入住，也不生成账单。'})
    if(!result.confirm || !current())return
    if(form.appointment!==id || JSON.stringify(declineInput(form))!==JSON.stringify(body))throw new Error('检查内容有变化，请重新确认。')
    await write<S['AppointmentSummary']>('/staff/appointments/'+id+'/cancel','POST',body,
      receipt=>receipt?.appointment_id===id && receipt.store_id===store && receipt.appointment_type==='boarding' &&
        receipt.appointment_status==='cancelled' && oneVersionAfter(body.appointment_version,receipt.appointment_version))
    if(!current())return
    admission.value=null;info.value='已取消整笔寄养预约，仅为勾选不接收的宠物留存检查记录。'
    onDecline(id)
  })}
  function petInput(p:PetDraft):Input{
    const price=moneyValue(p.rate.trim()), checkIn=toInstant(p.checkIn), expected=toInstant(p.expected)
    if(!p.check || !p.accepted || p.declined)throw new Error('请逐宠完成入店检查并明确接收入住。')
    if(p.check!=='no_obvious_issue' && !p.notes.trim())throw new Error(p.name+'的检查异常或无法检查，请填写现场沟通说明。')
    if(!price || price==='0.00')throw new Error(p.name+'的本次日价必须大于 0 元。')
    if(Date.parse(checkIn)>Date.now() || Date.parse(expected)<=Date.parse(checkIn))throw new Error('入住不能在未来，预计离店必须晚于实际入住。')
    return {pet_id:p.petId,item_original_unit_price:price,check_in_at:checkIn,expected_checkout_at:expected,
      boarding_admission_check_status:p.check,boarding_admission_decision:'accepted',
      ...(p.notes.trim()?{boarding_admission_notes:p.notes.trim()}:{}),...(p.location.trim()?{boarding_location_label:p.location.trim()}:{}),
      ...(p.belongings.length?{boarding_belongings:[...p.belongings]}:{}),...(p.health?{boarding_health_material_status:p.health}:{}),
      ...(p.special.trim()?{special_care:p.special.trim()}:{})}
  }
  function admit(){return run(async(seq,owner)=>{
    const form=admission.value;if(!form)return
    if(hasDeclined.value)throw new Error('有宠物不接收，不能办理入住。')
    const items=form.pets.map(p=>{try{return petInput(p)}catch(e){admissionFocus.value=p.petId;throw e}})
    const current=admissionOwner(seq,owner,form),snapshot=admissionDraft(form)
    const reviewed=()=>{
      if(!current())return false
      if(admissionDraft(form)!==snapshot)throw Error('入住资料已变化，请核对当前宠物后重新确认。')
      return true
    }
    if(!form.appointment){
      const hints=await api.call<S['MatchAppointmentHint']>('/staff/appointments/match','POST',
        {customer_id:form.customer,pet_ids:items.map(p=>p.pet_id),arrival_at:items[0].check_in_at})
      if(!reviewed())return
      matches.value=hints.items.filter(v=>v.appointment_type==='boarding')
      if(matches.value.length)throw new Error('找到同次寄养预约，请打开原预约办理，不另开新单。')
    }
    for(let i=0;i<form.pets.length;i++){
      const files=form.pets[i].pictures
      if(files.length)items[i].boarding_health_material_refs=await preparePictures(api,files,'boarding_health',reviewed)
    }
    if(!reviewed())return
    const path=form.appointment?'/staff/appointments/'+form.appointment+'/convert':'/staff/boarding-orders'
    const body=form.appointment?{appointment_version:form.version,boarded_pets:items}:{customer_id:form.customer,items}
    const store=api.context.value!.staff_context!.store_id
    admissionPosting.value=true
    let result:S['StaffOrder']
    try{result=await write<S['StaffOrder']>(path,'POST',body,r=>admissionReceipt(r,store,form.customer,items))}
    finally{if(admission.value===form)admissionPosting.value=false}
    if(!current())return
    admission.value=null;onAdmission(result,form.appointment)
    if(result.boarding_ids.length)await open(result.boarding_ids[0])
    if(scope()===owner && row.value?.order_id===result.order.order_id){info.value='已办理实际入住。';await list('in_store')}
  })}
  async function pickPhotos(pet?:PetDraft){
    const holder=pet || care.value,seq=selection,owner=scope();if(!holder || busy.value || !owner)return
    const valid=()=>active(seq,owner) && (pet?!!admission.value?.pets.includes(pet):care.value===holder)
    try{const added=await choosePictures(20-holder.pictures.length-(pet?0:care.value!.refs.length));if(valid())holder.pictures.push(...added)}
    catch(e){if(valid())error.value=(e as Error).message}
  }
  function setRate(){return run(async(seq,owner)=>{
    const r=row.value;if(!r || r.boarding_status!=='in_store' || r.boarding_checkout_confirmed_at)return
    const price=moneyValue(rate.value.trim());if(!price || price==='0.00')throw new Error('日价必须大于 0 元。')
    await write<Row>('/staff/boardings/'+r.boarding_id+'/daily-rate','PATCH',{row_version:r.row_version,
      order_amount_version:order.value!.order_amount_version,item_original_unit_price:price,audit_reason:rateReason.value.trim() || null},
      stay=>validStay(stay,r.boarding_id)&&stay.order_id===r.order_id&&stay.pet_id===r.pet_id&&
        stay.customer_id===r.customer_id&&stay.order_item_id===r.order_item_id&&stay.item_original_unit_price===price)
    if(active(seq,owner))await open(r.boarding_id)
  })}
  function beginCare(event?:S['BoardingCare']){
    const r=row.value;if(!r || busy.value || (event?event.boarding_id!==r.boarding_id:r.boarding_status!=='in_store'))return
    checkout.value=null;followupSourceOpen.value=false
    const abnormal=!!event?.boarding_abnormal_handling_status, handled=event?.boarding_abnormal_handling_status==='handled'
    care.value={id:event?.boarding_event_id || '',version:event?.row_version || '',type:event?.boarding_event_type || '',
      at:event?localClock(event.occurred_at):localClock(),content:event?.boarding_event_content || '',
      visibility:event?.boarding_event_visibility || 'store_internal',notify:event?.notify_customer ?? abnormal,
      abnormal,handled,outcome:event?.boarding_abnormal_handling_result || '',wasAbnormal:abnormal,wasHandled:handled,
      refs:[...(event?.boarding_event_media_refs || [])],pictures:[]}
  }
  function saveCare(){return run(async(seq,owner)=>{
    const r=row.value,d=care.value;if(!r || !d)return
    if(!d.type)throw new Error('请选择真实发生的一种照护。')
    if(d.abnormal && d.type!=='other')throw new Error('异常事项请选“其他”。')
    if(d.handled && !d.outcome.trim()){localOutcomeIssue={draft:d,seq,owner};throw new Error(missingOutcome)}
    const at=toInstant(d.at), t=Date.parse(at)
    if(t>Date.now() || t<Date.parse(r.check_in_at) || (r.actual_checkout_at && t>Date.parse(r.actual_checkout_at)))
      throw new Error('照护时间须在实际入住期间内，不能晚于现在。')
    const media=[...d.refs,...await preparePictures(api,d.pictures,'boarding_care',()=>active(seq,owner) && care.value===d)]
    if(!active(seq,owner) || care.value!==d)return
    const body={boarding_event_type:d.type,boarding_event_visibility:d.visibility,occurred_at:at,
      notify_customer:d.notify,
      ...(d.content.trim()?{boarding_event_content:d.content.trim()}:{}),boarding_event_media_refs:media,
      ...(d.abnormal?{boarding_abnormal_handling_status:d.handled?'handled' as const:'pending' as const}:{}),
      ...(d.id?{row_version:d.version,...(d.handled?{boarding_abnormal_handling_result:d.outcome.trim()}: {})}:{})}
    const id=d.id
    await write<S['BoardingCare']>('/staff/boardings/'+r.boarding_id+'/care-events'+(id?'/'+id:''),id?'PUT':'POST',body,
      event=>careReceipt(event,r.boarding_id,id,body))
    if(active(seq,owner))await open(r.boarding_id)
  })}
  async function preview(mediaId:string){
    const r=row.value,seq=selection,owner=scope()
    if(!r || !owner || !r.care_timeline.some(e=>e.boarding_event_media_refs?.includes(mediaId)))return
    try{
      const data=await api.call<S['MediaDownload']>('/media/'+encodeURIComponent(mediaId)+'/download')
      if(!active(seq,owner))return
      if(!/^https:\/\//i.test(data.download_url))throw new Error('暂时无法查看图片。')
      await uni.previewImage({urls:[data.download_url]})
    }catch(e){if(active(seq,owner))error.value=(e as Error).message}
  }
  function syncOrder(bill:S['StaffOrder']){
    if(bill.order.order_type!=='boarding')return
    if(order.value?.order.order_id===bill.order.order_id){
      order.value=bill
      const draft=checkout.value, batch=draft?.settlement?bill.settlements.find(s=>s.settlement_id===draft.settlement):null
      if(draft && (draft.version!==bill.order_amount_version || (draft.settlement && (!batch || batch.settlement_status!=='pending' || batch.coupon_instance_id))))
        checkout.value=null
    }
    if(view.value==='pending_settlement'){
      const closed=new Set(bill.settlements.filter(s=>s.settlement_status!=='pending').flatMap(s=>s.boarding_ids))
      rows.value=rows.value.filter(p=>p.order_id!==bill.order.order_id || !closed.has(p.boarding_id))
    }
  }
  function beginCheckout(settlementId=''){
    const bill=order.value,r=row.value;if(!r || !bill || busy.value)return
    const batch=settlementId?bill.settlements.find(s=>s.settlement_id===settlementId):null
    if(settlementId && (!batch || batch.settlement_scope!=='boarding_batch' || batch.settlement_status!=='pending' || batch.coupon_instance_id)){
      error.value='仅未收款且未锁券的原批次可更正。';return
    }
    const target=siblings.value.filter(p=>batch?batch.boarding_ids.includes(p.boarding_id):p.boarding_status==='in_store')
    if(!target.length || (batch && target.length!==batch.boarding_ids.length)){error.value='本批记录不完整，请重新打开原单。';return}
    care.value=null;error.value=''
    checkout.value={order:r.order_id,settlement:settlementId,version:bill.order_amount_version,reason:'',
      items:target.map(p=>({id:p.boarding_id,petId:p.pet_id,rate:p.item_original_unit_price,selected:!!batch,
        version:p.row_version,checkIn:localClock(p.check_in_at),checkOut:p.actual_checkout_at?localClock(p.actual_checkout_at):localClock()}))}
  }
  function estimate(p:Times){try{const n=nights(p.checkIn,p.checkOut);return n+' 晚 · 基础费 ¥'+baseFee(p.rate,n)}catch{return '请核对实际时间'}}
  const quote=computed(()=>{
    const f=checkout.value,chosen=f?.items.filter(p=>p.selected) || []
    if(!f || !chosen.length)return null
    try{
      const base=sumMoney(chosen.map(p=>baseFee(p.rate,nights(p.checkIn,p.checkOut))))
      const delta=f.settlement?(order.value?.settlements.find(s=>s.settlement_id===f.settlement)?.manual_adjustment_amount || '0.00'):'0.00'
      return {base,delta,total:sumMoney([base,delta])}
    }catch{return null}
  })
  function submitCheckout(){return run(async(seq,owner)=>{
    const f=checkout.value;if(!f)return
    const chosen=f.items.filter(p=>p.selected)
    if(!chosen.length || (f.settlement && chosen.length!==f.items.length))throw new Error('请选择本次实际接走的宠物；更正不能改变原批范围。')
    const items=chosen.map(p=>{
      const start=toInstant(p.checkIn),end=toInstant(p.checkOut)
      if(Date.parse(start)>Date.parse(end) || Date.parse(end)>Date.now())throw new Error('请核对真实的入住、离店时间（入住 ≤ 离店 ≤ 现在）。')
      return {boarding_id:p.id,row_version:p.version,check_in_at:start,actual_checkout_at:end}
    })
    const base='/staff/orders/'+f.order
    const selected=items.map(p=>p.boarding_id)
    const result=await write<S['Settlement']>(base+(f.settlement?'/settlements/'+f.settlement+'/boarding-times':'/boarding-checkouts'),
      f.settlement?'PATCH':'POST',{order_amount_version:f.version,items,...(f.settlement?{audit_reason:f.reason.trim() || null}:{})},
      batch=>batchReceipt(batch,f.order,f.settlement,selected))
    if(!active(seq,owner))return
    // Reload server facts; a time correction with a later actual departure never overwrites first confirmation.
    if(!await open(selected[0])||scope()!==owner)return
    const batch=order.value?.settlements.find(b=>b.settlement_id===result.settlement_id)
    if(!batch||!batchReceipt(batch,f.order,result.settlement_id,selected)||
       !selected.every(id=>siblings.value.some(r=>r.boarding_id===id&&r.settlement_id===result.settlement_id))){
      error.value='原批次状态有变化，请从原单核对后再登记收款。';return
    }
    const opened=selection
    await openCashier(result.order_id,result.settlement_id)
    if(active(opened,owner)){info.value='本批离店费用已确认。收款请回原批次登记。';await list('pending_settlement')}
  })}
  return {rows,row,siblings,order,view,next,loaded,loading,busy,error,listError,info,rate,rateReason,rateOpen,closeRate,petSubtitle,admission,care,checkout,matches,
    clearSelection,reset,browse,list,open,petName,admissionFocus,admissionPosting,followupSourceOpen,toggleFollowupSource,focusAdmissionPet,prepareVisit,prepareWalkin,admit,hasDeclined,decline,pickPhotos,preview,syncOrder,setRate,beginCare,saveCare,beginCheckout,estimate,quote,submitCheckout}
}
export type BoardingWork=ReturnType<typeof boardingWork>
