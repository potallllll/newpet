import {computed,getCurrentScope,onScopeDispose,shallowReactive,watch} from 'vue'
import type {components} from '../../api-types'
import {actionKey,ApiError} from '../../../../shared/k2'
import type {miniapp} from '../../../../shared/k2'

type S=components['schemas']
type AppointmentApi=Pick<ReturnType<typeof miniapp>,'call'|'context'|'phase'>
type Attempt=Readonly<{user:string,store:string,key:string,json:string,sending:boolean,needsCheck:boolean}>
type Receipt=Readonly<{store:string,id:string,current:()=>boolean}>

function definitelyRefused(e:unknown):e is ApiError{
  if(!(e instanceof ApiError) || !e.trustedProblem)return false
  switch(e.status){
    case 400:return e.code==='INVALID_REQUEST'
    case 404:return e.code==='NOT_FOUND'
    case 409:return e.code==='CUSTOMER_LINK_REQUIRED'
    case 422:return ['STORE_NOT_OPEN','TIME_WINDOW_CLOSED','CHECKOUT_TIME_INVALID'].includes(e.code)
    case 429:return e.code==='TOO_MANY_REQUESTS'
    default:return false
  }
}

const isId=(id:unknown):id is string=>typeof id==='string' && /^[1-9][0-9]{0,19}$/.test(id)
    && (id.length<20 || id<='18446744073709551615')

// Only a zoned date-time can identify an instant across a Beijing picker and UTC responses.
function zoned(value:unknown):value is string{
  if(typeof value!=='string'||!/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value))return false
  const date=value.slice(0,10)
  return Number.isFinite(Date.parse(value)) && new Date(date+'T00:00:00Z').toISOString().slice(0,10)===date
}

function sameTime(actual:unknown,expected:unknown){
  // The picker requests whole minutes. Date.parse silently truncates sub-millisecond fractions.
  return zoned(actual) && zoned(expected) && !/\.\d*[1-9]/.test(actual) && Date.parse(actual)===Date.parse(expected)
}

function receiptId(row:S['AppointmentSummary']|undefined,attempt:Attempt){
  // Only a matching pending creation snapshot unlocks the form; even an immediate expiry stays
  // unresolved. The live GET may already show a different status or an amended appointment.
  // Summary never echoes special_request: resend the frozen JSON, never infer success from history.
  const input:S['AppointmentInput']=JSON.parse(attempt.json)
  if(!row || row.store_id!==attempt.store || row.appointment_status!=='pending' || !isId(row.appointment_id)
    || !isId(row.appointment_version) || row.confirmed_start_at!==null || row.active_proposal!==null
    || row.store_response_reason!==null || row.appointment_cancel_reason!==null
    || row.appointment_type!==input.appointment_type || !sameTime(row.requested_start_at,input.requested_start_at)
    || !Array.isArray(row.items) || !row.items.length || row.items.length!==input.items.length)return ''
  const boarding=input.appointment_type==='boarding'
  if(boarding ? !sameTime(row.boarding_checkout_at,input.boarding_checkout_at) : row.boarding_checkout_at!==null)return ''
  const remaining=new Map(input.items.map(item=>[item.pet_id,item.service_item_id]))
  for(const item of row.items){
    if(!isId(item?.pet_id) || !remaining.has(item.pet_id))return ''
    if(boarding ? item.service_item_id!==undefined :
      !isId(item.service_item_id) || remaining.get(item.pet_id)!==item.service_item_id)return ''
    remaining.delete(item.pet_id)
  }
  return row.appointment_id
}

const ordinaryAppointmentStates=new Set(['pending','confirmed','cancelled','completed','expired','rejected'])

function textOrNull(value:unknown,limit:number){
  return value===null || (typeof value==='string' && !!value.length && value.length<=2*limit && Array.from(value).length<=limit)
}

function readablePets(items:unknown){
  if(!Array.isArray(items) || !items.length)return false
  const pets=new Set<string>()
  for(const item of items){
    if(!isId(item?.pet_id) || pets.has(item.pet_id) || (item.service_item_id!==undefined && !isId(item.service_item_id)))return false
    pets.add(item.pet_id)
  }
  return true
}

// Boarding always supplies an expected checkout; accepted changes keep it after the effective arrival.
function readableCheckout(value:unknown,kind:S['AppointmentType'],arrival:string){
  return kind==='boarding' ? zoned(value) && Date.parse(value)>Date.parse(arrival) : value===null
}

