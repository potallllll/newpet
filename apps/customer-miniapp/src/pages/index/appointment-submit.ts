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

function receiptId(row:S['AppointmentSummary']|undefined,store:string){
  // The create response and all its idempotent replays carry the original pending audit snapshot.
  return row?.store_id===store && row.appointment_status==='pending' && isId(row.appointment_id)
    && isId(row.appointment_version) && typeof row.requested_start_at==='string'
    && Number.isFinite(Date.parse(row.requested_start_at)) && Array.isArray(row.items) && row.items.length
    ? row.appointment_id : ''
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
      const id=receiptId(row,store)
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
