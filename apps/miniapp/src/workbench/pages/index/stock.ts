import {invalidIntakeQuantity,validIntakeQuantity} from './stock-form'
import {computed,ref,shallowRef,watch} from 'vue'
import {actionKey,ApiError,miniapp} from '../../../../../shared/k2'
import {blankLine,blankProduct,lineBody,productBody,productFormOf,localDraftNotice} from './stock-form'
import type {Category,Product,Intake,Line} from './stock-form'
import {integer} from '../../../../../shared/product-sales'
import type {components} from '../../api-types'
type Api=ReturnType<typeof miniapp>
type View='products'|'categories'|'intake'|'history'
type Page<T>={items:T[],next_cursor:string|null}
const cats='/staff/product-categories',goods='/staff/products',intakes='/staff/stock-intakes'
const activeKey=(scope:string)=>'newpet:stock:'+scope+':active'
const linesKey=(scope:string,id:string)=>'newpet:stock:'+scope+':lines:'+id
const validId=(v:unknown):v is string=>typeof v==='string' && /^[1-9]\d{0,19}$/.test(v)
const catEmpty=()=>({id:'',name:'',sort:'0'})
const expired=()=>new Error('门店或页面已切换。')

// The shipped page uses manual entry. Any alternate source must supply the actual
// frozen request before persistence, not rewrite the method after a key was saved.
export function stockWork(api:Api,newIntake:()=>components['schemas']['StockIntakeStart']=()=>({stock_intake_method:'manual'})){
  const view=ref<View>('products'),busy=ref(false),error=ref(''),note=ref('')
  const categories=ref<Category[]>([]),products=ref<Product[]>([]),choices=ref<Product[]>([])
  const query=ref(''),enabled=ref<'true'|'false'|''>('true'),byCategory=ref('')
  const categoryForm=ref(catEmpty()),productForm=ref(blankProduct()),editing=ref(false),editingCategory=ref(false)
  const history=ref<Intake[]>([]),detail=ref<Intake|null>(null),draft=ref<Intake|null>(null),lines=ref<Line[]>([])
  const activeId=ref(''),remembering=ref(false)
  const adjustment=ref<{row:Product,quantity:string,reason:string}|null>(null)
  const scope=()=>{const ctx=api.context.value, m=ctx?.staff_context
    return ctx?.platform_user_id && m?.store_id && m.staff_id ? [ctx.platform_user_id,m.store_id,m.staff_id].join(':') : ''}
  const visible=computed(()=>products.value.filter(p=>!byCategory.value || p.product_category_id===byCategory.value))
  const fallback=()=>categories.value.find(c=>c.product_category_is_fallback)?.product_category_id??''
  let quantityWarning:{draft:Intake,owner:string,identity:typeof api.context.value}|null=null
  watch(()=>lines.value.map(line=>String(line.qty)),()=>{
    const warning=quantityWarning
    if(warning&&draft.value===warning.draft&&view.value==='intake'&&scope()===warning.owner&&api.context.value===warning.identity&&
       error.value===invalidIntakeQuantity&&lines.value.every(line=>validIntakeQuantity(line.qty))){
      quantityWarning=null;error.value=''
    }
  },{flush:'sync'})
  let epoch=0
  function unbind(){quantityWarning=null;remembering.value=false;draft.value=null;lines.value=[];adjustment.value=null}
  function reset(){
    ++epoch;busy.value=false;error.value='';note.value='';view.value='products';products.value=[];categories.value=[];choices.value=[]
    query.value='';enabled.value='true';byCategory.value='';categoryForm.value=catEmpty();productForm.value=blankProduct()
    editing.value=false;editingCategory.value=false;history.value=[];detail.value=null;activeId.value='';unbind()
  }
  watch(scope,reset,{flush:'sync'})
  let hintUnavailable=false
  function reloadHint(){
    try{
      const v=scope()?uni.getStorageSync(activeKey(scope())):''
      if(v&&!validId(v))throw Error()
      activeId.value=v||'';hintUnavailable=false
    }catch{hintUnavailable=true;activeId.value='';error.value='无法读取原入库单，请先检查本机存储。'}
  }
  function go(v:View){++epoch;busy.value=false;error.value='';note.value='';view.value=v;editing.value=false;editingCategory.value=false;detail.value=null;unbind();reloadHint()}
  function stamp(){const owner=scope(),token=epoch
    return {owner,ok:()=>!!owner && scope()===owner && token===epoch}}
  type Stamp=ReturnType<typeof stamp>
  async function run(fn:(s:Stamp)=>Promise<void>){
    if(busy.value)return
    const s=stamp();if(!s.ok())return
    quantityWarning=null;busy.value=true;error.value='';note.value=''
    try{await fn(s)}catch(e){if(s.ok())error.value=(e as Error).message}
    finally{if(s.ok())busy.value=false}
  }
  async function read<T>(s:Stamp,path:string):Promise<T>{
    if(!s.ok())throw expired()
    const row=await api.call<T>(path);if(!s.ok())throw expired();return row
  }
  async function all<T>(s:Stamp,path:string){
    const result:T[]=[],seen=new Set<string>()
    let cursor:string|null=null
    do{
      const page:Page<T>=await read(s,path+(path.includes('?')?'&':'?')+'limit=50'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
      result.push(...page.items);cursor=page.next_cursor
      if(cursor && seen.has(cursor))throw new Error('列表读取异常，请刷新。')
      if(cursor)seen.add(cursor)
    }while(cursor)
    return result
  }
  // A lost receipt must not create another SKU/draft/movement. Persist one key per scope + action,
  // using an identical payload on retries (including after relaunch). No credentials are cached.
  async function write<T>(s:Stamp,path:string,method:'POST'|'PUT'|'DELETE',body?:object,version?:string,accept?:(row:T)=>void){
    if(!s.ok())throw expired()
    const slot='newpet:stock:'+s.owner+':command:'+method+':'+path, sig=JSON.stringify([body??null,version??null])
    const previous=uni.getStorageSync(slot),key=previous?.sig===sig && previous.key?previous.key:actionKey()(sig)
    uni.setStorageSync(slot,{sig,key})
    const row=await api.call<T>(path,method,body,key,undefined,undefined,version)
    // A reply to a page that has closed is still an unacknowledged command on this device.
    // Keep its original key so re-opening the form replays the server receipt instead of a second draft.
    if(!s.ok())throw expired()
    accept?.(row)
    if(uni.getStorageSync(slot)?.key===key)uni.removeStorageSync(slot)
    return row
  }
  async function loadProducts(s:Stamp){
    const args=[query.value.trim()?'q='+encodeURIComponent(query.value.trim()):'',enabled.value?'product_enabled='+enabled.value:''].filter(Boolean)
    const [c,p]=await Promise.all([all<Category>(s,cats),all<Product>(s,goods+(args.length?'?'+args.join('&'):''))])
    if(s.ok()){categories.value=c;products.value=p;if(byCategory.value && !c.some(x=>x.product_category_id===byCategory.value))byCategory.value=''}
  }
  async function showProducts(){go('products');await run(loadProducts)}
  async function showCategories(){go('categories');await run(async s=>{categories.value=await all(s,cats)})}
  function editCategory(c?:Category){
    if(c?.product_category_is_fallback){error.value='系统分类「其他」不能修改。';return}
    error.value='';note.value='';editingCategory.value=true
    categoryForm.value=c?{id:c.product_category_id,name:c.product_category_name,sort:String(c.product_category_sort_order)}:catEmpty()
  }
  async function saveCategory(){await run(async s=>{
    const f=categoryForm.value,n=Number(f.sort)
    if(!f.name.trim()||[...f.name].length>64||!/^[-+]?\d+$/.test(String(f.sort))||!Number.isSafeInteger(n))
      throw new Error('请填写分类名称（最多 64 字）和有效的排序整数。')
    await write<Category>(s,cats+(f.id?'/'+f.id:''),f.id?'PUT':'POST',{product_category_name:f.name,product_category_sort_order:n})
    editingCategory.value=false;categoryForm.value=catEmpty();categories.value=await all(s,cats);note.value='分类已保存'
  })}
  async function removeCategory(c:Category){await run(async s=>{
    if(c.product_category_is_fallback)throw new Error('系统分类「其他」不能删除。')
    if(!(await uni.showModal({title:'删除「'+c.product_category_name+'」？',content:'此分类中的所有商品（含已下架）将移入本店「其他」，库存不变。',confirmText:'删除分类'})).confirm)return
    await write(s,cats+'/'+c.product_category_id,'DELETE');editingCategory.value=false;categories.value=await all(s,cats);note.value='分类已删除'
  })}
  function editProduct(p?:Product){error.value='';note.value='';editing.value=true;productForm.value=p?productFormOf(p):blankProduct(fallback())}
  async function saveProduct(){await run(async s=>{
    const f=productForm.value,body=productBody(f)
    await write<Product>(s,goods+(f.id?'/'+f.id:''),f.id?'PUT':'POST',f.id?{...body,row_version:f.version}:body)
    editing.value=false;await loadProducts(s);note.value='商品已保存'
  })}
  function beginAdjust(row:Product){
    if(busy.value)return
    error.value='';note.value='';editing.value=false
    adjustment.value={row,quantity:String(row.on_hand_inventory_qty),reason:''}
  }
  async function adjustInventory(){await run(async s=>{
    const f=adjustment.value;if(!f)return
    const body:components['schemas']['InventoryAdjust']={row_version:f.row.row_version,
      on_hand_inventory_qty:integer(f.quantity,0),audit_reason:f.reason.trim()||null}
    const row=await write<Product>(s,goods+'/'+f.row.sku_id+'/inventory-adjustments','POST',body)
    adjustment.value=null
    products.value=products.value.map(p=>p.sku_id===row.sku_id?row:p)
    note.value='库存已核对，总库存 '+row.on_hand_inventory_qty+'、预占 '+row.reserved_inventory_qty+'、可用 '+row.available_inventory_qty+'。'
  })}
  async function removeProduct(p:Product){await run(async s=>{
    if(p.on_hand_inventory_qty||p.reserved_inventory_qty)throw new Error('有库存或预占的商品不能删除，可改为下架。')
    if(!(await uni.showModal({title:'删除「'+p.product_name+'」？',content:'仅无流水、无业务引用且库存为零的误建商品可删除，删除后不能恢复。',confirmText:'删除商品'})).confirm)return
    await write(s,goods+'/'+p.sku_id,'DELETE',undefined,p.row_version);editing.value=false;await loadProducts(s);note.value='商品已删除'
  })}
  async function loadChoices(s:Stamp){
    const [c,p]=await Promise.all([all<Category>(s,cats),all<Product>(s,goods)])
    if(s.ok()){categories.value=c;choices.value=p}
  }
  function forget(s:Stamp,id:string){
    uni.removeStorageSync(linesKey(s.owner,id))
    if(uni.getStorageSync(activeKey(s.owner))===id)uni.removeStorageSync(activeKey(s.owner))
    reloadHint()
  }
  function bind(s:Stamp,row:Intake){
    if(!s.ok())return
    unbind()
    if(row.stock_intake_status!=='editing'){
      forget(s,row.stock_intake_id);detail.value=row
      note.value=row.stock_intake_status==='posted'?'这张单已入库，请勿再次提交。':'这张单已结束，不能入库。';return
    }
    const id=row.stock_intake_id
    const cached=uni.getStorageSync(linesKey(s.owner,id))
    uni.setStorageSync(activeKey(s.owner),id)
    lines.value=Array.isArray(cached)?JSON.parse(JSON.stringify(cached)):[];draft.value=row
    activeId.value=id;remembering.value=true
  }
  watch(lines,()=>{
    if(!remembering.value || !scope() || !draft.value)return
    try{uni.setStorageSync(linesKey(scope(),draft.value.stock_intake_id),JSON.parse(JSON.stringify(lines.value)))}
    catch{error.value='本机草稿未能保存，请不要关闭，检查存储空间后重试。'}
  },{deep:true,flush:'sync'})
  async function start(){
    if(view.value==='intake' && busy.value)return
    go('intake')
    await run(async s=>{
      if(hintUnavailable)throw Error('无法读取原入库单，请先检查本机存储。')
      await loadChoices(s)
      const id=activeId.value
      if(id){
        const row=await read<Intake>(s,intakes+'/'+id)
        if(row?.stock_intake_id!==id)throw Error('请核实原入库单。')
        bind(s,row)
      }else{
        const input=newIntake()
        await write<Intake>(s,intakes,'POST',input,undefined,row=>{
          if(!validId(row?.stock_intake_id)||!validId(row.stock_intake_row_version)||
             row.stock_intake_method!==input.stock_intake_method||row.stock_intake_status!=='editing')
            throw Error('未收到有效入库单号，请核实原请求。')
          // Preserve the create key until the device has saved the active header.
          bind(s,row)
        })
      }
    })
  }
  async function resume(){await start()}
  function addExisting(p:Product){
    if(!draft.value||busy.value)return
    if(lines.value.length>=200){error.value='一张入库单最多 200 行。';return}
    const line=blankLine('existing');line.sku=p.sku_id;line.title=p.product_name+(p.sku_spec_values?' · '+p.sku_spec_values.label:'');lines.value.push(line)
  }
  function addNew(){
    if(!draft.value||busy.value)return
    if(lines.value.length>=200){error.value='一张入库单最多 200 行。';return}
    lines.value.push(blankLine('new',fallback()))
  }
  function dropLine(key:string){if(draft.value && !busy.value)lines.value=lines.value.filter(x=>x.key!==key)}
  // Reviewing actual delivery is not posting it: retain the exact draft, owner
  // and normalized line bodies in memory; never inflate inventory on navigation.
  const review=shallowRef<{draft:Intake,owner:string,identity:typeof api.context.value,signature:string,rows:{name:string,qty:number,cost?:string}[]}|null>(null)
  function cancelReview(){review.value=null}
  watch([draft,lines,view,api.context],cancelReview,{flush:'sync',deep:true})
  function prepareReview(){
    quantityWarning=null;error.value='';const d=draft.value
    if(!d||view.value!=='intake'||d.stock_intake_status!=='editing'||busy.value||!scope())return
    try{
      if(!lines.value.length)throw new Error('请先添加实际到货的商品。')
      const items=lines.value.map(lineBody)
      review.value={draft:d,owner:scope(),identity:api.context.value,signature:JSON.stringify([d.stock_intake_id,d.stock_intake_row_version,items]),
        rows:items.map((item,i)=>({name:lines.value[i].kind==='existing'?lines.value[i].title:lines.value[i].product.name,
          qty:item.stock_intake_quantity,...(item.purchase_unit_price!==undefined?{cost:item.purchase_unit_price}:{})}))}
    }catch(e){cancelReview();error.value=(e as Error).message;if(error.value===invalidIntakeQuantity)quantityWarning={draft:d,owner:scope(),identity:api.context.value}}
  }
  async function postReviewed(){
    const r=review.value,d=draft.value
    if(!r||!d||r.draft!==d||r.owner!==scope()||r.identity!==api.context.value||api.phase.value!=='ready'||busy.value||view.value!=='intake')return
    let sig=''
    try{sig=JSON.stringify([d.stock_intake_id,d.stock_intake_row_version,lines.value.map(lineBody)])}catch{}
    if(sig!==r.signature){cancelReview();error.value='到货内容已变化，请重新核对原入库单。';return}
    await post()
  }
  async function post(){await run(async s=>{
    const d=draft.value;if(!d || !lines.value.length)throw new Error('请至少添加一行商品。')
    const items=lines.value.map(lineBody),body={stock_intake_row_version:d.stock_intake_row_version,items}
    const id=d.stock_intake_id
    let result:Intake
    try{result=await write<Intake>(s,intakes+'/'+id+'/post','POST',body,undefined,row=>{
      if(row?.stock_intake_id!==id||row.stock_intake_status!=='posted'||!row.stock_intake_posted_at||
         !Array.isArray(row.items)||row.items.length!==items.length||!items.every((sent,i)=>{
           const received=row.items[i]
           return !!received&&("sku_id" in received)&&validId(received.sku_id)&&(!('sku_id' in sent)||received.sku_id===sent.sku_id)&&
             received.stock_intake_quantity===sent.stock_intake_quantity&&received.purchase_unit_price===sent.purchase_unit_price
         }))throw Error('请核实原入库单及其过账明细。')
    })}
    catch(e){
      if(!s.ok() || !(e instanceof ApiError) || e.status!==409)throw e
      const row=await read<Intake>(s,intakes+'/'+id)
      if(row.stock_intake_status==='editing')throw e
      bind(s,row);await loadProducts(s);return
    }
    unbind();forget(s,id);detail.value=result
    note.value='入库成功，已记录本次库存变动。'
    await loadProducts(s)
  })}
  async function showHistory(){go('history');await run(async s=>{history.value=await all(s,intakes)})}
  async function openHistory(id:string){go('history');await run(async s=>{detail.value=await read(s,intakes+'/'+id)})}
  return {view,busy,error,note,query,enabled,byCategory,visible,categories,products,choices,editing,editingCategory,productForm,categoryForm,
    draft,activeId,lines,history,detail,localDraftNotice,open:showProducts,showProducts,showCategories,editCategory,saveCategory,removeCategory,
    editProduct,saveProduct,removeProduct,adjustment,beginAdjust,adjustInventory,start,resume,post,review,prepareReview,cancelReview,postReviewed,addExisting,addNew,dropLine,showHistory,openHistory,reset}
}
export type StockWork=ReturnType<typeof stockWork>