// CustomerAppointmentDetail and AppointmentSummary share these frozen projection conditions.
function readableAppointmentProjection(row:S['AppointmentSummary']){
  const {appointment_status:status,appointment_type:kind,active_proposal:proposal}=row
  if(!isId(row.appointment_id) || !isId(row.store_id) || !isId(row.appointment_version) || !['wash','groom','boarding'].includes(kind)
    || !zoned(row.requested_start_at) || (row.confirmed_start_at!==null && !zoned(row.confirmed_start_at))
    || !readableCheckout(row.boarding_checkout_at,kind,row.confirmed_start_at ?? row.requested_start_at)
    || !readablePets(row.items) || !textOrNull(row.store_response_reason,255)
    || (row.appointment_cancel_reason!==null && (row.appointment_cancel_reason!=='no_show' || status!=='cancelled')))return false
  if(ordinaryAppointmentStates.has(status))return proposal===null
  const proposer=status==='awaiting_customer'?'staff':status==='awaiting_store'?'customer':null
  return !!proposer && proposal?.reschedule_proposed_by_actor_type===proposer
    && isId(proposal.reschedule_proposal_id) && zoned(proposal.reschedule_proposal_expires_at) && zoned(proposal.requested_start_at)
    && readableCheckout(proposal.boarding_checkout_at,kind,proposal.requested_start_at)
    && readablePets(proposal.items) && textOrNull(proposal.store_response_reason,255)
}

// Do not compare a valid live revision to the original submission or the client clock.
export function readableAppointment(row:S['CustomerAppointmentDetail']){
  return readableAppointmentProjection(row) && textOrNull(row.special_request,500)
}

// History is a read aid, never evidence that an ambiguous submission succeeded or failed.
export function readableAppointmentList(page:S['AppointmentList']|undefined,store:string,cursor:string|null):page is S['AppointmentList']{
  return !!page && Array.isArray(page.items) && textOrNull(page.next_cursor,2048)
    && (page.next_cursor===null || page.next_cursor!==cursor)
    && page.items.every(row=>row?.store_id===store && readableAppointmentProjection(row))
}

/** An ambiguous outcome is not a blank draft. The original request exists only in this page's memory. */
export function appointmentSubmission(api:AppointmentApi,currentStore:()=>string){
  const attempts=shallowReactive(new Map<string,Attempt>())
  let owner='',epoch=0
  const user=()=>api.phase.value==='ready'?api.context.value?.platform_user_id || '':''
  watch([currentStore,()=>api.phase.value,()=>api.context.value?.platform_user_id],([,phase,id])=>{
    ++epoch
    if(phase==='login' || phase==='phone' || phase==='rebind'){
      attempts.clear();owner=''
    }else if(id && id!==owner){
      attempts.clear();owner=id
    }
    // A transient session check or store picker never uses a previous account's results.
    // When the same authenticated user returns, the corresponding in-memory request is still usable.
  },{flush:'sync',immediate:true})
  if(getCurrentScope())onScopeDispose(()=>{++epoch;attempts.clear();owner=''})

  const active=()=>user() && user()===owner?attempts.get(currentStore()):undefined
  const pending=computed(()=>!!active()?.needsCheck)

  async function send(attempt:Attempt):Promise<Receipt|null>{
    const seq=epoch,{store,user:account}=attempt
    const current=()=>seq===epoch && user()===account && owner===account && currentStore()===store
    attempts.set(store,attempt)
    try{
      const row=await api.call<S['AppointmentSummary']>('/customer/stores/'+store+'/appointments','POST',
        JSON.parse(attempt.json),attempt.key)
      const id=receiptId(row,attempt)
      if(id && current() && attempts.get(store)===attempt){
        attempts.delete(store)
        return {store,id,current}
      }
    }catch(e){
      // A later refusal cannot settle an earlier unknown request.
      if(!attempt.needsCheck && current() && attempts.get(store)===attempt && definitelyRefused(e)){
        attempts.delete(store)
        throw new ApiError(e.status,e.code)
      }
    }
    if(attempts.get(store)===attempt)attempts.set(store,{...attempt,sending:false,needsCheck:true})
    return null
  }

  async function start(body:S['AppointmentInput']){
    const store=currentStore(),account=user()
    if(!store || !account || account!==owner || attempts.has(store))return null
    return send({store,user:account,key:actionKey()(null),json:JSON.stringify(body),sending:true,needsCheck:false})
  }

  async function retry(){
    const attempt=active()
    if(!attempt?.needsCheck || attempt.sending)return null
    return send({...attempt,sending:true})
  }

  return {pending,start,retry}
}
