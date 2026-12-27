import {computed,ref,watch} from 'vue'
import type {components} from '../../api-types'
import {actionKey,rejectedWrite,displayTime} from '../../../../../shared/k2'
import {assertLive,checkCatalogue,compareId,compareTimestamp,integer,isId,listEvery,matchingOrderLines,oneVersionAfter,staffScope} from '../../../../../shared/product-sales'
import type {Miniapp,Stamp} from '../../../../../shared/product-sales'
import {moneyValue} from './settlement'

type S=components['schemas']
type StaffOrder=S['StaffOrder']
type StaffOrderRead=S['StaffOrderRead']
type DisplayOrder=StaffOrder & Partial<Pick<StaffOrderRead,'business_scenario'>>
type Product=S['ProductStaff']
type Customer=S['StoreCustomer']
type View='queue'|'detail'|'counter'
type Group='pending'|'due'|'history'
type Edit={mode:'confirm'|'edit',staff:string,amount:string,reason:string,
  items:{id:string,name:string,requested:number,max:number,quantity:string}[]}
const base='/staff/product-orders'
const active=(row:StaffOrder)=>row.order.customer_visible_status
const matchesPhone=(raw:string,resolved:string|null)=>{
  const normalize=(v:string)=>v.trim().replace(/[\s()-]/g,'').replace(/^(?:\+?86)(?=1\d{10}$)/,'')
  return !!resolved && normalize(raw)===normalize(resolved)
}
// Classify only server projection values; don't infer from channel, items or boarding IDs.
export function productScenario(row:DisplayOrder){
  if(row.order.order_type!=='product')return ''
  if(row.business_scenario==='boarding_feed')return '寄养加餐'
  return row.business_scenario==='normal'?'普通商品':''
}
const byCreated=(a:StaffOrder,b:StaffOrder)=>compareTimestamp(a.order.created_at,b.order.created_at)||compareId(a.order.order_id,b.order.order_id)
const byDue=(a:StaffOrder,b:StaffOrder)=>{
  const x=a.order_hold_expires_at,y=b.order_hold_expires_at
  return (x&&y?compareTimestamp(x,y):Number(!x)-Number(!y)) || compareId(a.order.order_id,b.order.order_id)
}

// Only these local validation errors can disappear on a corrected field.
// Unknown network or money-write outcomes stay explicit until their own recovery.
type LocalIssue='attribution'|'resale'
class ProductFormError extends Error{constructor(readonly issue:LocalIssue,message:string){super(message)}}
type Change=S['AmountVersion']|S['ConfirmProductRequest']|S['ProductRequestEdit']
function matchesChange(source:StaffOrder,body:Change,result:StaffOrder){
  if(result.order.order_id!==source.order.order_id||result.customer_id!==source.customer_id||
    !source.items.length||result.items.length!==source.items.length)return false
  const lines=new Map(result.items.map(x=>[x.order_item_id,x]))
  const proposed='items' in body?new Map(body.items.map(x=>[x.order_item_id,x.confirmed_quantity])):null
  let unchanged=true
  for(const previous of source.items){
    const line=lines.get(previous.order_item_id)
    if(!line||line.sku_id!==previous.sku_id||line.requested_quantity!==previous.requested_quantity)return false
    if(!proposed)continue
    const requested=proposed.get(previous.order_item_id)
    if(requested===undefined||(line.confirmed_quantity??line.requested_quantity)!==requested)return false
    if(requested!==(previous.confirmed_quantity??previous.requested_quantity))unchanged=false
  }
  const confirm='order_performance_staff_id' in body
  if(confirm&&(result.order_performance_staff_id!==body.order_performance_staff_id||
    result.items.some(x=>x.confirmed_quantity===null)))return false
  const cancelled=!proposed||[...proposed.values()].every(x=>x===0)
  if(active(result)!==(cancelled?'cancelled':confirm?'pending_settlement':active(source)))return false
  if(!cancelled&&'final_receivable_amount' in body){
    if(result.order.final_receivable_amount!==body.final_receivable_amount)return false
    if(source.order.final_receivable_amount!==body.final_receivable_amount)unchanged=false
  }
  // An unchanged edit preserves its version (NOOP). Cancellation,
  // confirmation and edits with new amounts/quantities must advance it.
  return !cancelled&&!confirm&&unchanged
    ? result.order_amount_version===source.order_amount_version
    : oneVersionAfter(source.order_amount_version,result.order_amount_version)
}

