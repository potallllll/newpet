import type {components} from '../../api-types'
import {orderPetTitle} from '../../../../../shared/order-pet-title'

type S=components['schemas']
/** Present an existing hold only. Never use a sibling batch or a cached customer from another order as the source of a title or of money. */
export function holdRowLabel(row:S['Settlement'],store:string|undefined,order?:S['StaffOrderRead'],customer?:S['StoreCustomer']){
 const fallback='订单 '+row.order_id
 const exact=!!store&&order?.order.store_id===store&&order.order.order_id===row.order_id&&
   order.settlements.some(batch=>batch.order_id===row.order_id&&batch.settlement_id===row.settlement_id&&
     batch.settlement_scope===row.settlement_scope&&batch.order_amount_version===row.order_amount_version)
 if(!exact||!order)return {title:fallback,glyph:'np-i-receipt',customer:''}
 const who=order.customer_id&&customer?.customer_id===order.customer_id?customer:null
 const party=who?.customer_name||''
 if(row.settlement_scope==='boarding_batch'){
  const count=new Set(row.boarding_ids).size
  // An order's item/pet list can contain siblings who are not in this departure batch.
  return {title:'寄养离店'+(count?' · '+count+' 只':''),glyph:'np-i-bed',customer:party}
 }
 const type=order.order.order_type
 const glyph=type==='product'?'np-i-bag':type==='boarding'?'np-i-bed':type==='wash_groom'?'np-i-bath':'np-i-receipt'
 const pet=who&&type!=='product'?orderPetTitle(order.items.map(i=>i.pet_id),who.pets):''
 const items=[...new Set(order.items.map(i=>i.item_name?.trim()).filter(Boolean))].join('、')
 return {title:[pet,items].filter(Boolean).join(' · ')||fallback,glyph,customer:party}
}
