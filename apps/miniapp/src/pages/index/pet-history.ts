import {ref,shallowRef} from 'vue'
import type {components} from '../../api-types'
import type {miniapp} from '../../../../shared/k2'
import {cursorOK,isId} from '../../../../shared/wire-values'
import {readableOrder,readableOrderRow,readableStay} from './customer-records'
import {currentResultState} from './current-result-state'

type S=components['schemas']
type Page<T>={items:T[],next_cursor:string|null}
type Subject={user:string,store:string,pet:string,token:string}
export type PetHistoryRow={kind:'service'|'boarding',id:string,order:string,pet:string,title:string,at:string,status:string}
const kinds={wash:'洗护',groom:'美容',other:'护理'}
const services={pending:'待开始',in_progress:'进行中',completed:'已完成',cancelled:'已取消',interrupted:'已终止'}
const stays={boarding:'在住',pending_settlement:'已离店 · 待结算',completed:'已结束',cancelled:'已取消'}
const bad=()=>new Error('HISTORY_SCOPE')
const same=(a:Subject|null,b:Subject)=>!!a&&a.user===b.user&&a.store===b.store&&a.pet===b.pet&&a.token===b.token

/** A pet profile is not an order filter by name. Join only the signed-in
 * customer's existing store order Link and own boarding projections, by ID.
 * No private staff response, new backend field, notification, or implicit acknowledgement. */
export function petHistory(api:ReturnType<typeof miniapp>,subject:()=>Subject|null){
 const rows=shallowRef<PetHistoryRow[]>([]),busy=ref(false),loaded=ref(false),more=ref(false),error=ref('')
 type Window={cursor:string|null|undefined,ids:Set<string>,cursors:Set<string>}
 const fresh=():Window=>({cursor:undefined,ids:new Set(),cursors:new Set()})
 let orders=fresh(),boardings=fresh(),seq=0,pagesRead=0
 function reset(){seq++;pagesRead=0;orders=fresh();boardings=fresh();rows.value=[];busy.value=false;loaded.value=false;more.value=false;error.value=''}
 async function load(append=false){
  if(append&&(busy.value||!more.value))return
  if(!append)reset()
  const s=subject(),n=++seq;if(!s||!isId(s.user)||!isId(s.store)||!isId(s.pet)||!s.token)return
  const valid=()=>n===seq&&same(subject(),s),guard=()=>{if(!valid())throw bad()}
  const prefix='/customer/stores/'+s.store
  async function read<T>(name:string,win:Window,verify:(v:T)=>boolean,identity:(v:T)=>string){
   if(win.cursor===null)return {items:[] as T[],next_cursor:null}
   const p=await api.call<Page<T>>(prefix+'/'+name+'?limit=8'+(win.cursor?'&cursor='+encodeURIComponent(win.cursor):''),'GET',undefined,undefined,s!.token);guard()
   if(!Array.isArray(p?.items)||p.items.length>8||!cursorOK(p.next_cursor)||p.next_cursor!==null&&(!p.items.length||win.cursors.has(p.next_cursor)))throw bad()
   const ids=new Set<string>();for(const x of p.items){if(!verify(x))throw bad();const key=identity(x);if(ids.has(key)||win.ids.has(key))throw bad();ids.add(key)}
   return p
  }
  function advance<T>(win:Window,page:Page<T>,identity:(r:T)=>string){win.cursor=page.next_cursor;if(win.cursor)win.cursors.add(win.cursor);page.items.forEach(x=>win.ids.add(identity(x)))}
  error.value='';busy.value=true
  try{
   const [op,bp]=await Promise.all([read<S['OrderListRow']>('orders',orders,o=>readableOrderRow(o,s.store),o=>o.order_id),read<S['CustomerBoarding']>('boardings',boardings,readableStay,b=>b.boarding_id)]);guard()
   const found:PetHistoryRow[]=[]
   for(const b of bp.items)if(b.pet_id===s.pet)found.push({kind:'boarding',id:b.boarding_id,order:b.order_id,pet:b.pet_id,title:'寄养',at:b.check_in_at,status:stays[b.boarding_status]})
   // At most two list reads or two service reads concurrently. Detail reads are
   // bounded by the existing list page and never acknowledged from this index.
   for(const o of op.items){
    if(!['wash_groom','independent_care'].includes(o.order_type))continue
    guard();const {data,ids}=await api.detailWithServices<S['CustomerOrder']>(prefix+'/orders/'+o.order_id,prefix);guard()
    if(!readableOrder(data,s.store,o.order_id)||data.order.created_at!==o.created_at)throw bad()
    const mine=data.items.filter(i=>i.pet_id===s.pet&&i.service_item_id);if(!mine.length)continue
    // A service order with this pet but no authenticated related link is not a proved empty history.
    if(!ids.length)throw bad()
    for(let at=0;at<ids.length;at+=2){
     const chunk=ids.slice(at,at+2),results=await Promise.all(chunk.map(id=>api.call<S['CustomerService']>(prefix+'/service-records/'+id,'GET',undefined,undefined,s.token)));guard()
     for(const [i,r] of results.entries()){
      if(r?.service_record_id!==chunk[i]||r.order_id!==o.order_id||!isId(r.pet_id)||!data.items.some(it=>it.pet_id===r.pet_id)||
       !Object.prototype.hasOwnProperty.call(kinds,r.service_type)||!Object.prototype.hasOwnProperty.call(services,r.service_customer_status)||currentResultState(r)==='invalid'||typeof r.service_result_viewed!=='boolean')throw bad()
      if(r.pet_id===s.pet)found.push({kind:'service',id:r.service_record_id,order:r.order_id,pet:r.pet_id,title:mine.length===1?mine[0].item_name:kinds[r.service_type],at:o.created_at,status:services[r.service_customer_status]})
     }
    }
   }
   guard();const merged=[...rows.value,...found],keys=merged.map(r=>r.kind+':'+r.id);if(new Set(keys).size!==keys.length)throw bad()
   advance(orders,op,o=>o.order_id);advance(boardings,bp,b=>b.boarding_id);pagesRead++
   rows.value=merged.sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));more.value=orders.cursor!==null||boardings.cursor!==null;loaded.value=true
  }catch{if(valid())error.value='暂时不能核对这只宠物的本店记录。请重新读取；已有原单不会改变。'}
  finally{if(n===seq)busy.value=false}
 }
 async function restoreLoaded(){
  const s=subject(),count=Math.max(1,pagesRead);if(!s)return
  let previous=seq
  for(let i=0;i<count;i++){
   if(!same(subject(),s)||seq!==previous||i&&(!more.value||error.value))return
   const expected=seq+(i?1:2);await load(i!==0);if(seq!==expected)return
   previous=seq
  }
 }
 return {rows,busy,loaded,more,error,load,reset,restoreLoaded}
}
