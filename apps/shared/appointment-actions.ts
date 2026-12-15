import {ref} from 'vue'
import {actionKey, displayTime, miniapp} from './k2'

type Appointment = {appointment_id:string, appointment_version:string, appointment_type:string,
  requested_start_at:string, confirmed_start_at:string|null, boarding_checkout_at:string|null,
  active_proposal?:{reschedule_proposal_id:string}|null}

export function appointmentActions(api:ReturnType<typeof miniapp>,role:'staff'|'customer'){
  const busy=ref(false),error=ref(''),day=ref(''),time=ref(''),endDay=ref(''),endTime=ref(''),note=ref('')
  const key=actionKey()
  function setDates(row:Appointment){
    const at=displayTime(row.confirmed_start_at || row.requested_start_at)
    day.value=at.slice(0,10);time.value=at.slice(11,16)
    const checkout=row.boarding_checkout_at?displayTime(row.boarding_checkout_at):''
    endDay.value=checkout.slice(0,10);endTime.value=checkout.slice(11,16);note.value='';error.value=''
  }
  async function submit(row:Appointment,store:string,action:string,current:()=>boolean,after:()=>Promise<void>,
    items?:{pet_id:string,service_item_id?:string}[]){
    if(busy.value || !current())return
    busy.value=true;error.value=''
    try{
      const root=role==='staff'?'/staff/appointments':'/customer/stores/'+store+'/appointments'
      let suffix=action
      let body:Record<string,unknown>={appointment_version:row.appointment_version}
      if(action==='reschedule-proposals'){
        if(!day.value || !time.value)throw new Error('请选择新的到店时间。')
        body.requested_start_at=day.value+'T'+time.value+':00+08:00'
        if(items?.length)body.items=items
        if(row.appointment_type==='boarding'){
          if(!endDay.value || !endTime.value)throw new Error('请选择离店时间。')
          body.boarding_checkout_at=endDay.value+'T'+endTime.value+':00+08:00'
        }
      }
      if(['accept','decline','withdraw'].includes(action)){
        if(!row.active_proposal)return
        suffix='reschedule-proposals/'+row.active_proposal.reschedule_proposal_id+'/decide'
        body.decision=action==='decline'?'reject':action
      }
      if(role==='staff' && note.value.trim()){
        if(action==='reject' || action==='reschedule-proposals')body.store_response_reason=note.value.trim()
        if(action==='cancel' || action==='mark-no-show')body.audit_reason=note.value.trim()
      }
      const path=root+'/'+row.appointment_id+'/'+suffix,identity=[path,body]
      await api.call(path,'POST',body,key(identity))
      key(identity,true)
      if(current())await after()
    }catch(e){if(current())error.value=(e as Error).message}
    finally{busy.value=false}
  }
  return {busy,error,day,time,endDay,endTime,note,setDates,submit}
}
