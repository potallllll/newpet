// A displayed value always means Beijing wall time, regardless of the phone's timezone.
const hour=3600000, day=24*hour
export function localClock(instant=new Date().toISOString()){
  const v=new Date(Date.parse(instant)+8*hour)
  if(!Number.isFinite(v.getTime()))return ''
  return v.toISOString().slice(0,23).replace('T',' ').replace(/\.000$/,'')
}
export function toInstant(wall:string){
  const m=/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})(?::(\d{2})(\.\d{1,3})?)?$/.exec(wall)
  if(!m)throw new Error('请填写完整的北京时间。')
  const local=m[1]+'T'+m[2]+':'+(m[3] || '00')+(m[4] || '')
  const iso=local+'+08:00', ms=Date.parse(iso)
  if(!Number.isFinite(ms) || new Date(ms+8*hour).toISOString().slice(0,19)!==local.slice(0,19))
    throw new Error('日期或时间无效，请核对。')
  return iso
}
export function nights(start:string,end:string){
  const a=Date.parse(toInstant(start)), b=Date.parse(toInstant(end))
  if(b<a)throw new Error('实际离店不能早于入住。')
  // The difference counts boundaries in (start,end], including exactly 03:00 only at the end.
  return Math.floor((b+5*hour)/day)-Math.floor((a+5*hour)/day)
}
export function baseFee(rate:string,n:number){
  // Integer decimal multiplication, without float rounding or BigInt requirements on old miniapp engines.
  if(!/^\d+\.\d{2}$/.test(rate) || !Number.isSafeInteger(n) || n<0)return ''
  let carry=0, out=''
  for(const digit of rate.replace('.','').split('').reverse()){
    const v=Number(digit)*n+carry;out=String(v%10)+out;carry=Math.floor(v/10)
  }
  const cents=((carry?String(carry):'')+out).replace(/^0+(?=\d)/,'').padStart(3,'0')
  return cents.slice(0,-2)+'.'+cents.slice(-2)
}
// Signed fen addition for multi-pet quotes and the original batch's retained adjustment.
export function sumMoney(values:string[]){
  let cents='0',sign=1
  const norm=(s:string)=>s.replace(/^0+(?=\d)/,'')
  function combine(a:string,b:string,subtract:boolean){
    let result='',carry=0
    for(let i=a.length-1,j=b.length-1;i>=0 || j>=0 || (!subtract && carry);i--,j--){
      let n=Number(a[i] || '0')+(subtract?-1:1)*Number(b[j] || '0')+carry
      carry=subtract?(n<0?-1:0):Math.floor(n/10);n=(n+10)%10;result=String(n)+result
    }
    return norm(result)
  }
  for(const val of values){
    if(!/^-?\d+\.\d{2}$/.test(val))throw new Error('金额格式无效。')
    const s=val[0]==='-'?-1:1, part=norm(val.replace(/[-.]/g,''))
    if(s===sign)cents=combine(cents,part,false)
    else if(part.length>cents.length || (part.length===cents.length && part>cents)){
      cents=combine(part,cents,true);sign=s
    }else cents=combine(cents,part,true)
    if(cents==='0')sign=1
  }
  const v=cents.padStart(3,'0')
  return (sign<0?'-':'')+v.slice(0,-2)+'.'+v.slice(-2)
}
export const careNames={feeding:'喂食',walking:'遛狗',cage_cleaning:'清扫笼子',other:'其他'}
export const careTypes=['feeding','walking','cage_cleaning','other'] as const
