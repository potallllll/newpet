import { ref, watch, onBeforeUnmount } from 'vue'
import { displayTime } from '../../../../shared/k2'
import type { miniapp } from '../../../../shared/k2'
import type { components } from '../../api-types'

type S = components['schemas']
type Filter = '' | S['OrderType']
type Api = ReturnType<typeof miniapp>
type LinkedRead = (store: string, id: string, current: () => boolean) => Promise<boolean>
type Dict = Record<string, unknown>
export type HistoryRow = {
  key: string; title: string; when: string; lines: string[]; orderId: string | null; linkLabel: string
}
const orderLabels = {wash_groom:'洗美',independent_care:'独立护理',boarding:'寄养',product:'商品'} as const
const visible = {pending:'待处理',in_progress:'进行中',pending_settlement:'待结算',completed:'已完成',cancelled:'已取消',interrupted:'已中止'}
const payments = {unpaid:'未收款',paid:'已收款',waived:'已免单',partially_refunded:'部分退款',refunded:'已退款'}
const coupons = {available:'可用',locked:'结算锁定中',used:'已使用',expired:'已过期',removed:'已移除'}
const categories = {wash:'洗护',groom:'美容',other:'其他',boarding:'寄养',product:'商品'}
export const historyFilters: {id: Filter; label: string}[] = [
  {id:'',label:'全部'}, {id:'wash_groom',label:'洗美'}, {id:'independent_care',label:'护理'},
  {id:'boarding',label:'寄养'}, {id:'product',label:'商品'}
]

function invalid(): never { throw new Error('invalid history read') }
const rec = (v:unknown): v is Dict => !!v && typeof v==='object' && !Array.isArray(v)
const owns = (obj:object,k:string) => Object.prototype.hasOwnProperty.call(obj,k)
const named = <T extends Record<string,string>>(m:T,v:unknown): v is Extract<keyof T,string> => typeof v==='string' && owns(m,v)
const only = (o:Dict,keys:string[]) => Object.keys(o).every(k=>keys.includes(k))
const id = (v:unknown): v is string => typeof v==='string' && /^[1-9][0-9]{0,19}$/.test(v) && (v.length<20 || v<='18446744073709551615')
const money = (v:unknown): v is string => typeof v==='string' && /^(0|[1-9][0-9]{0,16})\.[0-9]{2}$/.test(v)
const ts = (v:unknown): v is string => typeof v==='string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(v) && Number.isFinite(Date.parse(v))
const local = (v:string) => displayTime(v)+'（北京时间）'
const amount = (v:string|null) => v===null?'待确认':'¥'+v
const cursorOK = (v:unknown): v is string|null => v===null || typeof v==='string'&&v.length>0&&v.length<=2048

function termsLines(t:unknown): string[] {
  if(!rec(t) || !only(t,['coupon_type','minimum_spend','discount_amount','discount_rate','max_discount_amount','applicable_scope','validity_days'])) return invalid()
  const types={full_reduction:'满减',direct_discount:'直减',percentage_discount:'折扣'}
  const kind=t.coupon_type, s=t.applicable_scope
  if(!named(types,kind)||!Number.isInteger(t.validity_days)||Number(t.validity_days)<1||Number(t.validity_days)>2147483647
     ||!rec(s)||!only(s,['business_types','service_item_ids','sku_ids'])||!Array.isArray(s.business_types)
     ||s.business_types.length<1||s.business_types.length>6) return invalid()
  const names=s.business_types.map(k=>named(categories,k)?categories[k]:invalid())
  const lines=[types[kind]]
  for(const field of ['minimum_spend','discount_amount','max_discount_amount'] as const){
    if(!owns(t,field))continue
    const v=t[field];if(!money(v) || (field!=='minimum_spend'&&v==='0.00'))return invalid()
    lines.push(({minimum_spend:'使用门槛 ',discount_amount:'减免 ',max_discount_amount:'最多优惠 '})[field]+amount(v))
  }
  if(owns(t,'discount_rate')){
    if(typeof t.discount_rate!=='string'||!/^0\.[0-9]{1,4}$/.test(t.discount_rate))return invalid()
    lines.push('折扣率 '+t.discount_rate)
  }
  lines.push('适用：'+names.join('、'))
  for(const field of ['service_item_ids','sku_ids'] as const){
    if(!owns(s,field))continue
    const arr=s[field];if(!Array.isArray(arr)||arr.length>100||!arr.every(id))return invalid()
    if(arr.length)lines.push(field==='sku_ids'?'限指定商品':'限指定服务项目')
  }
  return lines
}
// Construct an explicit display model. No raw payload, nonce, coupon code or internal error is bound to the view.
function project(v:unknown,store:string,filter:Filter):HistoryRow{
  if(!rec(v))return invalid()
  if(v.history_type==='order'){
    const o=v.order
    if(!only(v,['history_type','order'])||!rec(o)||!only(o,['order_id','store_id','order_type','customer_visible_status','payment_status','original_receivable_amount','final_receivable_amount','paid_amount','refund_amount','created_at'])
       ||!id(o.order_id)||o.store_id!==store||!named(orderLabels,o.order_type)||(filter&&filter!==o.order_type)
       ||!named(visible,o.customer_visible_status)||!named(payments,o.payment_status)||!ts(o.created_at)
       ||!(o.original_receivable_amount===null||money(o.original_receivable_amount))||!(o.final_receivable_amount===null||money(o.final_receivable_amount))
       ||!money(o.paid_amount)||!money(o.refund_amount)) return invalid()
    return {key:'order:'+o.order_id,title:orderLabels[o.order_type]+'订单 #'+o.order_id,
      when:'下单 '+local(o.created_at),lines:[visible[o.customer_visible_status]+' · '+payments[o.payment_status],
        '原应收 '+amount(o.original_receivable_amount)+'　最终应收 '+amount(o.final_receivable_amount),
        '实收 '+amount(o.paid_amount)+'　已退 '+amount(o.refund_amount)],orderId:o.order_id,linkLabel:'查看原订单'}
  }
  if(filter || v.history_type!=='invite_claim'||!only(v,['history_type','coupon_instance_id','coupon_name','coupon_status','terms','valid_from','valid_until','order_id','coupon_redeemed_at'])
     ||!id(v.coupon_instance_id)||typeof v.coupon_name!=='string'||!v.coupon_name.length||[...v.coupon_name].length>100
     ||!named(coupons,v.coupon_status)||!ts(v.valid_from)||!ts(v.valid_until))return invalid()
  let orderId:string|null=null
  const lines=[coupons[v.coupon_status],...termsLines(v.terms),'有效至 '+local(v.valid_until)]
  if(v.order_id!==null || v.coupon_redeemed_at!==null){
    if(!id(v.order_id)||!ts(v.coupon_redeemed_at)||v.coupon_status!=='used')return invalid()
    orderId=v.order_id;lines.push('核销 '+local(v.coupon_redeemed_at))
  }
  return {key:'invite_claim:'+v.coupon_instance_id,title:'邀请码领券：'+v.coupon_name,when:'领取 '+local(v.valid_from),lines,orderId,linkLabel:'查看核销原订单'}
}
function problem(e:unknown):string{
  const p=rec(e)?e:{}
  if(p.status===409 && p.code==='CUSTOMER_LINK_REQUIRED')return '请联系门店核对顾客资料后再查看。'
  switch(p.status){
    case 400:return '分页或筛选已失效，请重新读取首页。'
    case 401:return '登录已失效，请重新登录。'
    case 403:return '当前身份无权查看消费历史。'
    case 404:return '门店不可用或无法查看。'
    case 429:return '请求过于频繁，请稍后再试。'
    default:return '消费历史暂不可用，请稍后重试。'
  }
}

