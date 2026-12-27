import {ref,watch} from 'vue'
import type {components} from '../../api-types'
import {actionKey,miniapp,rejectedWrite} from '../../../../../shared/k2'
import {dated,servicePhotos,validMediaRef,type Group,type Stage} from './service-photos'
type S=components['schemas']
type StaffApi=ReturnType<typeof miniapp>
function inspectionPart(key:Group,label:string,findings:string[]){
  return {key,label,tags:['未见明显异常',...findings,'无法检查']}
}
export const parts=[
  inspectionPart('skin','皮肤',['发红','皮屑','可见破损']), inspectionPart('ears','耳道',['少量耳垢','发红','异味']),
  inspectionPart('eyes','眼睛',['眼周分泌物','发红','流泪']), inspectionPart('mouth','口腔',['异味','可见牙垢','牙龈发红']),
  inspectionPart('nails','指甲',['偏长','断裂','脚垫异常']), inspectionPart('coat','毛发',['局部打结','严重打结','掉毛较多'])
]
export const photoParts:{key:Group,label:string}[]=[...parts,{key:'full_body',label:'全身'}]
export const careTags=['未见明显异常','发现异常','无法检查'] as const
export function matchesServiceOrder(bill:S['StaffOrder'],store:string|undefined,customer:string,
  pets:Array<{pet_id:string,service_item_id?:string,item_original_unit_price?:string}>){
  if(!identifier(bill?.order?.order_id)||!store||bill.order.store_id!==store||bill.customer_id!==customer||
     !['wash_groom','independent_care'].includes(bill.order.order_type)||!pets.length||
     !Array.isArray(bill.items)||bill.items.length!==pets.length||!Array.isArray(bill.service_record_ids)||
     !bill.service_record_ids.every(identifier)||bill.service_record_ids.length!==pets.length||
     new Set(bill.service_record_ids).size!==pets.length)return false
  return pets.every(p=>bill.items.some(row=>row?.pet_id===p.pet_id &&
    (!p.service_item_id||row.service_item_id===p.service_item_id) &&
    (!p.item_original_unit_price||row.item_original_unit_price===p.item_original_unit_price)))
}
type Check=S['Inspection']
type AttachmentProof={version:string,slots:Map<string,string>}

const identifier=(value:unknown)=>typeof value==='string'&&/^[1-9][0-9]{0,19}$/.test(value)
  &&(value.length<20||value<='18446744073709551615')
const textOrNull=(value:unknown,max:number)=>value===null||(typeof value==='string'&&!!value.length&&value.length<=max*2
  &&Array.from(value).length<=max)
const groups=new Set<string>(photoParts.map(part=>part.key))
const statuses=new Set(['not_started','in_progress','completed','cancelled','interrupted'])
const atLeastVersion=(seen:string,known:string)=>seen.length>known.length||(seen.length===known.length&&seen>=known)
const sameService=(next:S['StaffService'],prior:S['StaffService'])=>next.service_record_id===prior.service_record_id
  && next.order_id===prior.order_id && next.order_item_id===prior.order_item_id && next.pet_id===prior.pet_id
  && next.service_type===prior.service_type

function inspectionPresent(pre:S['StaffService']['pre_service_check_items'],kind:S['ServiceCategory']){
  if(pre==null)return true
  const entries=kind==='other' && pre.check_kind==='independent_care'?[pre.general]:
    kind!=='other' && pre.check_kind==='wash_groom'?[pre.skin,pre.ears,pre.eyes,pre.mouth,pre.nails,pre.coat]:null
  const decision=pre.owner_decision
  return !!entries&&(decision==null||decision==='continue'||decision==='stop')&&entries.every(check=>
    !!check&&['no_obvious_issue','abnormal','unable_to_check'].includes(check.result)
    && (check.tags==null || (Array.isArray(check.tags)&&check.tags.length<=12
      && check.tags.every(tag=>typeof tag==='string'&&textOrNull(tag,48))))
    && (check.note==null||(typeof check.note==='string'&&/\S/.test(check.note)&&textOrNull(check.note,500)))
    && (check.result==='no_obvious_issue'||(typeof check.note==='string'&&typeof decision==='string')))
}

