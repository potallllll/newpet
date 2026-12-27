import {computed,ref,shallowRef,watch,type Ref} from 'vue'
import type {components} from '../../api-types'
import type {miniapp} from '../../../../../shared/k2'
import {isId,money} from '../../../../../shared/wire-values'
type S=components['schemas']
type Entry=S['WorkflowEntry']
type Fact={type:'regular'|'held'|'closed',amount:string|null,scope:'whole_order'|'boarding_batch'}
/** Presentation classification only. A workbench relation is not proof of a debt,
 * an overdue date or a hold. When evidence is missing keep the original neutral link. */
export function deskPresentation(api:ReturnType<typeof miniapp>,desk:Ref<S['Workbench']|null>,identity:()=>string){
 const facts=shallowRef<Record<string,Fact>>({}),petNames=ref<string[]>([]),expandedDue=ref(false),expandedBoard=ref(false)
 let epoch=0
 const key=(e:Entry)=>e.order_id+':'+e.resource_id
 const stamp=ref('')
 const snapshot=()=>api.phase.value==='ready'&&api.context.value?.staff_context&&identity()===stamp.value?desk.value:null
 const regular=computed(()=>(snapshot()?.exception_and_due||[]).filter(e=>e.kind==='settlement'&&facts.value[key(e)]?.type==='regular'))
 const issues=computed(()=>(snapshot()?.exception_and_due||[]).filter(showIssue))
 const uncertain=computed(()=>(snapshot()?.exception_and_due||[]).filter(e=>e.kind==='settlement'&&!facts.value[key(e)]))
 function showIssue(e:Entry){return e.kind!=='settlement'||facts.value[key(e)]?.type==='held'}
 const activeCount=computed(()=>new Set((snapshot()?.active_boarding||[]).map(e=>e.resource_id)).size)
 function reset(){epoch++;stamp.value='';facts.value={};petNames.value=[];expandedDue.value=false;expandedBoard.value=false}
 async function hydrate(){
  reset();const snapshot=desk.value,token=identity(),rev=epoch
  if(!snapshot||!token||api.phase.value!=='ready'||!api.context.value?.staff_context)return
  const valid=()=>epoch===rev&&desk.value===snapshot&&identity()===token&&api.phase.value==='ready'&&!!api.context.value?.staff_context
  stamp.value=token
  const tasks=snapshot.exception_and_due.filter(e=>e.kind==='settlement'&&isId(e.resource_id)&&isId(e.order_id))
  let next=0
  async function worker(){
   while(valid()&&next<tasks.length){const e=tasks[next++]
    try{const row=await api.call<S['Settlement']>('/staff/orders/'+e.order_id+'/settlements/'+e.resource_id)
     if(!valid())return
     if(row?.order_id!==e.order_id||row.settlement_id!==e.resource_id||typeof row.order_on_hold!=='boolean'||
         !['whole_order','boarding_batch'].includes(row.settlement_scope)||!['pending','paid','waived','cancelled'].includes(row.settlement_status)||
         row.final_receivable_amount!==null&&!money(row.final_receivable_amount))continue
     const type=row.settlement_status!=='pending'?'closed':row.order_on_hold?'held':'regular'
     facts.value={...facts.value,[key(e)]:{type,amount:row.final_receivable_amount,scope:row.settlement_scope}}
    }catch{/* Neutral original link remains reachable; a failed read is never classified as collectible. */}
   }
  }
  // Request names for at most two visible examples. Never show a staff/customer
  // identifier as a pet name or retain returned contact details.
  async function labels(){const out:string[]=[]
   for(const e of snapshot!.active_boarding.slice(0,2)){
    if(!valid())return
    try{const b=await api.call<S['StoreBoarding']>('/staff/boardings/'+e.resource_id)
     if(!valid()||b?.boarding_id!==e.resource_id||b.order_id!==e.order_id||!isId(b.customer_id)||!isId(b.pet_id))continue
     const c=await api.call<S['StoreCustomer']>('/staff/customers/'+b.customer_id)
     if(!valid())return
     const p=c?.customer_id===b.customer_id&&Array.isArray(c.pets)?c.pets.find(v=>v.pet_id===b.pet_id):undefined
     if(p?.pet_name)out.push(p.pet_name)
    }catch{/* No unauthorized/name-by-guess fallback. */}
   }
   if(valid())petNames.value=out
  }
  await Promise.all([worker(),worker(),worker(),labels()])
 }
 watch(desk,()=>{void hydrate()},{flush:'sync'})
 watch(identity,reset,{flush:'sync'})
 return {facts,regular,issues,uncertain,activeCount,expandedDue,expandedBoard,petNames,showIssue,fact:(e:Entry)=>facts.value[key(e)],reset}
}
