import type {components} from '../../api-types'
import {isId,money,zoned} from '../../../../../shared/wire-values'

type S=components['schemas']
type Stay=S['StoreBoarding']
type Order=S['StaffOrder']

function unique(ids:string[]){
  return Array.isArray(ids)&&ids.length>0&&ids.every(isId)&&new Set(ids).size===ids.length
}

export function validStay(stay:Stay,id:string){
  return isId(id)&&stay?.boarding_id===id&&isId(stay.order_id)&&isId(stay.order_item_id)&&isId(stay.customer_id)&&
    isId(stay.pet_id)&&isId(stay.row_version)&&isId(stay.order_amount_version)&&money(stay.item_original_unit_price)&&
    ['in_store','checked_out','cancelled'].includes(stay.boarding_status)&&zoned(stay.check_in_at)&&zoned(stay.expected_checkout_at)&&
    (stay.actual_checkout_at===null||zoned(stay.actual_checkout_at))&&Array.isArray(stay.care_timeline)&&
    stay.care_timeline.every(e=>e?.boarding_id===id&&isId(e.boarding_event_id)&&isId(e.row_version)&&zoned(e.occurred_at))
}

export function validBoardingOrder(bill:Order,store:string,customer:string){
  return isId(bill?.order?.order_id)&&bill.order.store_id===store&&bill.order.order_type==='boarding'&&
    bill.customer_id===customer&&isId(bill.order_amount_version)&&unique(bill.boarding_ids)&&
    Array.isArray(bill.items)&&Array.isArray(bill.settlements)
}

// A multi-pet detail is assembled from separate reads. Reject a mixed-version
// snapshot; don't build a checkout from rows selected by array position alone.
export function linkedStays(bill:Order,stays:Stay[]){
  const items=new Map(bill.items.map(i=>[i.order_item_id,i]))
  const linked=new Set<string>()
  return stays.length===bill.boarding_ids.length&&items.size===bill.items.length&&stays.every((r,n)=>{
    if(!validStay(r,bill.boarding_ids[n])||r.order_id!==bill.order.order_id||r.customer_id!==bill.customer_id||
        r.order_amount_version!==bill.order_amount_version||linked.has(r.order_item_id))return false
    const line=items.get(r.order_item_id)
    linked.add(r.order_item_id)
    return line?.pet_id===r.pet_id&&line.item_original_unit_price===r.item_original_unit_price
  })
}

export function admissionReceipt(bill:Order,store:string,customer:string,pets:S['BoardingPetInput'][]){
  if(!validBoardingOrder(bill,store,customer)||bill.boarding_ids.length!==pets.length||bill.items.length!==pets.length)return false
  const prices=new Map(pets.map(p=>[p.pet_id,p.item_original_unit_price]))
  return bill.items.every(i=>isId(i?.pet_id)&&prices.get(i.pet_id)===i.item_original_unit_price&&prices.delete(i.pet_id))
}

export function batchReceipt(batch:S['Settlement'],order:string,settlement:string,chosen:string[]){
  const selected=new Set(chosen)
  return isId(batch?.settlement_id)&&(!settlement||batch.settlement_id===settlement)&&batch.order_id===order&&
    batch.settlement_scope==='boarding_batch'&&batch.settlement_status==='pending'&&isId(batch.order_amount_version)&&
    unique(batch.boarding_ids)&&batch.boarding_ids.length===selected.size&&batch.boarding_ids.every(id=>selected.has(id))
}

export function careReceipt(event:S['BoardingCare'],stay:string,id:string,body:Omit<S['BoardingCareEdit'],'row_version'>){
  return isId(event?.boarding_event_id)&&(!id||event.boarding_event_id===id)&&event.boarding_id===stay&&isId(event.row_version)&&
    event.boarding_event_type===body.boarding_event_type&&event.boarding_event_visibility===body.boarding_event_visibility&&
    // Legacy unchanged events may omit the optional false notification intent.
    (event.notify_customer===body.notify_customer||id!==''&&event.notify_customer===undefined&&
      body.notify_customer===false&&!body.boarding_abnormal_handling_status)&&
    event.boarding_abnormal_handling_status===body.boarding_abnormal_handling_status&&
    event.boarding_abnormal_handling_result===body.boarding_abnormal_handling_result&&
    event.boarding_event_content===body.boarding_event_content&&zoned(event.occurred_at)&&Date.parse(event.occurred_at)===Date.parse(body.occurred_at)&&
    JSON.stringify(event.boarding_event_media_refs??[])===JSON.stringify(body.boarding_event_media_refs??[])
}
