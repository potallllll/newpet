import type {components} from '../../api-types'
type S=components['schemas']
// Compare the public economic terms, not the order of JSON object members or of
// a set of scoped IDs. Unknown, missing or duplicate scope data is not a receipt.
export function sameTemplateTerms(a:S['CouponTemplateTerms'],b:S['CouponTerms']|undefined){
 if(!b||!a?.applicable_scope||!b.applicable_scope)return false
 for(const key of ['coupon_type','discount_amount','minimum_spend','max_discount_amount','validity_days'] as const){
   if(a[key]!==b[key])return false
 }
 // Money fields are fixed two-decimal strings in this contract. Rates alone
 // accept 1–4 decimal places: compare 0.90 and 0.9 without binary floating point.
 if(a.discount_rate!==undefined||b.discount_rate!==undefined){
   const rate=(x:unknown)=>typeof x==='string'&&/^0\.(?=[0-9]{0,3}[1-9])[0-9]{1,4}$/.test(x)?x.replace(/0+$/,''):null
   const expected=rate(a.discount_rate);if(!expected||expected!==rate(b.discount_rate))return false
 }
 const sameSet=(x:unknown,y:unknown)=>{
   if(x===undefined||y===undefined)return x===y
   if(!Array.isArray(x)||!Array.isArray(y)||x.length!==y.length||!x.every(k=>typeof k==='string')||!y.every(k=>typeof k==='string'))return false
   const want=new Set(x);return want.size===x.length&&new Set(y).size===y.length&&y.every(k=>want.has(k))
 }
 return ['business_types','service_item_ids','sku_ids'].every(k=>{
   const key=k as keyof S['CouponScope'];return sameSet(a.applicable_scope[key],b.applicable_scope[key])
 })
}