export function staffProductOrders(api:Miniapp){
  const view=ref<View>('queue'),group=ref<Group>('pending'),rows=ref<StaffOrderRead[]>([])
  const loading=ref(false),saving=ref(false),error=ref(''),notice=ref(''),loaded=ref(false)
  const phone=ref(''),customers=ref<Customer[]>([]),selectedCustomer=ref<Customer|null>(null),searched=ref(false)
  const orderNumber=ref(''),productName=ref(''),order=ref<DisplayOrder|null>(null)
  const edit=ref<Edit|null>(null),attribution=ref<{id:string,label:string}[]>([])
  const cancelReason=ref(''),cancelling=ref(false)
  const lineAvailability=ref<Record<string,number>>({}),productChoices=ref<Product[]>([])
  const counterLines=ref<{id:string,name:string,quantity:string}[]>([]),counterAmount=ref('')
  const returnForm=ref<{id:string,label:string,returned:string,resale:string,day:string,time:string,now:string}|null>(null)
  const localIssue=ref<LocalIssue|null>(null)
  function dismiss(issue:LocalIssue){if(localIssue.value===issue){localIssue.value=null;error.value=''}}
  watch(()=>edit.value?.staff,staff=>{if(!edit.value||attribution.value.some(a=>a.id===staff))dismiss('attribution')},{flush:'sync'})
  watch(()=>[returnForm.value?.returned,returnForm.value?.resale],()=>{const f=returnForm.value
    if(!f){dismiss('resale');return}
    try{if(integer(f.resale,0)<=integer(f.returned))dismiss('resale')}catch{/* invalid input still needs to be fixed */}
  },{flush:'sync'})
  const returnReceipt=ref<S['ProductReturnResult']|null>(null)
  type CounterIntent={kind:'counter',owner:string,key:string,body:S['QuickProductOrder']}
  type ReturnIntent={kind:'return',owner:string,key:string,id:string,sku?:string,body:S['ProductReturnInput']}
  type Intent=CounterIntent|ReturnIntent
  const pendingCounter=ref<CounterIntent|null>(null),pendingReturn=ref<ReturnIntent|null>(null)
  const busy=computed(()=>loading.value||saving.value)
  const groups=computed(()=>{
    const id=orderNumber.value.trim(),name=productName.value.trim().toLowerCase()
    const filtered=rows.value.filter(row=>(!id||row.order.order_id.includes(id))
      && (!name||row.items.some(item=>item.item_name.toLowerCase().includes(name))))
    return {pending:filtered.filter(x=>active(x)==='pending').sort(byCreated),
      due:filtered.filter(x=>active(x)==='pending_settlement').sort(byDue),
      history:filtered.filter(x=>!['pending','pending_settlement'].includes(active(x))).sort((a,b)=>byCreated(b,a))}
  })
  let epoch=0
  const confirmKey=actionKey(),editKey=actionKey(),cancelKey=actionKey()
  const identity=()=>staffScope(api)
  const storage=(owner:string,kind:Intent['kind'])=>'newpet:staff-product:'+owner+':'+kind
  function reloadPending(){
    const owner=identity()
    if(pendingCounter.value?.owner!==owner)pendingCounter.value=null
    if(pendingReturn.value?.owner!==owner)pendingReturn.value=null
    if(!owner)return
    try{
      const read=(kind:Intent['kind'])=>{
        const x=uni.getStorageSync(storage(owner,kind)) as Intent|null
        if(!x)return null
        if(x.kind!==kind||x.owner!==owner||typeof x.key!=='string'||!/^k2-[a-z0-9-]+$/.test(x.key)||
           !x.body||typeof x.body!=='object'||(x.kind==='return'&&!isId(x.id)))throw Error()
        return x
      }
      const a=read('counter'),b=read('return')
      if((pendingCounter.value&&a?.key!==pendingCounter.value.key)||(pendingReturn.value&&b?.key!==pendingReturn.value.key))
        throw Error()
      pendingCounter.value=a?.kind==='counter'?a:null
      pendingReturn.value=b?.kind==='return'?b:null
    }catch{throw Error('原柜台单或退货记录无法读取，请先恢复存储并核实。')}
  }
  function keep(intent:Intent){
    uni.setStorageSync(storage(intent.owner,intent.kind),intent)
    if(intent.kind==='counter')pendingCounter.value=intent
    else pendingReturn.value=intent
  }
  function forget(intent:Intent){
    const key=storage(intent.owner,intent.kind)
    try{if(uni.getStorageSync(key)?.key===intent.key)uni.removeStorageSync(key)}catch{/* Keep original replay marker on storage failure. */}
    if(intent.kind==='counter'&&pendingCounter.value?.key===intent.key)pendingCounter.value=null
    if(intent.kind==='return'&&pendingReturn.value?.key===intent.key)pendingReturn.value=null
  }
  function clearDetail(){order.value=null;edit.value=null;attribution.value=[];cancelling.value=false;cancelReason.value='';returnForm.value=null;returnReceipt.value=null}
  function go(next:View){++epoch;view.value=next;loading.value=false;saving.value=false;error.value='';notice.value='';clearDetail()}
  function reset(){
    go('queue');group.value='pending';rows.value=[];loaded.value=false;phone.value='';customers.value=[];searched.value=false
    selectedCustomer.value=null;lineAvailability.value={};orderNumber.value='';productName.value='';productChoices.value=[];counterLines.value=[];counterAmount.value=''
    try{reloadPending()}catch(e){error.value=(e as Error).message}
  }
  watch(identity,reset,{flush:'sync',immediate:true})
  function stamp(){
    const owner=identity(),n=epoch
    return {owner,ok:()=>!!owner&&owner===identity()&&n===epoch}
  }
  type OrderScope=ReturnType<typeof stamp>
  async function run(mode:'read'|'write',work:(s:OrderScope)=>Promise<void>){
    if(busy.value)return
    const s=stamp();if(!s.ok())return
    const flag=mode==='read'?loading:saving
    flag.value=true;localIssue.value=null;error.value='';notice.value=''
    try{await work(s)}catch(e){if(s.ok()){localIssue.value=e instanceof ProductFormError?e.issue:null;error.value=(e as Error).message}}
    finally{if(s.ok())flag.value=false}
  }
  async function read<T>(s:Stamp,path:string){assertLive(s);const row=await api.call<T>(path);assertLive(s);return row}
  function validOrder(row:StaffOrder){
    const store=api.context.value?.staff_context?.store_id
    return isId(store)&&row?.order?.store_id===store&&row.order.order_type==='product'&&
      isId(row.order.order_id)&&isId(row.order_amount_version)&&(row.customer_id===null||isId(row.customer_id))&&
      Array.isArray(row.items)&&row.items.every(x=>isId(x?.order_item_id)&&isId(x.sku_id)&&
        typeof x.item_name==='string'&&Number.isInteger(x.requested_quantity)&&x.requested_quantity>0&&
        (x.confirmed_quantity===null||Number.isInteger(x.confirmed_quantity)&&x.confirmed_quantity>=0&&x.confirmed_quantity<=x.requested_quantity))&&
      new Set(row.items.map(x=>x.order_item_id)).size===row.items.length&&
      Array.isArray(row.settlements)&&row.settlements.every(x=>x?.order_id===row.order.order_id)
  }
  async function write(s:OrderScope,key:ReturnType<typeof actionKey>,path:string,method:'POST'|'PATCH',body:Change,source:StaffOrder){
    assertLive(s)
    const sig=[s.owner,path,body]
    const row=await api.call<StaffOrder>(path,method,body,key(sig))
    assertLive(s)
    if(!validOrder(row)||!matchesChange(source,body,row))
      throw Error('商品单回执与原请求不一致，请保持原内容重试并核实原单。')
    key(sig,true)
    return row
  }
  async function send<T>(s:OrderScope,intent:Intent,path:string,fresh=false){
    assertLive(s)
    if(s.owner!==intent.owner)throw new Error('当前账号不能恢复该提交。')
    try{
      const row=await api.call<T>(path,'POST',intent.body,intent.key)
      assertLive(s)
      if(intent.kind==='counter'){
        const r=row as StaffOrder
        if(!isId(r?.order?.order_id) || !isId(r.order_amount_version) || r.order.order_type!=='product' ||
           r.order.store_id!==api.context.value?.staff_context?.store_id || r.customer_id!==intent.body.customer_id ||
           r.order.final_receivable_amount!==intent.body.final_receivable_amount ||
           !matchingOrderLines(r.items,intent.body.items))
          throw Error('柜台回执不一致，请先核实原请求。')
      }else{
        const r=row as S['ProductReturnResult']
        if(!isId(r?.product_return_id) || !isId(r.row_version) || !isId(r.sku_id) ||
           r.order_id!==intent.id || intent.sku && r.sku_id!==intent.sku ||
           r.returned_qty!==intent.body.returned_qty || r.resale_qty!==intent.body.resale_qty)
          throw Error('退货回执不一致，请先核实原请求。')
      }
      forget(intent);return row
    }catch(e){
      if(s.ok()&&rejectedWrite(e,fresh))forget(intent)
      throw e
    }
  }
  async function fillQueue(s:Stamp){
    const id=selectedCustomer.value?.customer_id
    const queue=await listEvery<StaffOrderRead>(api,s,'/staff/orders?order_type=product'+(id?'&customer_id='+encodeURIComponent(id):''))
    assertLive(s)
    if(!queue.every(row=>validOrder(row)&&(!id||row.customer_id===id))||
      new Set(queue.map(row=>row.order.order_id)).size!==queue.length)
      throw Error('商品单列表与当前门店或顾客不一致，请刷新。')
    rows.value=queue;loaded.value=true
  }
  async function load(){
    if(saving.value)return
    go('queue');rows.value=[];loaded.value=false
    await run('read',fillQueue)
  }
  async function searchCustomers(input=phone.value){
    if(busy.value)return
    phone.value=input;customers.value=[];searched.value=false
    await run('read',async s=>{
      const query=input.trim()
      if(!/^\+?[\d\s()-]+$/.test(query)||query.replace(/\D/g,'').length<5)
        throw new Error('请输入完整手机号，不支持微信号搜索。')
      const digits=query.replace(/[\s()-]/g,'').replace(/^(?:\+?86)(?=1\d{10}$)/,'')
      const found=await listEvery<Customer>(api,s,'/staff/customers?query='+encodeURIComponent(digits))
      if(phone.value!==input)return
      customers.value=found.filter(row=>matchesPhone(query,row.customer_contact_mobile))
      searched.value=true
    })
  }
  async function selectCustomer(customer:Customer){
    const chosen=customers.value.find(x=>x.customer_id===customer.customer_id)
    if(busy.value||!chosen||!matchesPhone(phone.value,chosen.customer_contact_mobile))return
    selectedCustomer.value=chosen;customers.value=[];searched.value=false
    if(view.value==='queue')await load()
  }
  async function clearCustomer(){
    if(busy.value)return
    selectedCustomer.value=null;phone.value='';customers.value=[];searched.value=false
    if(view.value==='queue')await load()
  }
  function syncOrder(row:StaffOrder){
    if(!validOrder(row))return
    if(order.value?.order.order_id===row.order.order_id)order.value=row
    if('business_scenario' in row && rows.value.some(x=>x.order.order_id===row.order.order_id))
      rows.value=rows.value.map(x=>x.order.order_id===row.order.order_id?row as StaffOrderRead:x)
  }
  async function getOrder(s:Stamp,id:string){
    const row=await read<StaffOrderRead>(s,'/staff/orders/'+id)
    const previous=order.value
    if(!validOrder(row)||row.order.order_id!==id||previous&&
      (row.customer_id!==previous.customer_id||compareId(row.order_amount_version,previous.order_amount_version)<0))
      throw new Error('商品原单与当前门店、单号或金额版本不一致。')
    order.value=row;syncOrder(row)
  }
  async function openOrder(id:string){
    if(saving.value||!isId(id))return
    go('detail')
    await run('read',s=>getOrder(s,id))
  }
  function fillEdit(mode:Edit['mode']){
    const source=order.value
    if(!source||!['pending','pending_settlement'].includes(active(source)))return
    edit.value={mode,staff:'',amount:mode==='confirm'?(source.order.final_receivable_amount??''):'',reason:'',
      items:source.items.map(row=>({id:row.order_item_id,name:row.item_name,requested:row.requested_quantity,
        max:row.confirmed_quantity??row.requested_quantity,quantity:String(row.confirmed_quantity??row.requested_quantity)}))}
    return source
  }
  async function beginConfirm(){
    if(busy.value||!order.value||active(order.value)!=='pending')return
    const source=fillEdit('confirm');if(!source)return
    const originalItems=source.items,originalId=source.order.order_id;lineAvailability.value={}
    await run('read',async s=>{
      const member=api.context.value?.staff_context
      if(!member)return
      const self={id:member.staff_id,label:(member.staff_display_name||'当前员工')+'（本人）'}
      attribution.value=[self]
      if(member.role_key==='merchant_owner'){
        const directory=await listEvery<S['StaffDirectoryEntry']>(api,s,'/owner/staff')
        attribution.value=[self,...directory.filter(r=>r.staff_status==='active'&&r.staff_id!==self.id)
          .map(r=>({id:r.staff_id,label:r.staff_display_name}))]
      }
      const draft=edit.value,names=[...new Set(originalItems.map(i=>i.item_name))].slice(0,12)
      // Names only narrow a bounded catalogue page. Match the verified SKU of the
      // original order; a rename, long order or unavailable read stays unknown.
      const active=()=>s.ok()&&edit.value===draft&&order.value?.order.order_id===originalId
      async function details(){
        while(names.length&&active()){
          const n=names.shift();if(!n)return
          try{
            const page=await api.call<S['ProductStaffList']>('/staff/products?q='+encodeURIComponent(n)+'&limit=50')
            if(!active())return
            checkCatalogue(page.items)
            const values={...lineAvailability.value}
            for(const line of originalItems){const match=page.items.find(i=>i.sku_id===line.sku_id)
              if(match?.product_enabled && [match.on_hand_inventory_qty,match.reserved_inventory_qty,match.available_inventory_qty].every(n=>Number.isSafeInteger(n)&&n>=0)
                 && match.on_hand_inventory_qty-match.reserved_inventory_qty===match.available_inventory_qty)values[line.order_item_id]=match.available_inventory_qty}
            lineAvailability.value=values
          }catch{/* Never substitute zero inventory for an unknown read. */}
        }
      }
      await Promise.all([details(),details()])
    })
  }
  function beginEdit(){
    if(busy.value)return
    fillEdit('edit')
  }
  function abandonEdit(){if(!busy.value){edit.value=null;attribution.value=[]}}
  async function success(s:Stamp,row:StaffOrder,message:string){
    assertLive(s)
    // The mutation confirms its own result, but cannot supply the read-only scenario.
    view.value='detail';order.value=row;edit.value=null;attribution.value=[];cancelling.value=false
    notice.value=message
    try{await getOrder(s,row.order.order_id)}
    catch{if(s.ok())error.value='操作已确认，当前原单读取失败，请重新打开原单。'}
  }
  async function commitEdit(mode:Edit['mode']){
    await run('write',async s=>{
      const row=order.value,f=edit.value
      if(!row||!f||mode!==f.mode)return
      const items=f.items.map(x=>{
        const quantity=integer(x.quantity,0)
        if(quantity>x.max)throw new Error('「'+x.name+'」一次只能保留或减量，不能超过当前 '+x.max+'。')
        return {order_item_id:x.id,confirmed_quantity:quantity}
      })
      if(!items.length)throw new Error('原商品明细为空，请刷新原单。')
      const canSetAmount=mode==='confirm'||active(row)==='pending_settlement'
      const amount=canSetAmount?moneyValue(f.amount):null
      if(canSetAmount&&(mode==='confirm'||f.amount.trim())&&!amount)throw new Error('请填写有效的最终应收（元）。')
      const rest={order_amount_version:row.order_amount_version,items,audit_reason:f.reason.trim()||null}
      const path=base+'/'+row.order.order_id
      if(mode==='confirm'){
        if(!items.some(x=>x.confirmed_quantity>0))throw new Error('确认至少需保留一项商品；整单不要，请取消原单。')
        if(!attribution.value.some(x=>x.id===f.staff))throw new ProductFormError('attribution','请明确选择一位本店有效归属员工。')
        const body:S['ConfirmProductRequest']={...rest,order_performance_staff_id:f.staff,final_receivable_amount:amount!}
        const result=await write(s,confirmKey,path+'/confirm','POST',body,row)
        await success(s,result,'已确认并预占商品。未登记收款，尚未出库。')
      }else{
        const body:S['ProductRequestEdit']={...rest,...(amount?{final_receivable_amount:amount}:{})}
        const result=await write(s,editKey,path+'/items','PATCH',body,row)
        await success(s,result,result.order.customer_visible_status==='cancelled'?'全部数量归零，原单已取消。':
          result.order.customer_visible_status==='pending'?'原需求已更新，尚未确认或预占。':'原单已更新，保留截止不延长。')
      }
    })
  }
  const confirm=()=>commitEdit('confirm')
  const saveEdit=()=>commitEdit('edit')
  async function cancelOrder(){
    await run('write',async s=>{
      const row=order.value;if(!row||!['pending','pending_settlement'].includes(active(row)))return
      const body:S['AmountVersion']={order_amount_version:row.order_amount_version,audit_reason:cancelReason.value.trim()||null}
      const result=await write(s,cancelKey,base+'/'+row.order.order_id+'/cancel','POST',body,row)
      await success(s,result,'原单已取消，未成交预占已释放。')
    })
  }

  async function showCounter(){
    if(saving.value)return
    go('counter');phone.value='';customers.value=[];searched.value=false;selectedCustomer.value=null
    counterLines.value=[];counterAmount.value='';productChoices.value=[]
    await run('read',async s=>{
      const choices=await listEvery<Product>(api,s,'/staff/products?product_enabled=true')
      assertLive(s);checkCatalogue(choices);productChoices.value=choices
    })
  }
  function addCounterSku(id:string){
    if(busy.value||counterLines.value.length>=100||counterLines.value.some(x=>x.id===id))return
    const sku=productChoices.value.find(x=>x.sku_id===id)
    if(sku)counterLines.value.push({id,name:sku.product_name+(sku.sku_spec_values?' · '+sku.sku_spec_values.label:''),quantity:'1'})
  }
  function dropCounterSku(id:string){if(!busy.value)counterLines.value=counterLines.value.filter(x=>x.id!==id)}
  async function createCounter(){
    await run('write',async s=>{
      reloadPending()
      if(pendingCounter.value)throw new Error('上一次柜台开单结果未确认，请先核实原请求。')
      if(!counterLines.value.length)throw new Error('请先选柜台商品。')
      const amount=moneyValue(counterAmount.value)
      if(!amount)throw new Error('请核对并填入本单最终应收（元）。')
      const body:S['QuickProductOrder']={customer_id:selectedCustomer.value?.customer_id??null,
        items:counterLines.value.map(x=>({sku_id:x.id,requested_quantity:integer(x.quantity)})),final_receivable_amount:amount}
      const intent:CounterIntent={kind:'counter',owner:s.owner,key:actionKey()(body),body}
      keep(intent)
      const result=await send<StaffOrder>(s,intent,base,true)
      await success(s,result,'柜台原单已建立并预占。请回原单登记实际收款或明确免单。')
    })
  }
  async function retryCounter(){
    await run('write',async s=>{
      reloadPending();const saved=pendingCounter.value;if(!saved)return
      const result=await send<StaffOrder>(s,saved,base)
      await success(s,result,'已核实原柜台单，请核对最新状态。')
    })
  }
  function beginReturn(id:string){
    if(busy.value||order.value?.order.customer_visible_status!=='completed')return
    const line=order.value.items.find(x=>x.order_item_id===id&&x.sku_id&&x.confirmed_quantity)
    if(!line)return
    const now=new Date(Math.floor(Date.now()/1000)*1000).toISOString(),local=displayTime(now)
    returnReceipt.value=null
    returnForm.value={id,label:line.item_name,returned:'',resale:'',day:local.slice(0,10),time:local.slice(11),now}
  }
  async function saveReturn(){
    await run('write',async s=>{
      reloadPending()
      if(pendingReturn.value)throw new Error('上一次退货结果未确认，请先核实原请求。')
      const source=order.value,f=returnForm.value
      if(!source||!f||source.order.customer_visible_status!=='completed')return
      const returned=integer(f.returned),resale=integer(f.resale,0)
      if(resale>returned)throw new ProductFormError('resale','可再售数量不能超过本次实际退回数量。')
      if(!/^\d{4}-\d\d-\d\d$/.test(f.day)||!/^\d\d:\d\d$/.test(f.time))throw new Error('请核对真实接收时间。')
      const time=displayTime(f.now)===f.day+' '+f.time?f.now:f.day+'T'+f.time+':00+08:00'
      const body:S['ProductReturnInput']={order_amount_version:source.order_amount_version,order_item_id:f.id,
        returned_qty:returned,resale_qty:resale,received_at:time}
      const sku=source.items.find(line=>line.order_item_id===f.id)?.sku_id
      if(!isId(sku))throw Error('请重新打开原单核对商品。')
      const intent:ReturnIntent={kind:'return',owner:s.owner,id:source.order.order_id,sku,key:actionKey()(body),body}
      keep(intent)
      const result=await send<S['ProductReturnResult']>(s,intent,base+'/'+intent.id+'/returns',true)
      returnReceipt.value=result;returnForm.value=null;notice.value='已登记实际退货。只恢复可再售库存，没有登记退款。'
    })
  }
  async function retryReturn(){
    await run('write',async s=>{
      reloadPending();const saved=pendingReturn.value;if(!saved)return
      const result=await send<S['ProductReturnResult']>(s,saved,base+'/'+saved.id+'/returns')
      if(order.value?.order.order_id===saved.id){returnReceipt.value=result;returnForm.value=null}
      notice.value='已核实原退货单 '+result.product_return_id+'；没有重复入库或登记退款。'
    })
  }
  return {view,group,rows,groups,loading,saving,busy,error,notice,loaded,phone,customers,selectedCustomer,searched,
    orderNumber,productName,order,edit,lineAvailability,attribution,cancelling,cancelReason,productChoices,counterLines,counterAmount,returnForm,returnReceipt,pendingCounter,pendingReturn,
    reset,load,searchCustomers,selectCustomer,clearCustomer,openOrder,syncOrder,beginConfirm,beginEdit,abandonEdit,confirm,saveEdit,cancelOrder,
    showCounter,addCounterSku,dropCounterSku,createCounter,retryCounter,beginReturn,saveReturn,retryReturn}
}
export type StaffProductOrders=ReturnType<typeof staffProductOrders>
