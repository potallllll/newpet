// Shared wire formats. Keep IDs as decimal strings even beyond Number.MAX_SAFE_INTEGER.
export const isId=(v:unknown):v is string=>typeof v==='string' && /^[1-9]\d{0,19}$/.test(v) && (v.length<20 || v<='18446744073709551615')
export const money=(v:unknown):v is string=>typeof v==='string' && /^(0|[1-9][0-9]{0,16})\.[0-9]{2}$/.test(v)
export const cursorOK=(v:unknown):v is string|null=>v===null || typeof v==='string'&&v.length>0&&v.length<=2048

// Date.parse alone normalizes impossible dates such as February 30.
export function zoned(value:unknown):value is string{
  if(typeof value!=='string'||!/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value))return false
  const date=value.slice(0,10)
  return Number.isFinite(Date.parse(value)) && new Date(date+'T00:00:00Z').toISOString().slice(0,10)===date
}
