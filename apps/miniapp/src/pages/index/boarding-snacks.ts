import {checkCart,purchaseReceipt} from './customer-records'
import {computed,ref,watch} from 'vue'
import type {components} from '../../api-types'
import {actionKey,ApiError,rejectedWrite} from '../../../../shared/k2'
import {assertLive,checkCatalogue,integer,isId,listEvery} from '../../../../shared/product-sales'
import type {Miniapp} from '../../../../shared/product-sales'

type S=components['schemas']
type Product=S['ProductPublic']
type Stay=S['CustomerBoarding']
type Body=S['ProductRequestInput']
type Pending={scope:string,boarding:string,body:Body,key:string,expected?:S['ProductRequestLine'][],conflicted?:true}
type Mode=''|'direct'|'cart'
const eligible=(p:Product)=>p.boarding_feed_enabled===true && p.inventory_status==='available'
const terminal=new Set(['INVALID_REQUEST','VERSION_CONFLICT','STATE_CONFLICT','INVENTORY_UNAVAILABLE'])

export function boardingSnacks(api:Miniapp,currentStore:()=>string,currentStay:()=>Stay|null){
  const mode=ref<Mode>(''),products=ref<Product[]>([]),selected=ref<{sku_id:string,quantity:string}[]>([]),note=ref('')
  const cart=ref<S['Cart']|null>(null),pending=ref<Pending|null>(null),receipt=ref<S['CustomerOrder']|null>(null)
  const loading=ref(false),sending=ref(false),error=ref(''),message=ref(''),retryBlocked=ref(false),recoveryIds=ref<string[]>([])
  const busy=computed(()=>loading.value||sending.value)
  const account=()=>api.phase.value==='ready'?api.context.value?.platform_user_id||'':''
  const accountStore=()=>{const user=account(),store=currentStore();return user&&store?user+':'+store:''}
  const scope=()=>{const who=accountStore(),id=currentStay()?.boarding_id;return who&&id?who+':'+id:''}
  const mayStart=computed(()=>!!scope() && currentStay()?.boarding_status==='boarding')
  const index=(who:string)=>'newpet:boarding-snack:active:'+who
  const keyFor=(who:string)=>'newpet:boarding-snack:attempt:'+who
  const catalogue=computed(()=>products.value.filter(eligible))
  const bySku=(sku:string)=>products.value.find(p=>p.sku_id===sku)
  const cartReady=computed(()=>!!cart.value?.items.length && cart.value.items.every(l=>catalogue.value.some(p=>p.sku_id===l.sku_id)))
  let epoch=0
  function readIndex(who:string){
    const value=who?uni.getStorageSync(index(who)):null
    return Array.isArray(value)?[...new Set(value.filter(isId))]:[]
  }
  function loadPending(){
    const who=scope()
    // Keep an unresolved intent in memory through an unreadable or stale
    // storage read, but never carry it into another user's store or stay.
    if(pending.value?.scope!==who)pending.value=null
    if(!who)return
    const p=uni.getStorageSync(keyFor(who)) as Pending|undefined
    if((pending.value&&p?.key!==pending.value.key)||
       p && (p.scope!==who || p.boarding!==currentStay()?.boarding_id || typeof p.key!=='string' ||
             !/^k2-[a-z0-9-]+$/.test(p.key) || !p.body || typeof p.body!=='object'))
      throw new Error('待核实记录无法读取，请勿重复提交。')
    pending.value=p||null
    if(p?.conflicted){retryBlocked.value=true;error.value='原请求与已有记录冲突，不能用新键绕过；请联系门店核对。'}
  }
  function reset(){
    ++epoch;mode.value='';products.value=[];selected.value=[];note.value='';cart.value=null;receipt.value=null
    loading.value=false;sending.value=false;error.value='';message.value='';retryBlocked.value=false
    recoveryIds.value=[]
    try{loadPending();recoveryIds.value=readIndex(accountStore())}
    catch(e){error.value=(e as Error).message}
  }
  watch(scope,reset,{flush:'sync',immediate:true})
  watch(accountStore,who=>{try{recoveryIds.value=readIndex(who)}catch{recoveryIds.value=[]}},{flush:'sync'})
  function stamp(){
    const owner=scope(),who=accountStore(),store=currentStore(),id=currentStay()?.boarding_id,seq=epoch
    return {owner,who,store,id,ok:()=>!!owner && owner===scope() && seq===epoch}
  }
  type Scope=ReturnType<typeof stamp>
  const customerPath=(s:Scope)=>'/customer/stores/'+s.store
  function keep(s:Scope,p:Pending){
    const ids=[...new Set([...readIndex(s.who),p.boarding])]
    // Store exact payload and key before any network write; leave the hint until acknowledged.
    uni.setStorageSync(index(s.who),ids)
    uni.setStorageSync(keyFor(p.scope),p)
    recoveryIds.value=ids;pending.value=p
  }
  function forget(s:Scope,p:Pending){
    assertLive(s)
    if(uni.getStorageSync(keyFor(p.scope))?.key===p.key)uni.removeStorageSync(keyFor(p.scope))
    pending.value=null
    // A stale navigation hint has no authority and must not turn a confirmed receipt into a failure.
    try{const ids=readIndex(s.who).filter(id=>id!==p.boarding)
      if(ids.length)uni.setStorageSync(index(s.who),ids);else uni.removeStorageSync(index(s.who))
      recoveryIds.value=ids
    }catch{/* The pending receipt itself is already resolved. */}
  }
  async function readCart(s:Scope){
    const data=await api.call<S['Cart']>(customerPath(s)+'/cart');assertLive(s);checkCart(data);return data
  }
  async function start(which:'direct'|'cart'){
    if(!mayStart.value||busy.value||pending.value)return
    const s=stamp()
    mode.value=which;selected.value=[];note.value='';cart.value=null;products.value=[];receipt.value=null
    error.value='';message.value='';loading.value=true
    try{
      const [rows,basket]=await Promise.all([
        listEvery<Product>(api,s,'/stores/'+s.store+'/products',true),
        which==='cart'?readCart(s):null])
      if(s.ok()){checkCatalogue(rows);products.value=rows;cart.value=basket;note.value=basket?.cart_note||''}
    }catch(e){if(s.ok())error.value=(e as Error).message}
    finally{if(s.ok())loading.value=false}
  }
  function add(sku:string){
    if(busy.value||mode.value!=='direct'||selected.value.length>=100||
       selected.value.some(l=>l.sku_id===sku)||!catalogue.value.some(p=>p.sku_id===sku))return
    selected.value.push({sku_id:sku,quantity:'1'})
  }
  function drop(sku:string){if(!busy.value)selected.value=selected.value.filter(l=>l.sku_id!==sku)}
  async function verify(s:Scope,p:Pending,first:boolean){
    assertLive(s)
    const result=await api.call<S['CustomerOrder']>(customerPath(s)+'/boardings/'+s.id+'/product-requests','POST',p.body,p.key)
    assertLive(s)
    if(!purchaseReceipt(result,s.store,'items' in p.body?p.body.items:p.expected))
      throw new Error('未收到匹配的原单回执，请核实。')
    forget(s,p);receipt.value=result;cart.value=null;selected.value=[];note.value='';mode.value=''
    message.value=first?'已提交，待门店确认':'已核实原购买需求'
  }
  async function submit(retrying=false){
    if(busy.value || (retrying&&retryBlocked.value) || (!retrying&&!mayStart.value))return
    const s=stamp();if(!s.ok())return
    let p:Pending|null=null
    error.value='';message.value='';sending.value=true
    try{
      loadPending();p=pending.value
      if(retrying){if(!p)return}
      else {
        if(p)throw new Error('上一次提交结果未确认，请核实原请求。')
        const why=note.value.trim()
        if([...why].length>500)throw new Error('备注最多 500 字。')
        let body:Body
        if(mode.value==='cart'){
          const basket=cart.value
          if(!basket?.cart_id||!basket.row_version||!cartReady.value)throw new Error('购物车为空或有不合格商品；请到原购物车处理后刷新。')
          body={cart_id:basket.cart_id,row_version:basket.row_version,...(why?{cart_note:why}:{})}
        }else if(mode.value==='direct'){
          if(!selected.value.length||selected.value.some(l=>!catalogue.value.some(x=>x.sku_id===l.sku_id)))
            throw new Error('请选择本店可售的寄养加餐商品。')
          body={items:selected.value.map(l=>({sku_id:l.sku_id,requested_quantity:integer(l.quantity)})),...(why?{cart_note:why}:{})}
        }else return
        const expected=mode.value==='cart'?cart.value?.items.map(x=>({sku_id:x.sku_id,requested_quantity:x.cart_quantity})):undefined
        const intent:Pending={scope:s.owner,boarding:s.id!,body,key:actionKey()([s.owner,body]),expected}
        keep(s,intent);p=intent
      }
      await verify(s,p!,!retrying)
    }catch(e){
      if(!s.ok())return // includes login reset after 401; never discard the original attempt here
      if(p && rejectedWrite(e,!retrying) && terminal.has(e.code)){
        try{forget(s,p)}catch{error.value='无法清除已拒绝的记录，请先刷新核实。';return}
        if(e.code==='VERSION_CONFLICT'&&'cart_id' in p.body){
          cart.value=null
          try{cart.value=await readCart(s)}catch{/* refresh remains available */}
          if(s.ok())error.value='购物车已有变化，请刷新，重新核对全部商品后再提交。'
          return
        }
        if(e.code==='STATE_CONFLICT'){mode.value='';retryBlocked.value=true}
        error.value=e.message
      }else if(p && e instanceof ApiError && e.code==='IDEMPOTENCY_CONFLICT'){
        retryBlocked.value=true
        try{uni.setStorageSync(keyFor(p.scope),{...p,conflicted:true})}catch{/* retain original payload and key */}
        error.value='原请求与已有记录冲突，不能用新键绕过；请联系门店核对。'
      }else if(p && e instanceof ApiError && (e.status===403||e.status===404)){
        retryBlocked.value=true;error.value='当前不能核实这笔需求。请先重新打开本次寄养并核对账户。'
      }else error.value=p?'尚未确认，请用原请求核实，不要重新提交。':(e as Error).message
    }finally{if(s.ok())sending.value=false}
  }
  function leaveChoice(){if(busy.value||pending.value)return;mode.value='';selected.value=[];note.value='';cart.value=null;error.value=''}
  function changeQuantity(sku:string,step:-1|1){
    if(!mayStart.value||busy.value||pending.value||mode.value!=='direct'||!catalogue.value.some(p=>p.sku_id===sku))return
    const row=selected.value.find(x=>x.sku_id===sku);if(!row){if(step===1)add(sku);return}
    try{const next=integer(row.quantity,0)+step;if(next===0)drop(sku);else if(next>0&&next<=2147483647)row.quantity=String(next)}catch{/* leave invalid manual input for correction */}
  }
  return {leaveChoice,changeQuantity,mode,products,catalogue,selected,note,cart,cartReady,pending,receipt,busy,loading,error,message,retryBlocked,
    recoveryIds,mayStart,bySku,start,add,drop,submit,retry:()=>submit(true)}
}
export type BoardingSnacks=ReturnType<typeof boardingSnacks>
