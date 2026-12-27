import {checkCart,purchaseReceipt,readableOrder,readableOrderRow} from './customer-records'
import {computed,ref,watch,onScopeDispose,getCurrentScope} from 'vue'
import type {components} from '../../api-types'
import {actionKey,ApiError,rejectedWrite} from '../../../../shared/k2'
import {assertLive,checkCatalogue,integer,isId,listEvery,oneVersionAfter} from '../../../../shared/product-sales'
import type {Miniapp,Stamp} from '../../../../shared/product-sales'

type S=components['schemas']
type Product=S['ProductPublic']
type View='catalog'|'product'|'cart'|'orders'|'order'
type DraftLine={sku_id:string,quantity:string}

export function customerProducts(api:Miniapp,currentStore:()=>string){
  const publicNavigation=ref(0),requestedProduct=ref('')
  const view=ref<View>('catalog'),loading=ref(false),saving=ref(false),error=ref(''),notice=ref('')
  const catalog=ref<Product[]>([]),product=ref<Product|null>(null),lookup=ref<Record<string,Product>>({})
  const query=ref(''),category=ref(''),categoryTitle=ref(''),recommended=ref(false),loaded=ref(false)
  // Optional, short-lived signed media. Never replace an absent or rejected asset with a
  // design specimen; only accept refs already returned on this store's public product.
  const mediaURLs=ref<Record<string,string>>({});let mediaRender=0
  if(getCurrentScope())onScopeDispose(()=>{mediaRender++;mediaURLs.value={}})
  function dropMedia(id:string,url:unknown){if(typeof url==='string'&&mediaURLs.value[id]===url){const copy={...mediaURLs.value};delete copy[id];mediaURLs.value=copy}}
  watch([catalog,product,view,()=>api.phase.value,()=>api.context.value?.platform_user_id,currentStore],async()=>{
    const revision=++mediaRender,user=api.context.value?.platform_user_id,shop=currentStore()
    mediaURLs.value={};if(!shop||!user||api.phase.value!=='ready')return
    const candidates=view.value==='product'&&product.value?[product.value]:view.value==='catalog'?catalog.value.slice(0,12):[]
    const valid=()=>revision===mediaRender&&api.phase.value==='ready'&&api.context.value?.platform_user_id===user&&shop===currentStore()
    for(const item of candidates){
      const ref=item.product_image_refs?.[0];if(!ref||!isId(ref)||!valid())continue
      try{const m=await api.call<S['MediaDownload']>('/media/'+ref+'/download')
        if(valid()&&typeof m?.download_url==='string'&&/^https:\/\/[^\s@]+$/i.test(m.download_url)&&Date.parse(m.expires_at)>Date.now())mediaURLs.value={...mediaURLs.value,[item.product_id]:m.download_url}
      }catch{/* Authorized file may be unavailable or expired. Product facts remain intact. */}
    }
  },{flush:'sync'})
  const cart=ref<S['Cart']|null>(null),lines=ref<DraftLine[]>([]),cartNote=ref('')
  const quantity=ref('1'),directNote=ref('')
  const orders=ref<S['OrderListRow'][]>([]),order=ref<S['CustomerOrder']|null>(null)
  const user=()=>api.phase.value==='ready'?api.context.value?.platform_user_id||'':''
  const signedIn=computed(()=>!!user())
  const busy=computed(()=>loading.value||saving.value)
  const bySku=(sku:string)=>lookup.value[sku]
  const cartSize=computed(()=>cart.value?.items.length||0)
  let epoch=0
  const cartKey=actionKey(),submissionKey=actionKey()
  type Pending={owner:string,body:S['ProductRequestInput'],key:string,expected?:S['ProductRequestLine'][]}
  type PendingAdd={owner:string,body:S['CartInput'],key:string,cartId?:string|null}
  const pending=ref<Pending|null>(null),pendingAdd=ref<PendingAdd|null>(null)
  const owner=()=>user()&&currentStore()?user()+':'+currentStore():''
  const storeKey=(who:string,kind:'submit'|'add')=>'newpet:product:'+who+':'+kind
  function loadPending(){
    const who=owner()
    if(pending.value?.owner!==who)pending.value=null
    if(pendingAdd.value?.owner!==who)pendingAdd.value=null
    if(!who)return
    try{
      const a=uni.getStorageSync(storeKey(who,'submit')), b=uni.getStorageSync(storeKey(who,'add'))
      const usable=(x:unknown):x is {owner:string,body:object,key:string}=>!!x && typeof x==='object'
        && 'owner' in x && x.owner===who && 'body' in x && !!x.body && typeof x.body==='object'
        && 'key' in x && typeof x.key==='string' && /^k2-[a-z0-9-]+$/.test(x.key)
      if((a&&!usable(a))||(b&&!usable(b))||
         (pending.value&&a?.key!==pending.value.key)||(pendingAdd.value&&b?.key!==pendingAdd.value.key))
        throw Error()
      pending.value=a||null;pendingAdd.value=b||null
    }catch{throw Error('无法确认之前的商品请求，请恢复本机存储后再核实。')}
  }
  function forgetPending(intent:Pending|PendingAdd,kind:'submit'|'add'){
    const key=storeKey(intent.owner,kind)
    try{if(uni.getStorageSync(key)?.key===intent.key)uni.removeStorageSync(key)}catch{/* Safe retry uses the same key if the receipt marker could not be removed. */}
    if(kind==='submit'&&pending.value?.key===intent.key)pending.value=null
    if(kind==='add'&&pendingAdd.value?.key===intent.key)pendingAdd.value=null
  }
  function confirmCart(row:S['Cart'],body:S['CartInput'],id?:string|null){
    checkCart(row)
    if(!isId(row.cart_id) || id && row.cart_id!==id ||
       body.row_version && row.row_version!==body.row_version && !oneVersionAfter(body.row_version,row.row_version) ||
       row.cart_note!==(body.cart_note??null) || row.items.length!==body.items.length ||
       !body.items.every(x=>row.items.some(y=>x.sku_id===y.sku_id && x.cart_quantity===y.cart_quantity)))
      throw Error('购物车回执不完整，请先核对原请求。')
  }
  function contextReset(){
    close();query.value='';category.value='';categoryTitle.value='';recommended.value=false
    try{loadPending()}catch(e){error.value=(e as Error).message}
  }
  watch(()=>[currentStore(),user()] as const,contextReset,{flush:'sync',immediate:true})
  function clearStatus(){error.value='';notice.value='';loading.value=false;saving.value=false;loaded.value=false}
  function close(){
    ++epoch;clearStatus();catalog.value=[];product.value=null;lookup.value={};cart.value=null;lines.value=[]
    cartNote.value='';orders.value=[];order.value=null;quantity.value='1';directNote.value='';requestedProduct.value='';view.value='catalog'
  }
  function openView(next:View){
    ++epoch;clearStatus();view.value=next;product.value=null;order.value=null;requestedProduct.value=''
    quantity.value='1';directNote.value=''
    if(next!=='cart'){lines.value=[];cartNote.value=''}
  }
  function scope(privateData:boolean){
    const store=currentStore(),account=user(),seq=epoch
    return {store,account,ok:()=>!!store && (!privateData||!!account) && currentStore()===store && user()===account && epoch===seq}
  }
  type ProductScope=ReturnType<typeof scope>
  const route=(s:ProductScope)=>'/customer/stores/'+s.store
  const publicRoute=(s:ProductScope)=>'/stores/'+s.store+'/products'
  async function run(mode:'read'|'write',privateData:boolean,work:(s:ProductScope)=>Promise<void>){
    if(busy.value)return
    if(privateData && !user()){error.value='请先登录并完成手机号认证。';return}
    const s=scope(privateData)
    if(!s.ok())return
    const flag=mode==='read'?loading:saving
    flag.value=true;error.value='';notice.value=''
    try{await work(s);if(s.ok())loaded.value=true}
    catch(e){if(s.ok())error.value=(e as Error).message}
    finally{if(s.ok())flag.value=false}
  }
  function remember(s:Stamp,rows:Product[]){
    assertLive(s)
    lookup.value={...lookup.value,...Object.fromEntries(rows.map(p=>[p.sku_id,p]))}
  }
  async function showProducts(restoring=false){
    if(saving.value)return
    if(!restoring)publicNavigation.value++
    openView('catalog');catalog.value=[]
    await run('read',false,async s=>{
      const args=[query.value.trim()?'q='+encodeURIComponent(query.value.trim()):'',
        category.value?'product_category_id='+encodeURIComponent(category.value):'',recommended.value?'recommended=true':''].filter(Boolean)
      const rows=await listEvery<Product>(api,s,publicRoute(s)+(args.length?'?'+args.join('&'):''),true)
      checkCatalogue(rows);remember(s,rows);catalog.value=rows
    })
  }
  async function openProduct(id:string,restoring=false){
    if(saving.value||!isId(id))return
    if(!restoring)publicNavigation.value++
    openView('product');requestedProduct.value=id
    await run('read',false,async s=>{
      const row=await api.call<Product>(publicRoute(s)+'/'+id,'GET',undefined,undefined,'')
      const listed=catalog.value.find(item=>item.product_id===id)
      if(row?.product_id!==id||!isId(row.sku_id)||listed&&row.sku_id!==listed.sku_id)
        throw Error('商品详情与原商品不一致，请刷新本店商品。')
      remember(s,[row]);product.value=row
    })
  }
  async function sameCategory(){
    if(!product.value)return
    category.value=product.value.product_category_id;categoryTitle.value=product.value.product_name
    query.value='';recommended.value=false;await showProducts()
  }
  async function clearCategory(){category.value='';categoryTitle.value='';await showProducts()}
  const cleanNote=(note:string)=>note.trim()
  function acceptCart(s:Stamp,row:S['Cart']){
    assertLive(s)
    cart.value=row;lines.value=row.items.map(x=>({sku_id:x.sku_id,quantity:String(x.cart_quantity)}));cartNote.value=row.cart_note||''
  }
  async function readCart(s:ProductScope){
    assertLive(s);const row=await api.call<S['Cart']>(route(s)+'/cart');assertLive(s);checkCart(row);return row
  }
  async function loadCart(s:ProductScope){
    const [row,publicRows]=await Promise.all([readCart(s),listEvery<Product>(api,s,publicRoute(s),true)])
    assertLive(s)
    checkCatalogue(publicRows)
    // A current public catalogue, not stale item names/prices for products now off sale.
    lookup.value=Object.fromEntries(publicRows.map(p=>[p.sku_id,p]))
    acceptCart(s,row)
  }
  async function showCart(){
    if(saving.value)return
    openView('cart');cart.value=null
    await run('read',true,loadCart)
  }
  async function putCart(s:ProductScope,base:S['Cart'],items:S['CartLineInput'][],note:string){
    assertLive(s)
    if(items.length>100)throw new Error('购物车最多支持 100 种商品。')
    const body:S['CartInput']={items,...(base.row_version?{row_version:base.row_version}:{}),...(note?{cart_note:note}:{})}
    const path=route(s)+'/cart',signature=[owner(),path,body]
    try{
      const changed=await api.call<S['Cart']>(path,'PUT',body,cartKey(signature))
      confirmCart(changed,body,base.cart_id);acceptCart(s,changed);cartKey(signature,true);return changed
    }catch(e){
      if(s.ok() && e instanceof ApiError && e.code==='VERSION_CONFLICT'){
        acceptCart(s,await readCart(s))
        throw new Error('购物车已有变化，已读取最新内容，请重新核对数量。')
      }
      throw e
    }
  }
  async function sendAdd(s:ProductScope,intent:PendingAdd,fresh=false){
    assertLive(s)
    try{
      const row=await api.call<S['Cart']>(route(s)+'/cart','PUT',intent.body,intent.key)
      assertLive(s);confirmCart(row,intent.body,intent.cartId);forgetPending(intent,'add')
      acceptCart(s,row);notice.value='加购已确认，没有占用库存。'
      return row
    }catch(e){
      if(s.ok() && rejectedWrite(e,fresh))forgetPending(intent,'add')
      if(s.ok() && e instanceof ApiError && e.code==='VERSION_CONFLICT'){
        acceptCart(s,await readCart(s))
        throw new Error('购物车已有变化，已读取最新内容，请重新核对数量。')
      }
      throw e
    }
  }
  async function retryAdd(){
    await run('write',true,async s=>{
      loadPending();const intent=pendingAdd.value;if(intent?.owner!==owner())return
      await sendAdd(s,intent)
      // Replays can return an older cart snapshot. Do not allow edits from that snapshot.
      try{acceptCart(s,await readCart(s))}
      catch{if(s.ok()){cart.value=null;lines.value=[];notice.value='加购已确认，请刷新购物车后继续。'}}
    })
  }
  async function addToCart(sku:string,value:string|number=1){
    await run('write',true,async s=>{
      loadPending()
      if(pendingAdd.value)throw new Error('上一次加购结果未确认，请先核实。')
      const item=bySku(sku)
      if(!item||item.inventory_status==='out_of_stock')throw new Error('这个商品暂不可加购，请刷新本店商品。')
      const add=integer(value),base=await readCart(s)
      const existing=base.items.find(l=>l.sku_id===sku)
      const items=base.items.map(l=>({sku_id:l.sku_id,cart_quantity:l.sku_id===sku?integer(l.cart_quantity+add):l.cart_quantity}))
      if(!existing)items.push({sku_id:sku,cart_quantity:add})
      if(items.length>100)throw new Error('购物车最多支持 100 种商品。')
      const body:S['CartInput']={items,...(base.row_version?{row_version:base.row_version}:{}),...(base.cart_note?{cart_note:base.cart_note}:{})}
      const who=owner(),intent={owner:who,body,key:actionKey()([who,body]),cartId:base.cart_id}
      assertLive(s)
      uni.setStorageSync(storeKey(who,'add'),intent);pendingAdd.value=intent
      await sendAdd(s,intent,true)
    })
  }
  function drop(sku:string){if(!busy.value)lines.value=lines.value.filter(row=>row.sku_id!==sku)}
  function draftInput(){
    return {items:lines.value.map(row=>({sku_id:row.sku_id,cart_quantity:integer(row.quantity)})),note:cleanNote(cartNote.value)}
  }
  async function saveCart(){
    await run('write',true,async s=>{
      loadPending()
      if(pendingAdd.value)throw new Error('上一次加购结果未确认，请先核实。')
      const base=cart.value;if(!base)throw new Error('请重新打开购物车。')
      const {items,note}=draftInput();await putCart(s,base,items,note);notice.value='购物车已保存。'
    })
  }
  async function deliver(s:ProductScope,intent:Pending){
    assertLive(s)
    const result=await api.call<S['CustomerOrder']>(route(s)+'/product-requests','POST',intent.body,intent.key)
    assertLive(s)
    const expected='items' in intent.body?intent.body.items:intent.expected
    if(!purchaseReceipt(result,s.store,expected))
      throw Error('购买需求回执与本次请求不一致，请核实上次提交。')
    forgetPending(intent,'submit')
    view.value='order';order.value=result;product.value=null;cart.value=null;lines.value=[];cartNote.value='';directNote.value=''
    notice.value='已读回原购买需求。没有在线付款。'
    return result
  }
  async function submit(s:ProductScope,body:S['ProductRequestInput'],expected?:S['ProductRequestLine'][]){
    const who=owner(),intent={owner:who,body,expected,key:submissionKey([who,body],true)}
    assertLive(s)
    // Save the original body and key before network submission, partitioned by account and store.
    // If storage rejects the write, don't send an operation we cannot later recover.
    uni.setStorageSync(storeKey(who,'submit'),intent);pending.value=intent
    try{await deliver(s,intent);notice.value='购买需求已提交，等待门店确认。没有在线付款。'}
    catch(e){if(s.ok()&&rejectedWrite(e,true))forgetPending(intent,'submit');throw e}
  }
  async function retrySubmission(){
    await run('write',true,async s=>{
      loadPending()
      const intent=pending.value
      if(intent?.owner!==owner())return
      const original=await deliver(s,intent)
      const latest=await api.call<S['CustomerOrder']>(route(s)+'/orders/'+original.order.order_id)
      assertLive(s)
      if(!readableOrder(latest,s.store,original.order.order_id) ||
         latest.order.order_type!=='product')throw Error('请重新打开本店原单。')
      order.value=latest
    })
  }
  async function submitCart(){
    await run('write',true,async s=>{
      loadPending()
      if(pending.value)throw new Error('上一次提交结果未确认，请先核实原请求。')
      if(pendingAdd.value)throw new Error('上一次加购结果未确认，请先核实。')
      let base=cart.value;if(!base)throw new Error('请重新打开购物车。')
      const {items,note}=draftInput()
      if(!items.length)throw new Error('购物车没有商品。')
      if(items.some(l=>bySku(l.sku_id)?.inventory_status!=='available'))
        throw new Error('购物车含暂不可用商品，请先移除并刷新。')
      const original=base.items.map(x=>({sku_id:x.sku_id,cart_quantity:x.cart_quantity}))
      if(JSON.stringify(original)!==JSON.stringify(items) || (base.cart_note||'')!==note)base=await putCart(s,base,items,note)
      if(!base.cart_id||!base.row_version)throw new Error('购物车版本未读回，请刷新。')
      await submit(s,{cart_id:base.cart_id,row_version:base.row_version,...(note?{cart_note:note}:{})},
        items.map(x=>({sku_id:x.sku_id,requested_quantity:x.cart_quantity})))
    })
  }
  async function submitDirect(){
    await run('write',true,async s=>{
      loadPending()
      if(pending.value)throw new Error('上一次提交结果未确认，请先核实原请求。')
      const p=product.value
      if(!p||p.inventory_status==='out_of_stock')throw new Error('商品当前不可提交。')
      const note=cleanNote(directNote.value)
      await submit(s,{items:[{sku_id:p.sku_id,requested_quantity:integer(quantity.value)}],...(note?{cart_note:note}:{})})
    })
  }
  async function showOrders(){
    if(saving.value)return
    openView('orders');orders.value=[]
    await run('read',true,async s=>{
      const rows=await listEvery<S['OrderListRow']>(api,s,route(s)+'/orders?order_type=product')
      assertLive(s)
      if(!rows.every(r=>readableOrderRow(r,s.store)&&r.order_type==='product')||new Set(rows.map(r=>r.order_id)).size!==rows.length)
        throw Error('暂时无法核对本店商品订单，请重试。')
      orders.value=rows
    })
  }
  async function openOrder(id:string){
    if(saving.value||!isId(id))return
    openView('order')
    await run('read',true,async s=>{
      const row=await api.call<S['CustomerOrder']>(route(s)+'/orders/'+id)
      assertLive(s)
      if(!readableOrder(row,s.store,id)||row.order.order_type!=='product')throw Error('请重新打开本店原商品订单。')
      order.value=row
    })
  }
  return {publicNavigation,requestedProduct,view,loading,saving,busy,error,notice,catalog,product,mediaURLs,dropMedia,query,category,categoryTitle,recommended,loaded,
    cart,cartSize,lines,cartNote,quantity,directNote,orders,order,signedIn,pending,pendingAdd,bySku,close,showProducts,openProduct,
    sameCategory,clearCategory,showCart,addToCart,retryAdd,drop,saveCart,submitCart,submitDirect,retrySubmission,showOrders,openOrder}
}
export type CustomerProducts=ReturnType<typeof customerProducts>