function staffServiceProjection(row:S['StaffService']|undefined){
  // StaffService post responses omit optional private check fields; validate them only if present.
  if(!row||![row.service_record_id,row.order_id,row.order_item_id,row.pet_id,row.service_record_version,row.order_amount_version].every(identifier)
    || !['wash','groom','other'].includes(row.service_type)||!statuses.has(row.service_internal_status)
    || !(row.service_started_at===null||dated(row.service_started_at))||!(row.service_completed_at===null||dated(row.service_completed_at))
    || !textOrNull(row.service_summary,2500)||!Array.isArray(row.media)||row.media.length>14
    || !inspectionPresent(row.pre_service_check_items,row.service_type)
    || (row.post_service_has_new_abnormality!=null&&typeof row.post_service_has_new_abnormality!=='boolean')
    || (row.new_abnormality_note!==undefined&&!textOrNull(row.new_abnormality_note,500)))return null
  const slots=new Map<string,string>(),assets=new Set<string>()
  for(const photo of row.media){
    if(!groups.has(photo?.comparison_group)||!['before','after'].includes(photo.media_stage)||!validMediaRef(photo.media_asset_ref))return null
    const slot=photo.comparison_group+':'+photo.media_stage
    if(slots.has(slot)||assets.has(photo.media_asset_ref))return null
    slots.set(slot,photo.media_asset_ref);assets.add(photo.media_asset_ref)
  }
  return slots
}

