import {sameTemplateTerms} from './coupon-template-terms'
import {ref,shallowRef,unref,onBeforeUnmount} from 'vue'
import {isId,oneVersionAfter} from '../../../../../shared/product-sales'
import {actionKey,rejectedWrite} from '../../../../../shared/k2'
import type {miniapp} from '../../../../../shared/k2'
import type {components} from '../../../../../../contracts/generated/openapi'
export type S=components['schemas']
export type Api=ReturnType<typeof miniapp>
export const scopeNames={wash:'洗护',groom:'美容',other:'护理',boarding:'寄养',product:'商品'} as const
export const kindNames={full_reduction:'满减券',direct_discount:'金额券',percentage_discount:'折扣券'} as const
export const stateNames={available:'可使用',locked:'结算锁定中',used:'已使用',expired:'已过期',removed:'已删除'} as const
export function termsLabel(t:S['CouponTerms']|null){
  if(!t)return ''
  const min=t.minimum_spend&&Number(t.minimum_spend)>0?'满 ¥'+t.minimum_spend:'不限金额'
  const off=t.coupon_type==='percentage_discount'?(Math.round(Number(t.discount_rate)*10000)/1000)+' 折'+(t.max_discount_amount?'，最多省 ¥'+t.max_discount_amount:''):'减 ¥'+t.discount_amount
  return min+'，'+off+' · '+t.applicable_scope.business_types.map(k=>scopeNames[k]).join('、')
}
export function staffScope(api:Api,store:string,ownerOnly=false){
  const ctx=unref(api.context),s=ctx?.staff_context
  if(!ctx||!s||s.store_id!==store||!(s.role_key==='merchant_owner'||(!ownerOnly&&s.role_key==='store_staff')))return ''
  return [ctx.platform_user_id,store,s.staff_id,s.role_key].join(':')
}
export function useCouponPage<T>(api:Api,url:()=>string,current:()=>boolean){
  const rows=shallowRef<T[]>([]),next=ref<string|null>(null),loaded=ref(false),busy=ref(false),error=ref('')
  let seq=0
  async function load(more=false){
    if(!current()||(more&&(busy.value||!next.value)))return
    const id=++seq,path=url(),cursor=more?next.value:null
    const valid=()=>current()&&seq===id&&url()===path
    if(!more){rows.value=[];next.value=null;loaded.value=false}
    busy.value=true;error.value=''
    try{
      const p=await api.call<{items:T[],next_cursor:string|null}>(path+(path.includes('?')?'&':'?')+'limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
      if(valid()){rows.value=more?[...rows.value,...p.items]:p.items;next.value=p.next_cursor;loaded.value=true}
    }catch(e){if(valid())error.value=(e as Error).message}
    finally{if(valid())busy.value=false}
  }
  return {rows,next,loaded,busy,error,load}
}
export function checkLines(items:S['CouponGrantLine'][],required=false):S['CouponGrantLine'][]{
  if(!Array.isArray(items)||(required&&!items.length))throw Error('请先选择启用的券模板。')
  if(items.length>100||new Set(items.map(x=>x.coupon_template_id)).size!==items.length)
    throw Error('每种模板只能选一次，最多 100 种。')
  if(items.some(x=>!Number.isSafeInteger(x.coupon_grant_quantity)||x.coupon_grant_quantity<1))throw Error('每种券的张数须为正整数。')
  if(items.reduce((a,x)=>a+x.coupon_grant_quantity,0)>200)throw Error('单次最多可赠送 200 张券。')
  return items.map(x=>({coupon_template_id:x.coupon_template_id,coupon_grant_quantity:x.coupon_grant_quantity}))
}
// A lost receipt is not permission to issue another write. Keep the exact request in memory by
// actor/store/customer while the app is alive, including when switching away and back.
type Saved={path:string,method:'POST'|'PUT',body:object,key:string,description:string}
function confirmed(a:Saved,value:unknown){
  if(a.path.startsWith('/owner/coupon-templates')){
    const t=value as S['CouponTemplate'],b=a.body as S['CouponTemplateEdit']
    return isId(t?.coupon_template_id)&&isId(t.row_version)&&t.coupon_name===b.coupon_name&&
      t.coupon_enabled===(b.coupon_enabled??true)&&(t.coupon_note??null)===(b.coupon_note??null)&&sameTemplateTerms(b.terms,t.terms)&&
      (a.method==='POST'?t.row_version==='1':a.path==='/owner/coupon-templates/'+t.coupon_template_id&&
        (t.row_version===b.row_version||oneVersionAfter(b.row_version,t.row_version)))
  }
  const ids=(value as S['CouponMutation'])?.coupon_instance_ids
  if(!Array.isArray(ids)||!ids.length||!ids.every(isId)||new Set(ids).size!==ids.length)return false
  if(a.path.endsWith('/grants'))return ids.length===(a.body as S['CouponGrant']).items.reduce((n,g)=>n+g.coupon_grant_quantity,0)
  const removed=(a.body as S['CouponRemove']).coupon_instance_ids
  return a.path.endsWith('/removals')&&ids.length===removed.length&&removed.every(id=>ids.includes(id))
}
const unresolved=new Map<string,Saved>()
export function useCouponWrite(api:Api,scope:string,current:()=>boolean){
  const pending=shallowRef<Saved|null>(unresolved.get(scope)||null),busy=ref(false),error=ref(''),notice=ref('')
  const key=actionKey()
  async function send(onSuccess:()=>Promise<void>,fresh=false){
    const a=pending.value
    if(!current()||!a||busy.value)return
    busy.value=true;error.value='';notice.value=''
    let ok=false
    try{
      const result=await api.call(a.path,a.method,a.body,a.key)
      if(!confirmed(a,result))throw Error('未取得本次操作的完整回执。')
      ok=true
      if(unresolved.get(scope)?.key===a.key)unresolved.delete(scope)
      if(current()){pending.value=null;notice.value=a.description+'已确认。';await onSuccess()}
    }catch(e){
      const err=e as {status?:number,message:string,code?:string}
      const denied=!ok&&rejectedWrite(e,fresh)
      if(denied&&unresolved.get(scope)?.key===a.key)unresolved.delete(scope)
      if(current()){if(denied)pending.value=null;error.value=(denied||ok)?err.message:'提交结果尚未确认。请核实原操作，不要重新发起。'}
    }finally{if(current())busy.value=false}
  }
  async function start(path:string,method:Saved['method'],body:object,description:string,onSuccess:()=>Promise<void>){
    if(!current()||pending.value||busy.value)return
    const a={path,method,body:JSON.parse(JSON.stringify(body)),key:key(body,true),description}
    unresolved.set(scope,a);pending.value=a
    await send(onSuccess,true)
  }
  return {pending,busy,error,notice,start,retry:send}
}
export function useLifetime(current:()=>boolean){let live=true;onBeforeUnmount(()=>{live=false});return ()=>live&&current()}
