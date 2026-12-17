import type {miniapp} from './k2'

import {cursorOK,isId} from './wire-values'
export {isId} from './wire-values'

// Versions are decimal strings and can exceed Number.MAX_SAFE_INTEGER on the device.
export function oneVersionAfter(old:unknown,current:unknown){
  if(!isId(old)||!isId(current))return false
  let i=old.length-1
  while(i>=0&&old[i]==='9')i--
  return current===(i<0?'1':old.slice(0,i)+String(Number(old[i])+1))+'0'.repeat(old.length-1-i)
}
// Both catalogue endpoints expose one SKU per product in the current store.
// IDs are independent; neither SKU nor product is a surrogate for the other.
export function checkCatalogue(rows:{product_id:string,sku_id:string}[]){
  if(!rows.every(p=>isId(p?.product_id)&&isId(p.sku_id))||
    new Set(rows.map(p=>p.product_id)).size!==rows.length||new Set(rows.map(p=>p.sku_id)).size!==rows.length)
    throw Error('商品列表不完整或有重复，请刷新本店商品。')
}
type ProductQuantity={sku_id:string|null,requested_quantity:number}
export function matchingOrderLines(items:ProductQuantity[],expected?:ProductQuantity[]){
  if(!Array.isArray(items) || !items.length || items.some(x=>!isId(x?.sku_id) ||
    !Number.isInteger(x.requested_quantity)||x.requested_quantity<1))return false
  const counts=new Map(items.map(x=>[x.sku_id,x.requested_quantity]))
  return counts.size===items.length && (!expected || expected.length===items.length &&
    expected.every(x=>counts.get(x.sku_id)===x.requested_quantity))
}
export function integer(value:string|number,min=1){
  const raw=String(value).trim()
  if(!/^(0|[1-9]\d{0,9})$/.test(raw) || Number(raw)<min || Number(raw)>2147483647)
    throw new Error(min?'请填写大于 0 的整数数量。':'请填写不小于 0 的整数数量。')
  return Number(raw)
}
export const productStatus={pending:'门店确认中',pending_settlement:'待付款',completed:'交易已完成',
  cancelled:'已取消',in_progress:'处理中',interrupted:'已中止'}
export const productPayment={unpaid:'门店尚未登记收款',paid:'已登记收款',waived:'已免单',
  partially_refunded:'部分退款',refunded:'已退款'}

export type Miniapp=ReturnType<typeof miniapp>
export type Stamp={ok:()=>boolean}
export const stale=()=>new Error('门店、账号或页面已切换，请重新打开。')
export function assertLive(s:Stamp){if(!s.ok())throw stale()}
export function staffScope(api:Miniapp){
  const ctx=api.context.value,m=ctx?.staff_context
  return ctx && m?[ctx.platform_user_id,m.store_id,m.staff_id].join(':'):''
}
export async function listEvery<T>(api:Miniapp,s:Stamp,path:string,isPublic=false){
  const rows:T[]=[],seen=new Set<string>()
  let cursor:string|null=null
  do {
    assertLive(s)
    const target=path+(path.includes('?')?'&':'?')+'limit=50'+(cursor?'&cursor='+encodeURIComponent(cursor):'')
    const page:{items:T[],next_cursor:string|null}=await api.call(target,'GET',undefined,undefined,isPublic?'':undefined)
    assertLive(s)
    if(!Array.isArray(page?.items)||!cursorOK(page.next_cursor)||
      page.next_cursor!==null&&(!page.items.length||seen.has(page.next_cursor)))
      throw new Error('列表未能完整读取，请重试。')
    rows.push(...page.items);cursor=page.next_cursor
    if(cursor)seen.add(cursor)
  }while(cursor)
  return rows
}
export function compareId(a:string,b:string){return a.length-b.length || (a===b?0:a<b?-1:1)}
export function compareTimestamp(a:string,b:string){
  // Date.parse compares across offsets; retain sixth/seventh/etc. fractional digits on ties.
  const remainder=(t:string)=>(t.match(/:\d\d\.(\d+)/)?.[1]||'').padEnd(9,'0').slice(3)
  const ms=Date.parse(a)-Date.parse(b)
  if(ms)return ms
  const x=remainder(a),y=remainder(b)
  return x===y?0:x<y?-1:1
}
