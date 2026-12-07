import {ref} from 'vue'
import type {components} from '../../api-types'
import {actionKey,miniapp} from '../../../../shared/k2'
import {servicePhotos,type Group,type Stage} from './service-photos'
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
type Check=S['Inspection']

export function serviceWork(api:StaffApi){
  const photos=servicePhotos(api)
  const record=ref<S['StaffService']|null>(null), checks=ref<Record<string,Check>>({})
  const decision=ref(''),abnormal=ref<boolean|null>(null),note=ref(''),summary=ref('')
  const services=ref<string[]>([]), error=ref(''),busy=ref(false)
  let epoch=0,appointmentId='',appointmentVersion=''
  const startKey=actionKey(),finishKey=actionKey(),editKey=actionKey()
  function reset(){
    photos.drafts.value={}
    epoch++; appointmentId=''; services.value=[]; record.value=null; error.value=''
    checks.value={}; decision.value='';abnormal.value=null;note.value='';summary.value=''
  }
  function storage(id:string){return 'newpet:k3:'+api.context.value?.staff_context?.store_id+':appointment:'+id}
  async function openService(id:string){
    const n=++epoch
    record.value=null; checks.value={}; decision.value='';abnormal.value=null;note.value='';summary.value=''
    const [current,visit]=await Promise.all([api.call<S['StaffService']>('/staff/service-records/'+id),
      appointmentId?api.call<S['StaffAppointmentDetail']>('/staff/appointments/'+appointmentId):Promise.resolve(null)])
    if(n!==epoch || !api.context.value?.staff_context)return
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
    const saved=uni.getStorageSync(receipt)
    const version=saved?.pending || a.appointment_version
    uni.setStorageSync(receipt,{pending:version})
    try{
      const order=await api.call<S['StaffOrder']>('/staff/appointments/'+id+'/convert','POST',
        {appointment_version:version},'visit-'+id+'-'+version)
      if(appointmentId!==id || receipt!==storage(id))return
      uni.removeStorageSync(receipt)
      services.value=order.service_record_ids;await openService(services.value[0])
    }catch(e){
      if((e as {status?:number}).status===409)uni.removeStorageSync(receipt)
      error.value=(e as Error).message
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
    const user=api.context.value?.platform_user_id
    const isCurrent=()=>api.context.value?.platform_user_id===user && record.value?.service_record_id===id
    busy.value=true;error.value=''
    try{
      let body:Record<string,unknown>={service_record_version:current.service_record_version}
      if(start){
        body={...body,...(appointmentVersion?{appointment_version:appointmentVersion}:{}),
          pre_service_check_items:precheck(current.service_type)}
      }else{
        if(abnormal.value===null || (abnormal.value && !note.value.trim()))throw new Error('请确认复检结果，有新增异常时填写说明。')
        let media:S['ServicePhoto'][]
        try{media=await photos.prepare(id,isCurrent)}
        catch{throw new Error('照片尚未通过上传校验，已保留所选照片。请重试，或移除后完成服务。')}
        body={...body,post_service_has_new_abnormality:abnormal.value,...(abnormal.value?{new_abnormality_note:note.value.trim()}:{}),
          ...(summary.value.trim()?{service_summary:summary.value.trim()}:{}),media}
      }
      if(!isCurrent())return
      const key=start?startKey:finishKey
      await api.call('/staff/service-records/'+id+(start?'/start':'/complete'),'POST',body,key([id,body]))
      if(!start)delete photos.drafts.value[id]
      if(isCurrent())await openService(id)
    }catch(e){error.value=(e as Error).message
      if((e as {status?:number}).status===409 && record.value?.service_record_id===id)await openService(id)
    }finally{busy.value=false}
  }
  async function choosePhoto(group:Group,stage:Stage){
    const current=record.value
    if(!current || busy.value)return
    error.value=''
    try{await photos.choose(current.service_record_id,group,stage,()=>record.value===current)}
    catch(e){error.value=(e as Error).message || '未能选取照片。'}
  }
  function removePhoto(group:Group,stage:Stage){
    if(record.value && !busy.value)delete photos.drafts.value[record.value.service_record_id]?.[group+':'+stage]
  }
  async function edit(action:'cancel'|'interrupt'|'reopen'|'result'|'care-items',input:Record<string,unknown>={}){
    const row=record.value
    if(!row || busy.value)return
    const id=row.service_record_id
    const isCurrent=()=>record.value?.service_record_id===id && !!api.context.value?.staff_context
    busy.value=true;error.value=''
    try{
      const body:Record<string,unknown>=action==='care-items'
        ? {order_amount_version:row.order_amount_version,...input}
        : {service_record_version:row.service_record_version,...input}
      if(action==='cancel' && decision.value==='stop')body.pre_service_check_items=precheck(row.service_type,true)
      if(action==='result'){
        const media=await photos.prepare(id,isCurrent)
        body.service_summary=summary.value.trim() || null
        if(media.length)body.media=media
      }
      if(!isCurrent())return
      const signature=[id,action,body]
      await api.call('/staff/service-records/'+id+'/'+action,action==='result'?'PATCH':'POST',body,editKey(signature))
      editKey(signature,true)
      if(action==='result')delete photos.drafts.value[id]
      if(isCurrent())await openService(id)
      return true
    }catch(e){error.value=(e as Error).message}
    finally{busy.value=false}
  }
  return {record,photoDrafts:photos.drafts,choosePhoto,removePhoto,services,checks,decision,abnormal,note,summary,error,busy,appointment,order,convert,change,edit,choose,reset,openService}
}
