import {baseFee,sumMoney} from '../../../../shared/boarding-clock'
import {integer} from '../../../../shared/product-sales'

// Display-only estimates for a requested quantity. Decimal strings stay exact;
// a missing/unavailable current offer must never become ¥0 or a payable amount.
export function referenceLine(price:unknown,quantity:unknown):string|null{
  if(typeof price!=='string'||!/^(0|[1-9]\d{0,16})\.\d{2}$/.test(price)||
      typeof quantity!=='string'&&typeof quantity!=='number')return null
  try{return baseFee(price,integer(quantity))||null}catch{return null}
}
export function referenceTotal(lines:ReadonlyArray<string|null>):string|null{
  if(!lines.length||!lines.every((s):s is string=>typeof s==='string'&&/^(0|[1-9]\d*)\.\d{2}$/.test(s)))return null
  return sumMoney([...lines])
}
export function nextRequestedQuantity(raw:string|number,step:-1|1):string|null{
  try{const n=integer(raw)+step;return n>=1&&n<=2147483647?String(n):null}catch{return null}
}
