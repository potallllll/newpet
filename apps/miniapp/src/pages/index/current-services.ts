import {ref,shallowRef} from 'vue'
import type {components} from '../../api-types'
import type {miniapp} from '../../../../shared/k2'
import {currentResultState} from './current-result-state'
import {localClock,careNames} from '../../../../shared/boarding-clock'
import {readableOrderRow,readableOrder,readableStay} from './customer-records'
import {readableAppointmentList} from './appointment-submit'
type S=components['schemas']
type Api=ReturnType<typeof miniapp>
type Page<T>={items:T[],next_cursor:string|null}
export type ServiceCard={key:string,kind:'appointment'|'service'|'boarding',id:string,pet:string,title:string,status:string,
  tone:'go'|'wait'|'yes',summary:string,action:string,done:boolean,activity?:string,appointmentNote?:string,count?:number,media?:boolean}
type Session={store:string,user:string,token:string}
const bad=(hint='会话范围')=>new Error('FEED-CHECK:'+hint)
const clock=(s:string)=>localClock(s).slice(5,16).replace('-','/')
const dayNumber=(s:string)=>Date.parse(localClock(s).slice(0,10)+'T00:00:00Z')/86400000
const shortNote=(s:string)=>{const chars=Array.from(s);return chars.length>16?chars.slice(0,16).join('')+'…':s}
const serviceNames={wash:'洗护',groom:'美容',other:'护理'}
export function currentServices(api:Api,identity:()=>Session|null,petRows:()=>S['OwnerPet'][]){
 const rows=shallowRef<ServiceCard[]>([]),busy=ref(false),error=ref(''),ready=ref(false),more=ref(false),expanded=ref(false)
 const deferred=ref<string[]>([]);let stepName='列表'
 type Work=()=>Promise<ServiceCard|null>
 let epoch=0,stream:ReturnType<typeof discover>|undefined,account:Session|null=null
 function reset(){++epoch;stream=undefined;account=null;rows.value=[];busy.value=false;ready.value=false;more.value=false;error.value='';expanded.value=false;deferred.value=[]}
 function current(s:Session,n:number){const i=identity();return n===epoch&&!!i&&i.user===s.user&&i.store===s.store&&i.token===s.token}
 function discover(s:Session,n:number){
  const waitingVisits:ServiceCard[]=[];let queue:Work[]=[];let prepared=false
  const prefix='/customer/stores/'+s.store
  const assertCurrent=()=>{if(!current(s,n))throw bad()}
  const pets=new Map(petRows().map(p=>[p.pet_id,p]));const name=(id:string)=>pets.get(id)?.pet_name||''
  async function pageAll<T>(path:string,check:(p:Page<T>,cursor:string|null)=>boolean):Promise<T[]>{
   let cursor:string|null=null;const seen=new Set<string>(),all:T[]=[]
   do{
    assertCurrent()
    const data:Page<T>=await api.call(prefix+path+(path.includes('?')?'&':'?')+'limit=50'+(cursor?'&cursor='+encodeURIComponent(cursor):''),'GET',undefined,undefined,s.token)
    assertCurrent()
    if(!data||!Array.isArray(data.items)||!check(data,cursor)||data.next_cursor!==null&&
       (typeof data.next_cursor!=='string'||!data.next_cursor||seen.has(data.next_cursor)))throw bad(path==='/orders'?'订单列表':path==='/boardings'?'寄养列表':'预约列表')
    all.push(...data.items);cursor=data.next_cursor;if(cursor)seen.add(cursor)
   }while(cursor)
   return all
  }
  async function prepare(){
  const [orders,stays,appointments]=await Promise.all([
   pageAll<S['OrderListRow']>('/orders',p=>p.items.every(r=>readableOrderRow(r,s.store))),
   pageAll<S['CustomerBoarding']>('/boardings',p=>p.items.every(r=>readableStay(r)&&pets.has(r.pet_id))),
   pageAll<S['AppointmentSummary']>('/appointments',(p,c)=>readableAppointmentList(p,s.store,c))
  ])
  assertCurrent()
  const seen=new Set<string>(),eligible=orders.filter(o=>['wash_groom','independent_care'].includes(o.order_type) && !['cancelled','interrupted'].includes(o.customer_visible_status))
  // The order projection orders discovery only. Each card/status/pet comes from a
  // fresh allowed customer service response correlated to both its order and pet.
  function cardsOf(order:S['OrderListRow']):Work{return async()=>{
   assertCurrent()
   stepName='原单';const {data,ids}=await api.detailWithServices<S['CustomerOrder']>(prefix+'/orders/'+order.order_id,prefix)
   assertCurrent();if(!readableOrder(data,s.store,order.order_id))throw bad('原单内容')
   const services:Work[]=ids.map(id=>async()=>{
    assertCurrent()
    stepName='宠物服务';const v=await api.call<S['CustomerService']>(prefix+'/service-records/'+id,'GET',undefined,undefined,s.token)
    assertCurrent()
    if(!v||v.service_record_id!==id||v.order_id!==order.order_id||!pets.has(v.pet_id)||!(v.service_type in serviceNames)||
       !['pending','in_progress','completed','cancelled','interrupted'].includes(v.service_customer_status))throw bad('服务归属')
    const token='s:'+id,done=v.service_customer_status==='completed'
    if(seen.has(token)||v.service_customer_status==='cancelled'||v.service_customer_status==='interrupted')return null
    seen.add(token)
    if(done){const fact=currentResultState(v);if(fact==='invalid')throw bad('结果版本或已读事实');if(fact==='read')return null}
    const label=serviceNames[v.service_type]
    return {key:token,kind:'service',id,pet:v.pet_id,title:name(v.pet_id)+' · '+label,status:done?label+'完毕':v.service_customer_status==='pending'?'等待中':label+'中',tone:done?'yes':'go',summary:done?'本次服务记录已更新。':'进度由门店更新。',action:done?'查看本次服务结果':'查看详情',done}
   });queue=services.concat(queue);return null
  }}
  for(const o of eligible.filter(o=>['pending','in_progress'].includes(o.customer_visible_status)))queue.push(cardsOf(o))
  for(const b of stays){
   if(!['boarding','pending_settlement'].includes(b.boarding_status))continue
   const away=b.boarding_status==='pending_settlement',now=new Date().toISOString()
   const events=[...b.care_timeline].sort((a,b)=>Date.parse(b.occurred_at)-Date.parse(a.occurred_at)),ev=events[0]
   const days=Math.max(1,dayNumber(now)-dayNumber(b.check_in_at)+1)
   queue.push(async()=>({key:'b:'+b.boarding_id,kind:'boarding',id:b.boarding_id,pet:b.pet_id,title:name(b.pet_id)+' · 寄养',
    status:away?'已离店 · 待结算':'在住 · 第 '+days+' 天',tone:away?'wait':'go',
    summary:clock(b.check_in_at).slice(0,5)+' 至 '+clock(b.actual_checkout_at||b.expected_checkout_at).slice(0,5)+(away?'':' · 预计'),
    action:away?'查看费用':'查看寄养动态',done:false,
    activity:ev?(dayNumber(ev.occurred_at)===dayNumber(now)?clock(ev.occurred_at).slice(-5):clock(ev.occurred_at))+'　'+shortNote(ev.boarding_event_content||careNames[ev.boarding_event_type]):'暂无照护记录',
    count:events.filter(v=>dayNumber(v.occurred_at)===dayNumber(now)).length,
    media:events.some(v=>v.boarding_event_media_refs.length>0)}))
  }
  for(const a of appointments){
   if(!['pending','confirmed','awaiting_customer','awaiting_store'].includes(a.appointment_status))continue
   const ids=a.items.map(i=>i.pet_id),names=ids.map(name)
   if(!ids.length||names.some(n=>!n))throw bad('预约宠物')
   const changed=!!a.active_proposal
   waitingVisits.push({key:'a:'+a.appointment_id,kind:'appointment',id:a.appointment_id,pet:ids[0],
    title:names.join('、')+' · '+(a.appointment_type==='boarding'?'寄养':serviceNames[a.appointment_type]),
    status:changed?'待确认改期':a.appointment_status==='confirmed'?'已确认':'待确认',tone:'wait',
    summary:(a.confirmed_start_at?'确认到店　':'期望到店　')+clock(a.confirmed_start_at||a.requested_start_at),
    appointmentNote:a.active_proposal?'新提议：'+clock(a.active_proposal.requested_start_at)+'。原时间仍有效。':a.appointment_status==='pending'?'请等待门店确认。':'到店后由店员办理。',action:changed?'查看改期提议':'查看预约',done:false})
  }
  // Even a fully settled order can carry an unread result. Never infer it from payment.
  for(const o of eligible.filter(o=>!['pending','in_progress'].includes(o.customer_visible_status)))queue.push(cardsOf(o))
  }
  return {async next(){if(!prepared){await prepare();prepared=true}assertCurrent();const next=queue.shift();return next?await next():waitingVisits.shift()},
   takeVisits(limit:number){assertCurrent();return waitingVisits.splice(0,Math.max(0,limit))}}
 }
 async function step(target:number){
  const n=epoch,s=account,g=stream;if(!s||!g||busy.value||!current(s,n))return
  busy.value=true;error.value=''
  try{
   let work=0
   while(rows.value.length<target && work<24){
    const x=await g.next();if(!current(s,n))return
    if(x===undefined){more.value=false;stream=undefined;ready.value=true;break}
    if(x){
     // Keep the established active-service/boarding order. Verified recently finished
     // results belong before future visits; neither payment nor a clock is a service fact.
     const index=x.kind==='appointment'?-1:rows.value.findIndex(r=>r.kind==='appointment');
     rows.value=index<0?[...rows.value,x]:[...rows.value.slice(0,index),x,...rows.value.slice(index)]
    }
    work++
   }
   if(current(s,n)){
    // Long settled histories must not blank out an already verified booking list.
    // Work is bounded per interaction; remaining linked services stay available through More.
    if(work>=24&&rows.value.length<target)rows.value=[...rows.value,...g.takeVisits(target-rows.value.length)]
    ready.value=true
   }
  }catch(e){if(current(s,n)){
   const ex=e as {code?:string,name?:string,message?:string},known=ex.message?.startsWith('FEED-CHECK:')?ex.message.slice(11):''
   error.value=ex.code==='AUTH_REQUIRED'?'请重新核验顾客身份。':known?'未能核实'+known+'，请重新读取。':'暂时无法读取'+stepName+'（'+(ex.name==='TypeError'?'显示兼容性':ex.name==='ReferenceError'?'显示组件':'请求未完成')+'）。';
stream=undefined;more.value=false;ready.value=false}}
  finally{if(current(s,n))busy.value=false}
 }
 async function refresh(){const s=identity();reset();stepName='列表';if(!s)return;account=s;more.value=true;stream=discover(s,epoch);await step(4)}
 async function next(){expanded.value=true;await step(rows.value.length+12)}
 function remove(key:string){rows.value=rows.value.filter(v=>v.key!==key)}
 function defer(key:string){if(!deferred.value.includes(key))deferred.value=[...deferred.value,key]}
 return {rows,busy,error,ready,more,expanded,deferred,refresh,reset,next,remove,defer}
}