export function serviceWork(api:StaffApi){
  const record=ref<S['StaffService']|null>(null), checks=ref<Record<string,Check>>({})
  const decision=ref(''),abnormal=ref<boolean|null>(null),note=ref(''),summary=ref('')
  const services=ref<string[]>([]), error=ref(''),busy=ref(false)
  let epoch=0,retryEpoch=0,appointmentId='',appointmentVersion='',recordScope=()=>false
  watch(api.phase,phase=>{if(phase==='retry')retryEpoch++},{flush:'sync'})
  function currentRecord(row:S['StaffService']){
    const n=epoch,r=retryEpoch,scope=recordScope
    return ()=>n===epoch&&r===retryEpoch&&record.value===row&&scope()
  }
  const finishPrompt='请确认复检结果，有新增异常时填写说明。'
  let ownsFinishPrompt:(()=>boolean)|null=null
  watch([abnormal,note],()=>{
    if(ownsFinishPrompt?.() && error.value===finishPrompt && abnormal.value!==null && (!abnormal.value||!!note.value.trim())){
      ownsFinishPrompt=null;error.value=''
    }
  },{flush:'sync'})
  const startKey=actionKey(),finishKey=actionKey(),editKey=actionKey()
  function clearSelection(){
    recordScope=()=>false;ownsFinishPrompt=null
    epoch++;appointmentId='';appointmentVersion='';services.value=[];record.value=null;error.value=''
    checks.value={};decision.value='';abnormal.value=null;note.value='';summary.value=''
  }
  const photos=servicePhotos(api,clearSelection)
  function reset(){photos.reset();clearSelection()}
  function keepPhotoRecovery(){
    return photos.canKeepRecovery()&&Object.values(photos.drafts.value)
      .some(slots=>Object.values(slots).some(draft=>draft.attempt.phase!=='selected'))
  }
  function storage(id:string){return 'newpet:k3:'+api.context.value?.staff_context?.store_id+':appointment:'+id}
  async function openService(id:string,original?:S['StaffService'],proof?:AttachmentProof){
    const active=photos.captureScope()
    if(!active())return
    const n=++epoch,r=retryEpoch
    const previous=proof?{row:record.value,check:checks.value,decision:decision.value,
      abnormal:abnormal.value,note:note.value,summary:summary.value}:null
    record.value=null; checks.value={}; decision.value='';abnormal.value=null;note.value='';summary.value=''
    const [current,visit]=await Promise.all([api.call<S['StaffService']>('/staff/service-records/'+id),
      appointmentId?api.call<S['StaffAppointmentDetail']>('/staff/appointments/'+appointmentId):Promise.resolve(null)])
    if(n!==epoch||r!==retryEpoch||!active()||current?.service_record_id!==id
      || (original&&!sameService(current,original)))return
    const slots=staffServiceProjection(current)
    if(!slots||(proof&&!atLeastVersion(current.service_record_version,proof.version)))return
    if(proof&&current.service_record_version===proof.version
      && (current.service_internal_status!=='completed'||slots.size!==proof.slots.size
        || [...proof.slots].some(([slot,asset])=>slots.get(slot)!==asset))){
      // Same version cannot prove two results. Do not release the original same-key draft.
      if(previous){record.value=previous.row;checks.value=previous.check;decision.value=previous.decision
        abnormal.value=previous.abnormal;note.value=previous.note;summary.value=previous.summary}
      return 'contradiction'
    }
    recordScope=active
    appointmentVersion=visit?.appointment_version || ''
    record.value=current
    const pre=current.pre_service_check_items
    if(pre?.check_kind==='wash_groom'){
      checks.value=Object.fromEntries(Object.entries(pre).filter(([key])=>parts.some(p=>p.key===key))) as Record<string,Check>
      decision.value=pre.owner_decision || ''
    }else if(pre?.check_kind==='independent_care'){
      checks.value={general:pre.general}
      decision.value=pre.owner_decision || ''
    }
    abnormal.value=current.post_service_has_new_abnormality ?? null
    note.value=current.new_abnormality_note || '';summary.value=current.service_summary || ''
    return true
  }
  async function refreshAfterWrite(original:S['StaffService'],proof?:AttachmentProof){
    const n=epoch+1,r=retryEpoch,scope=recordScope
    try{
      const read=await openService(original.service_record_id,original,proof)
      if(n!==epoch||r!==retryEpoch||!scope())return false
      if(read==='contradiction'){
        error.value='同版服务详情与挂接回执不一致，已保留原照片。请重试原提交核对。'
        return read
      }
      if(read===true){
        if(!proof||record.value?.service_internal_status==='completed')return true
        error.value='原服务状态已变化，请在原服务核对后继续。'
        return false
      }
    }catch{/* Write receipt is known; only the latest detail read failed. */}
    if(n===epoch&&r===retryEpoch&&scope())error.value='操作已提交，暂时无法核对原服务，请重新打开。'
    return false
  }
  function attachmentProof(receipt:S['StaffService']|undefined,original:S['StaffService'],expected:S['ServicePhoto'][],completing:boolean):AttachmentProof|null{
    const slots=staffServiceProjection(receipt)
    if(!receipt||!slots||!sameService(receipt,original)||receipt.service_internal_status!=='completed'
      || !atLeastVersion(receipt.service_record_version,original.service_record_version)
      || (completing&&receipt.service_record_version===original.service_record_version)
      || !expected.every(photo=>slots.get(photo.comparison_group+':'+photo.media_stage)===photo.media_asset_ref))return null
    return {version:receipt.service_record_version,slots}
  }
  async function appointment(id:string,links:string[]=[]){
    reset();appointmentId=id
    services.value=links
    if(services.value.length)await openService(services.value[0])
  }
  async function order(ids:string[], selected=ids[0]){
    reset()
    services.value=ids
    if(selected)await openService(selected)
  }
  async function convert(a:S['StaffAppointmentDetail']){
    if(busy.value)return
    busy.value=true;error.value=''
    const id=a.appointment_id, receipt=storage(id)
    let fresh=false
    try{
      const saved=uni.getStorageSync(receipt)
      const version=saved?.pending || a.appointment_version
      fresh=!saved?.pending
      uni.setStorageSync(receipt,{pending:version})
      const order=await api.call<S['StaffOrder']>('/staff/appointments/'+id+'/convert','POST',
        {appointment_version:version},'visit-'+id+'-'+version)
      if(appointmentId!==id || receipt!==storage(id))return
      if(!matchesServiceOrder(order,a.store_id,a.customer_id,a.items))throw Error('请核实原预约的服务单。')
      uni.removeStorageSync(receipt)
      services.value=order.service_record_ids;await openService(services.value[0])
    }catch(e){
      if(appointmentId!==id || receipt!==storage(id))return
      if(rejectedWrite(e,fresh))uni.removeStorageSync(receipt)
      error.value=(e as Error)?.message || '请核实本次预约的开单结果。'
    }finally{busy.value=false}
  }
  function choose(key:string,index:number){
    const tags=key==='general'?careTags:parts.find(part=>part.key===key)?.tags
    if(!tags?.[index])return
    checks.value[key]={result:index===0?'no_obvious_issue':index===tags.length-1?'unable_to_check':'abnormal',tags:[tags[index]]}
    decision.value=''
  }
  function precheck(type:S['ServiceCategory'], stopping=false){
    const care=type==='other', keys=care?['general']:parts.map(p=>p.key)
    if(keys.some(key=>!checks.value[key]))
      throw new Error(care?'请完成护理前检查。':'请逐项完成六项洗前检查。')
    const flags=keys.filter(key=>checks.value[key].result!=='no_obvious_issue')
    if(flags.some(key=>!checks.value[key].note?.trim()) || (flags.length && !stopping && decision.value!=='continue'))
      throw new Error('请记录异常或无法检查的说明，并确认主人同意继续。')
    return {check_kind:care?'independent_care':'wash_groom',
      ...Object.fromEntries(keys.map(key=>[key,{...checks.value[key],note:checks.value[key].note?.trim() || undefined}])),
      ...(stopping?{owner_decision:'stop'}:flags.length?{owner_decision:'continue'}:{})}
  }
  async function change(start:boolean){
    const current=record.value
    if(!current || busy.value)return
    const id=current.service_record_id
    const isCurrent=currentRecord(current)
    if(!isCurrent())return
    ownsFinishPrompt=null;busy.value=true;error.value=''
    try{
      let body:Record<string,unknown>={service_record_version:current.service_record_version}
      let media:S['ServicePhoto'][]=[]
      if(start){
        body={...body,...(appointmentVersion?{appointment_version:appointmentVersion}:{}),
          pre_service_check_items:precheck(current.service_type)}
      }else{
        if(abnormal.value===null || (abnormal.value && !note.value.trim())){ownsFinishPrompt=isCurrent;throw new Error(finishPrompt)}
        media=await preparePhotos(id,isCurrent)
        body={...body,post_service_has_new_abnormality:abnormal.value,...(abnormal.value?{new_abnormality_note:note.value.trim()}:{}),
          ...(summary.value.trim()?{service_summary:summary.value.trim()}:{}),media}
      }
      if(!isCurrent())return
      const key=start?startKey:finishKey
      const receipt=await api.call<S['StaffService']>('/staff/service-records/'+id+(start?'/start':'/complete'),'POST',body,key([id,body]))
      if(!isCurrent())return
      if(start)return await refreshAfterWrite(current)===true
      const proof=attachmentProof(receipt,current,media,true)
      if(!proof)throw new Error('服务提交结果待核对。请重试原提交，或打开原服务核对。')
      const kept=photos.drafts.value[id],scope=recordScope,r=retryEpoch
      const read=await refreshAfterWrite(current,proof)
      if(read!=='contradiction'&&scope()&&r===retryEpoch&&photos.drafts.value[id]===kept)delete photos.drafts.value[id]
      return read===true
    }catch(e){
      if(isCurrent()){
        error.value=(e as Error).message
        if((e as {status?:number}).status===409)await openService(id)
      }
    }finally{busy.value=false}
  }
  async function preparePhotos(id:string,isCurrent:()=>boolean){
    try{return await photos.prepare(id,isCurrent)}
    catch{throw new Error('照片尚未通过上传校验，已保留所选照片。请重试，或移除后继续。')}
  }
  async function choosePhoto(group:Group,stage:Stage){
    const current=record.value
    if(!current || busy.value)return
    const isCurrent=currentRecord(current)
    if(!isCurrent())return
    error.value=''
    if(photos.drafts.value[current.service_record_id]?.[group+':'+stage]?.attempt.phase==='confirm'){
      error.value='这张照片仍待核对。请重试原提交；如需更换，请先移除。';return
    }
    try{await photos.choose(current.service_record_id,group,stage,()=>!busy.value&&isCurrent())}
    catch{if(isCurrent())error.value='未能选取照片。'}
  }
  function removePhoto(group:Group,stage:Stage){
    if(record.value&&!busy.value&&currentRecord(record.value)())photos.remove(record.value.service_record_id,group,stage)
  }
  async function edit(action:'cancel'|'interrupt'|'reopen'|'result'|'care-items',input:Record<string,unknown>={}){
    const row=record.value
    if(!row || busy.value)return
    const id=row.service_record_id
    const isCurrent=currentRecord(row)
    if(!isCurrent())return
    busy.value=true;error.value=''
    try{
      const body:Record<string,unknown>=action==='care-items'
        ? {order_amount_version:row.order_amount_version,...input}
        : {service_record_version:row.service_record_version,...input}
      if(action==='cancel' && decision.value==='stop')body.pre_service_check_items=precheck(row.service_type,true)
      let media:S['ServicePhoto'][]=[]
      if(action==='result'){
        media=await preparePhotos(id,isCurrent)
        body.service_summary=summary.value.trim() || null
        if(media.length)body.media=media
      }
      if(!isCurrent())return
      const signature=[id,action,body]
      const receipt=await api.call<S['StaffService']>('/staff/service-records/'+id+'/'+action,action==='result'?'PATCH':'POST',body,editKey(signature))
      if(!isCurrent())return
      if(action!=='result'){
        editKey(signature,true)
        return await refreshAfterWrite(row)===true
      }
      const proof=attachmentProof(receipt,row,media,false)
      if(!proof)throw new Error('补图结果待核对。请重试原提交，或打开原服务核对。')
      const kept=photos.drafts.value[id],scope=recordScope,r=retryEpoch
      const read=await refreshAfterWrite(row,proof)
      if(read!=='contradiction'&&scope()&&r===retryEpoch&&photos.drafts.value[id]===kept){
        delete photos.drafts.value[id];editKey(signature,true)
      }
      return read===true
    }catch(e){if(isCurrent())error.value=(e as Error).message}
    finally{busy.value=false}
  }
  function completedHere(original:S['StaffService']){
    const latest=record.value
    return recordScope()&&!!latest&&sameService(latest,original)&&latest.service_internal_status==='completed'
  }
  return {record,photoDrafts:photos.drafts,choosePhoto,removePhoto,services,checks,decision,abnormal,note,summary,error,busy,appointment,order,convert,change,edit,choose,reset,openService,completedHere,keepPhotoRecovery}
}