export function customerHistory(api:Api, store:()=>string, readOrder:LinkedRead, clearDetail:()=>void){
  const opened=ref(false),busy=ref(false),loaded=ref(false),filter=ref<Filter>(''),error=ref(''),rows=ref<HistoryRow[]>([])
  const cursor=ref<string|null>(null),detailError=ref('')
  let epoch=0,clicked=0
  const seen=new Set<string>()
  function invalidate(){
    epoch++;clicked++;busy.value=false;loaded.value=false;rows.value=[];cursor.value=null;seen.clear()
    error.value='';detailError.value='';clearDetail()
  }
  function close(){invalidate();opened.value=false;filter.value=''}
  // Synchronous invalidation also catches A -> B -> A and a refreshed session for the same user.
  watch([api.context,api.phase,store],close,{flush:'sync'});onBeforeUnmount(close)
  async function fetchPage(after:string|null){
    const g=epoch,s=store(),identity=api.context.value,f=filter.value
    const current=()=>epoch===g && api.phase.value==='ready' && identity===api.context.value && store()===s
    if(!current()||!identity||!id(s)||busy.value)return
    busy.value=true
    try{
      const path='/customer/stores/'+s+'/consumption-history?limit=20'+(f?'&order_type='+encodeURIComponent(f):'')+(after?'&cursor='+encodeURIComponent(after):'')
      const d=await api.call<S['CustomerConsumptionHistoryList']>(path)
      if(!current())return
      if(!rec(d)||!only(d,['items','next_cursor'])||!Array.isArray(d.items)||d.items.length>20||!cursorOK(d.next_cursor))invalid()
      const n=d.next_cursor
      if(n!==null && (n===after||seen.has(n)||d.items.length===0))invalid()
      const page=d.items.map(v=>project(v,s,f))
      const map=new Map(rows.value.map(r=>[r.key,r]));for(const r of page)map.set(r.key,r)
      if(after)seen.add(after)
      rows.value=Array.from(map.values());cursor.value=n;loaded.value=true
    }catch(e){
      if(!current())return
      invalidate();error.value=problem(e)
    }finally{if(current())busy.value=false}
  }
  function first(){invalidate();opened.value=true;return fetchPage(null)}
  function choose(next:Filter){if(next!==filter.value){filter.value=next;return first()}}
  function more(){if(!busy.value && !error.value && cursor.value)return fetchPage(cursor.value)}
  async function detail(key:string){
    const g=epoch,s=store(),action=++clicked, row=rows.value.find(x=>x.key===key)
    if(!row?.orderId||api.phase.value!=='ready'||!api.context.value||!id(s))return
    const current=()=>g===epoch && clicked===action && store()===s
    detailError.value=''
    if(!await readOrder(s,row.orderId,current) && current())detailError.value='无法读取这笔原订单，请刷新后重试。'
  }
  return {opened,busy,loaded,filter,error,rows,cursor,detailError,close,first,choose,more,detail}
}
export type CustomerHistory = ReturnType<typeof customerHistory>
