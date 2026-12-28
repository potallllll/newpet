import {computed,ref,watch} from 'vue'
import {holdRowLabel} from './hold-row'
import type {components} from '../../api-types'
import {miniapp} from '../../../../../shared/k2'

type S=components['schemas']
type View='ready'|'in_progress'|'pending_settlement'|'history'|'orders'|'holds'
export const businessViews:View[]=['ready','in_progress','pending_settlement','history','orders','holds']
export const businessLabels=['待接宠','服务中','待结算','洗美历史','订单','挂单']

export function businessWork(api:ReturnType<typeof miniapp>){
  const view=ref<View>('ready'), services=ref<S['StaffService'][] >([]),orders=ref<S['StaffOrderRead'][] >([])
  const holds=ref<S['Settlement'][] >([]),people=ref<Record<string,S['StoreCustomer']>>({})
  const filterPhone=ref(''),dateFrom=ref(''),dateTo=ref(''),type=ref(''),status=ref(''),payment=ref('')
  const holdState=ref<'open'|'released'>('open')
  const next=ref<string|null>(null),busy=ref(false),error=ref(''),loaded=ref(false)
  let generation=0
  function clearRows(){
    generation++;services.value=[];orders.value=[];holds.value=[];people.value={};next.value=null
    busy.value=false;error.value='';loaded.value=false
  }
  // A cursor and its rows belong to one exact set of business filters. A
  // synchronous reset also invalidates a phone search still resolving an ID.
  watch([view,filterPhone,dateFrom,dateTo,type,status,payment,holdState],clearRows,{flush:'sync'})
  function reset(){
    view.value='ready';holdState.value='open'
    filterPhone.value='';dateFrom.value='';dateTo.value='';type.value='';status.value='';payment.value=''
    clearRows()
  }
  function query(values:Record<string,string|undefined>){
    return Object.entries(values).filter(([,value])=>value).map(([key,value])=>key+'='+encodeURIComponent(value!)).join('&')
  }
  async function load(more=false){
    const cursor=more?next.value:null
    if(more && !cursor)return
    if(!more)clearRows()
    const seq=++generation,active=view.value,staff=api.context.value?.staff_context
    if(!staff)return
    const current=()=>seq===generation && staff.staff_id===api.context.value?.staff_context?.staff_id
      && staff.store_id===api.context.value?.staff_context?.store_id
    busy.value=true;error.value=''
    try{
      const phone=filterPhone.value.trim()
      let customer:string|undefined
      if(phone && active!=='holds'){
        const candidates=await api.all<S['StoreCustomer']>('/staff/customers?query='+encodeURIComponent(phone))
        if(!current())return
        const number=(s:string)=>s.replace(/^\+86/,'')
        const rows=candidates.filter(row=>number(row.customer_contact_mobile || '')===number(phone))
        if(rows.length>1)throw new Error('查到多份顾客资料，请从客户查询选择原资料。')
        if(!rows.length){if(current())loaded.value=true;return}
        customer=rows[0].customer_id
      }
      const common={cursor:cursor || undefined,limit:'15',customer_id:customer,payment_status:payment.value,
        date_from:dateFrom.value,date_to:dateTo.value}
      let found:S['StaffOrderRead'][]=[]
      if(active==='holds'){
        const path='/staff/holds?'+query({hold_state:holdState.value,order_type:type.value})
        const page=phone
          ? {items:await api.all<S['Settlement']>(path),next_cursor:null}
          : await api.call<S['HoldList']>(path+'&'+query({cursor:common.cursor,limit:'15'}))
        if(!current())return
        found=await Promise.all([...new Set(page.items.map(row=>row.order_id))].map(id=>api.call<S['StaffOrderRead']>('/staff/orders/'+id)))
        if(!current())return
        if(phone){
          const customers=await api.all<S['StoreCustomer']>('/staff/customers?query='+encodeURIComponent(phone))
          if(!current())return
          const matching=new Set(customers.map(row=>row.customer_id))
          found=found.filter(row=>row.order.order_id===phone || (row.customer_id!==null && matching.has(row.customer_id)))
          const ids=new Set(found.map(row=>row.order.order_id))
          page.items=page.items.filter(row=>ids.has(row.order_id))
        }
        holds.value=more?[...holds.value,...page.items]:page.items;next.value=page.next_cursor
      }else if(active==='orders'){
        const page=await api.call<S['StaffOrderList']>('/staff/orders?'+query({...common,order_type:type.value}))
        if(!current())return
        found=page.items;next.value=page.next_cursor
      }else{
        const page=await api.call<S['StaffServiceList']>('/staff/service-records?'+query({...common,view:active,
          service_type:type.value,service_internal_status:status.value}))
        if(!current())return
        services.value=more?[...services.value,...page.items]:page.items;next.value=page.next_cursor
        found=await Promise.all([...new Set(page.items.map(row=>row.order_id))].map(id=>api.call<S['StaffOrderRead']>('/staff/orders/'+id)))
      }
      if(!current())return
      orders.value=more?[...orders.value,...found.filter(row=>!orders.value.some(prior=>prior.order.order_id===row.order.order_id))]:found
      const ids=[...new Set(found.map(row=>row.customer_id).filter((id):id is string=>!!id && !people.value[id]))]
      const customers=await Promise.all(ids.map(id=>api.call<S['StoreCustomer']>('/staff/customers/'+id)))
      if(current()){customers.forEach(row=>people.value[row.customer_id]=row);loaded.value=true}
    }catch(e){if(current())error.value=(e as Error).message}
    finally{if(current())busy.value=false}
  }
  async function select(nextView:View){
    view.value=nextView;filterPhone.value='';dateFrom.value='';dateTo.value='';type.value='';status.value='';payment.value=''
    await load()
  }
  const holdLabels=computed(()=>{
    const staff=api.context.value?.staff_context
    const byOrder=new Map(orders.value.map(row=>[row.order.order_id,row] as const))
    return Object.fromEntries(holds.value.map(row=>{
      const order=byOrder.get(row.order_id),customer=order?.customer_id?people.value[order.customer_id]:undefined
      return [row.settlement_id,holdRowLabel(row,staff?.store_id,order,customer)]
    }))
  })
  function orderFor(id:string){return orders.value.find(row=>row.order.order_id===id)}
  function person(row?:S['StaffOrder']){
    return row?.customer_id?people.value[row.customer_id]?.customer_name || '本店顾客':'到店顾客'
  }
  function pet(row:S['StaffService']){
    const order=orderFor(row.order_id)
    return order?.customer_id?people.value[order.customer_id]?.pets.find(pet=>pet.pet_id===row.pet_id)?.pet_name || '宠物':'宠物'
  }
  return {view,services,orders,holds,holdLabels,filterPhone,dateFrom,dateTo,type,status,payment,holdState,
    next,busy,error,loaded,reset,load,select,orderFor,person,pet}
}
