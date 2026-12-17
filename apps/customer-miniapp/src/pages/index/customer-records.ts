import {matchingOrderLines} from '../../../../shared/product-sales'
import type {components} from '../../api-types'
import {isId,money,zoned} from '../../../../shared/wire-values'

type S=components['schemas']
type Fields=Record<string,unknown>

// These endpoints have closed customer projections. A staff projection or a
// partial HTTP 200 is not a usable record, even when the outer ID matches.
function exact(v:unknown,keys:readonly string[]):v is Fields{
  return !!v && typeof v==='object' && !Array.isArray(v) && Object.keys(v).length===keys.length &&
    keys.every(k=>Object.prototype.hasOwnProperty.call(v,k))
}
const member=(v:unknown,values:readonly string[])=>typeof v==='string'&&values.includes(v)
const text=(v:unknown,max:number)=>typeof v==='string'&&v.length>0&&v.length<=2*max&&[...v].length<=max
const integer=(v:unknown,min:number)=>typeof v==='number'&&Number.isInteger(v)&&v>=min&&v<=2147483647
const totals=['original_receivable_amount','final_receivable_amount','paid_amount','refund_amount','payment_status']
function readableTotals(row:Fields){
  return (row.original_receivable_amount===null||money(row.original_receivable_amount)) &&
    (row.final_receivable_amount===null||money(row.final_receivable_amount)) &&
    money(row.paid_amount)&&money(row.refund_amount)&&member(row.payment_status,['unpaid','paid','waived','partially_refunded','refunded'])
}
export function readableOrderRow(row:unknown,store:string):row is S['OrderListRow']{
  return exact(row,['order_id','store_id','order_type','customer_visible_status','created_at',...totals]) &&
    isId(row.order_id)&&isId(store)&&row.store_id===store&&zoned(row.created_at)&&readableTotals(row) &&
    member(row.order_type,['wash_groom','independent_care','boarding','product']) &&
    member(row.customer_visible_status,['pending','in_progress','pending_settlement','completed','cancelled','interrupted'])
}
function item(r:unknown):r is S['OrderItem']{
  return exact(r,['order_item_id','pet_id','service_item_id','sku_id','item_name','requested_quantity',
    'confirmed_quantity','item_original_unit_price','item_original_amount']) && isId(r.order_item_id) &&
    [r.pet_id,r.service_item_id,r.sku_id].every(v=>v===null||isId(v)) && text(r.item_name,160) &&
    integer(r.requested_quantity,1)&&(r.confirmed_quantity===null||integer(r.confirmed_quantity,0)) &&
    money(r.item_original_unit_price)&&(r.item_original_amount===null||money(r.item_original_amount))
}
function settlement(r:unknown,id:string):r is S['CustomerSettlement']{
  if(!exact(r,['settlement_id','order_id','manual_adjustment_amount','settled_at',...totals]))return false
  const adjustment=r.manual_adjustment_amount
  return isId(r.settlement_id)&&r.order_id===id&&readableTotals(r)&&(r.settled_at===null||zoned(r.settled_at)) &&
    (adjustment===null||typeof adjustment==='string'&&money(adjustment.replace(/^-/,'')))
}
export function readableOrder(detail:unknown,store:string,id:string):detail is S['CustomerOrder']{
  return exact(detail,['order','items','settlements'])&&readableOrderRow(detail.order,store)&&detail.order.order_id===id &&
    Array.isArray(detail.items)&&detail.items.every(item)&&new Set(detail.items.map(i=>i.order_item_id)).size===detail.items.length &&
    Array.isArray(detail.settlements)&&detail.settlements.every(r=>settlement(r,id))&&
    new Set(detail.settlements.map(r=>r.settlement_id)).size===detail.settlements.length
}
function care(event:unknown):event is S['CustomerCare']{
  return exact(event,['boarding_event_id','boarding_event_type','boarding_event_content','boarding_event_media_refs','occurred_at']) &&
    isId(event.boarding_event_id)&&zoned(event.occurred_at)&&member(event.boarding_event_type,['feeding','walking','cage_cleaning','other']) &&
    (event.boarding_event_content===null||text(event.boarding_event_content,500))&&
    Array.isArray(event.boarding_event_media_refs)&&event.boarding_event_media_refs.every(v=>text(v,191)&&/\S/.test(v))
}
export function readableStay(row:unknown):row is S['CustomerBoarding']{
  return exact(row,['boarding_id','pet_id','order_id','boarding_status','check_in_at','expected_checkout_at',
    'actual_checkout_at','boarding_billable_nights','care_timeline']) &&
    isId(row.boarding_id)&&isId(row.order_id)&&isId(row.pet_id)&&
    member(row.boarding_status,['boarding','pending_settlement','completed','cancelled']) &&
    zoned(row.check_in_at)&&zoned(row.expected_checkout_at)&&(row.actual_checkout_at===null||zoned(row.actual_checkout_at)) &&
    (row.boarding_billable_nights===null||integer(row.boarding_billable_nights,0)) &&
    Array.isArray(row.care_timeline)&&row.care_timeline.every(care)&&
    new Set(row.care_timeline.map(c=>c.boarding_event_id)).size===row.care_timeline.length
}

// Only the server's empty cart can omit the version. An incomplete
// populated cart must never become an unconditional whole-cart PUT.
export function checkCart(row:S['Cart']){
  const items=row?.items
  if(!Array.isArray(items)||items.length>100||
    !(isId(row.cart_id)&&isId(row.row_version)||
      row.cart_id===null&&row.row_version===null&&items.length===0&&row.cart_note===null)||
    row.cart_note!==null&&typeof row.cart_note!=='string'||
    !items.every(x=>isId(x?.cart_item_id)&&isId(x.sku_id)&&Number.isInteger(x.cart_quantity)&&
      x.cart_quantity>=1&&x.cart_quantity<=2147483647)||
    new Set(items.map(x=>x.cart_item_id)).size!==items.length||new Set(items.map(x=>x.sku_id)).size!==items.length)
    throw Error('购物车信息不完整，请重新打开购物车。')
}

// Purchases receive a server-assigned order ID; reconcile the request by store,
// order type and submitted SKU quantities before discarding the original key.
export function purchaseReceipt(result:S['CustomerOrder'],store:string,expected?:S['ProductRequestLine'][]){
  return readableOrder(result,store,result?.order?.order_id)&&result.order.order_type==='product'&&
    result.order.customer_visible_status==='pending'&&matchingOrderLines(result.items,expected)
}
