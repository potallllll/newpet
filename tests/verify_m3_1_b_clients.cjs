// Real index page setup, real feature component templates, synthetic device bridge only.
// Real writes use localhost HTTP to an isolated MySQL/Redis backend. Only receipt
// fault injection intercepts a client-side replay; never bypass the original write.
const stillUnconfirmed=require('./receipt_faults.cjs')
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild')
const {createSSRApp}=require('vue'),{renderToString}=require('@vue/server-renderer')
const {mount,storage}=require('./verify_k2_clients.cjs')
const markerErrors=[]
async function protectAttempt(pending,restart,prefix){
  const original=global.uni,key=pending.value.key,read=original.getStorageSync
  const markers=new Map(storage)
  for(const kind of ['unreadable','corrupt']){
    let calls=0,changed=0
    try{
      global.uni={...original,
        getStorageSync:k=>{
          if(k.startsWith(prefix)&&read(k)?.key===key){
            if(kind==='unreadable')throw Error('synthetic read error')
            return {...read(k),key:''}
          }
          return read(k)
        },
        setStorageSync:(k,v)=>{if(k.startsWith(prefix))changed++;original.setStorageSync(k,v)},
        request:async()=>{calls++;throw Error('write should have been blocked')}
      }
      await restart()
      if(calls||changed||pending.value?.key!==key)markerErrors.push([prefix,kind,calls,changed])
    }finally{
      global.uni=original
      for(const [k,v] of markers)storage.set(k,v)
      pending.value=[...markers.values()].find(v=>v?.key===key)
    }
  }
}
const base=new URL(process.argv[2])
assert.equal(base.hostname,'127.0.0.1')
const STORE='910001',OWN='/customer/stores/'+STORE,PUBLIC='/stores/'+STORE+'/products'
const staffPath='/staff/orders'
const key=role=>storage.get('newpet:'+role+':token')
const trace=[]
const deviceRequest=global.uni.request
global.uni.request=args=>{
  const u=new URL(args.url)
  assert.equal(u.origin,base.origin)
  trace.push({path:u.pathname.replace('/api/v1',''),query:Object.fromEntries(u.searchParams),method:args.method,
    role:args.header['X-Miniapp-Client'],authorized:Object.hasOwn(args.header,'Authorization'),key:args.header['Idempotency-Key'],data:args.data})
  return deviceRequest(args)
}
global.uni.showModal=async()=>({confirm:true,cancel:false})
const check=(w)=>assert.equal(w.error.value,'')
const id=row=>row.order.order_id
const status=row=>row.order.customer_visible_status
const ids=rows=>rows.map(id)
const compare=(a,b)=>BigInt(a)<BigInt(b)?-1:BigInt(a)>BigInt(b)?1:0
const byTime=(x,y)=>Date.parse(x)-Date.parse(y)

async function req(p,{role='staff',method='GET',body,token=key(role)}={}){
  const hdr={'Content-Type':'application/json','X-Miniapp-Client':role}
  if(token)hdr.Authorization='Bearer '+token
  const res=await fetch(base.href+p,{method,headers:hdr,body:body===undefined?undefined:JSON.stringify(body)})
  const out=await res.json()
  assert.ok(res.ok,p+' '+res.status+' '+out.code)
  return out.data
}
async function tokenB(){
  const opts={role:'customer',method:'POST',body:{wx_login_code:'local-founder'},token:null}
  const a=await req('/auth/wechat/exchange',opts)
  assert.equal(a.state,'authenticated')
  assert.notEqual(a.context.staff_context.store_id,STORE)
  const w=await req('/auth/session/switch',{method:'POST',role:'customer',token:a.access_token,body:{target_context:'staff'}});return {access:w.access_token,store:w.context.staff_context.store_id}
}
const cache=new Map()
async function panel(role,name,work,listeners={}){
  const file=path.resolve(__dirname,'../apps/miniapp/src/'+(role==='staff'?'workbench/':'')+'pages/index/'+name+'.vue')
  if(!cache.has(file)){
    const native=tag=>['view','text','picker','switch','scroll-view'].includes(tag)
    const result=await build({entryPoints:[file],bundle:true,write:false,format:'cjs',platform:'node',external:['vue'],
      define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(base.href)},
      plugins:[{name:'compile-real-miniapp-component',setup(ctx){
        ctx.onLoad({filter:/\.vue$/},({path:name})=>{
          const {descriptor,errors}=parse(fs.readFileSync(name,'utf8'),{filename:name,templateParseOptions:{isCustomElement:native}})
          assert.deepEqual(errors,[])
          const {content}=compileScript(descriptor,{id:path.basename(name),inlineTemplate:true,
            templateOptions:{compilerOptions:{isCustomElement:native}}})
          return {contents:content,loader:'ts',resolveDir:path.dirname(name)}
        })
      }}]})
    const mod=new Module(file,module);mod.paths=Module._nodeModulePaths(path.dirname(file))
    mod._compile(result.outputFiles[0].text,file+'.cjs');cache.set(file,mod.exports.default)
  }
  const c=cache.get(file)
  let vnodes
  const app=createSSRApp({...c,setup(props,ctx){
    const render=c.setup(props,ctx)
    return (...args)=>{vnodes=render(...args);return vnodes}
  }},{work,...listeners})
  const html=await renderToString(app)
  const flatten=x=>!x?[]:Array.isArray(x)?x.flatMap(flatten):typeof x==='object'?[x,...flatten(x.children)]:[]
  const content=x=>Array.isArray(x)?x.map(content).join(''):x&&typeof x==='object'?content(x.children):String(x??'')
  function click(text,index=0){
    const b=flatten(vnodes).filter(node=>node.type==='button'&&content(node).includes(text))[index]
    assert.ok(b && !b.props?.disabled && typeof b.props?.onClick==='function','Missing enabled button '+text)
    return b.props.onClick({})
  }
  return {html,click}
}

function hold(match){
  const original=global.uni.request
  let wake,release,once=true
  const arrived=new Promise(ok=>{wake=ok}),blocked=new Promise(ok=>{release=ok})
  global.uni.request=async args=>{
    const reply=await original(args)
    if(once && match(new URL(args.url),args)){
      once=false;wake(reply);await blocked
    }
    return reply
  }
  return {async wait(){
    let timer
    try{return await Promise.race([arrived,new Promise((_,bad)=>{timer=setTimeout(()=>bad(Error('Real HTTP did not arrive')),12000)})])}
    finally{clearTimeout(timer)}
  },release,close(){release();global.uni.request=original}}
}

// Run on both real page controllers, but isolate these mismatched HTTP 200
// projections from the live HTTP flows below. No synthetic write leaves this bridge.
async function verifyProductBindings(p,w){
  const original=uni.request,failures=[]
  const item={order_item_id:'190',pet_id:null,service_item_id:null,sku_id:'42',item_name:'模拟商品',
    requested_quantity:2,confirmed_quantity:null,item_original_unit_price:'3.00',item_original_amount:null}
  const order={order_type:'product',order_id:'185',store_id:STORE,customer_visible_status:'pending',
    payment_status:'unpaid',original_receivable_amount:null,final_receivable_amount:null,paid_amount:'0.00',
    refund_amount:'0.00',created_at:'2026-01-01T08:00:00Z'}
  const current={order,customer_id:'112',order_amount_version:'99',order_performance_staff_id:null,
    items:[item],settlements:[],service_record_ids:[],boarding_ids:[],order_hold_expires_at:null}
  const read={...current,business_scenario:'normal'}
  const changed={...current,order_amount_version:'100',order:{...order,customer_visible_status:'cancelled'}}
  const product={product_id:'41',sku_id:'42',product_category_id:'43',product_name:'模拟商品',
    sku_spec_values:null,sale_price:'3.00',inventory_status:'available',product_image_refs:[],
    product_description:null,is_recommended:false,boarding_feed_enabled:false}
  const staffProduct={...product,on_hand_inventory_qty:11,reserved_inventory_qty:3,available_inventory_qty:8,product_enabled:true,row_version:'1'}
  let availability=staffProduct,availabilityGets=0
  let row=read,reply,listing,detail=product,unexpected=0
  const keys=[],editedKeys=[],confirmKeys=[]
  const cartItem={cart_item_id:'71',sku_id:'42',cart_quantity:1}
  const validCart={cart_id:'70',row_version:'72',items:[cartItem],cart_note:null}
  let cart=validCart
  const expect=(ok,description)=>{if(!ok)failures.push(description)}
  const ok=data=>({statusCode:200,header:{},data:{data:structuredClone(data)}})
  try{
    uni.request=async req=>{
      const route=new URL(req.url).pathname.slice('/api/v1'.length)
      if(req.method==='GET'){
        if(route==='/customer/stores/'+STORE+'/cart')return ok(cart)
        if(route==='/owner/staff')return ok({items:[],next_cursor:null})
        if(route==='/staff/products'){
          const q=new URL(req.url).searchParams
          if(req.header['X-Miniapp-Client']==='staff'&&Object.hasOwn(req.header,'Authorization')&&q.size===2&&q.get('q')===item.item_name&&q.get('limit')==='50'){
            availabilityGets++;return ok({items:[availability],next_cursor:null})
          }
        }
        if(route===PUBLIC+'/41')return ok(detail)
        if(route===PUBLIC||route===staffPath)return ok(listing)
        if(route===staffPath+'/185')return ok(row)
      }
      if(req.method==='POST'&&route==='/staff/product-orders/185/cancel'){
        keys.push(req.header['Idempotency-Key'])
        return ok(reply)
      }
      if(req.method==='POST'&&route==='/staff/product-orders/185/items'&&req.header['X-HTTP-Method-Override']==='PATCH'){
        editedKeys.push(req.header['Idempotency-Key']);return ok(reply)
      }
      if(req.method==='POST'&&route==='/staff/product-orders/185/confirm'){
        confirmKeys.push(req.header['Idempotency-Key']);return ok(reply)
      }
      unexpected++
      throw Error('unexpected request in product binding fixture')
    }
    for(const bad of [{...product,product_id:'42'},{...product,sku_id:null}]){
      detail=bad;await p.openProduct('41')
      expect(!p.product.value&&!p.loaded.value&&!!p.error.value,'wrong or unusable product')
    }
    detail=product;await p.openProduct('41')
    expect(p.product.value?.sku_id==='42'&&!p.error.value,'separate product/SKU IDs accepted')
    for(const page of [{items:[product]}, {items:[product],next_cursor:false},
      {items:[product,product],next_cursor:null}]){
      listing=page;await p.showProducts()
      expect(!p.loaded.value&&!!p.error.value&&!p.catalog.value.length,'partial or duplicate product page')
    }
    listing={items:[product],next_cursor:null};await p.showProducts()
    detail={...product,sku_id:'39'};await p.openProduct('41')
    expect(!p.product.value&&!!p.error.value,'catalog SKU changed under same product')
    for(const bad of [{...validCart,cart_id:null},{...validCart,row_version:null},
        {...validCart,items:[cartItem,{...cartItem,cart_item_id:'75'}]},
        {...validCart,items:[{...cartItem,cart_quantity:0}]}]){
      cart=bad;await p.showCart()
      expect(!p.cart.value&&!p.loaded.value&&!!p.error.value,'malformed cart blocked before overwrite')
    }
    cart=validCart;await p.showCart()
    expect(p.loaded.value&&p.cart.value?.items.length===1&&!p.error.value,'valid cart')
    const wrong={...read,order:{...order,order_id:'186'}}
    for(const bad of [wrong,{...read,order:{...order,store_id:'7'}},{...read,items:null}]){
      row=bad;await w.openOrder('185')
      expect(!w.order.value&&!!w.error.value,'mismatched staff order blocked')
    }
    for(const bad of [[read,read],[{...read,order:{...order,store_id:'7'}}]]){
      listing={items:bad,next_cursor:null};await w.load()
      expect(!w.loaded.value&&!w.rows.value.length&&!!w.error.value,'unsafe staff order queue rejected as a whole')
    }
    row=read
    for(const bad of [{...changed,order:{...changed.order,order_id:'186'}},current,
        {...changed,order_amount_version:'99'},{...changed,customer_id:'113'}]){
      await w.openOrder('185')
      reply=bad;await w.cancelOrder()
      expect(w.order.value?.order.order_id==='185'&&!!w.error.value&&!w.notice.value,'unconfirmed cancel must not report success')
    }
    row=wrong;reply=changed;await w.cancelOrder()
    expect(keys.length===5&&!!keys[0]&&new Set(keys).size===1,'uncertain cancel must preserve the original key')
    expect(w.order.value?.order.order_id==='185'&&w.order.value.order.customer_visible_status==='cancelled'&&
      !!w.notice.value&&!!w.error.value,'late incorrect readback must not replace the accepted receipt')
    const edited={...current,order_amount_version:'100',items:[{...item,confirmed_quantity:1}]}
    row=read;await w.openOrder('185');w.beginEdit();w.edit.value.items[0].quantity='1'
    for(const bad of [current,{...edited,items:[item]},{...edited,items:[{...edited.items[0],sku_id:'43'}]}]){
      reply=bad;await w.saveEdit()
      expect(w.edit.value&&!!w.error.value&&!w.notice.value,'uncertain edit retains input')
    }
    reply=edited;await w.saveEdit()
    expect(editedKeys.length===4&&!!editedKeys[0]&&new Set(editedKeys).size===1&&
      !!w.notice.value&&!!w.error.value&&w.order.value?.order_amount_version==='100','stale edit readback cannot replace verified mutation')
    row={...edited,business_scenario:'normal'};await w.openOrder('185');w.beginEdit()
    reply=edited;await w.saveEdit()
    expect(!w.error.value&&!!w.notice.value&&!w.edit.value,'unchanged edit accepts NOOP version')
    async function confirm(){
      await w.openOrder('185');await w.beginConfirm()
      w.edit.value.staff=w.attribution.value[0].id;w.edit.value.amount='3.00'
    }
    for(const partial of [{...staffProduct,sku_id:'444'}, {...staffProduct,product_enabled:false},{...staffProduct,available_inventory_qty:9}]){
      availability=partial;await confirm();expect(!Object.hasOwn(w.lineAvailability.value,item.order_item_id),'unmatched, inactive or inconsistent SKU must remain unknown')
    }
    availability=staffProduct;await confirm()
    expect(availabilityGets===4&&w.lineAvailability.value[item.order_item_id]===8,'only a verified SKU and coherent inventory may supply recently available count')
    const confirmed={...edited,order_amount_version:'101',order_performance_staff_id:w.edit.value.staff,
      order:{...order,customer_visible_status:'pending_settlement',original_receivable_amount:'3.00',final_receivable_amount:'3.00'}}
    for(const bad of [{...confirmed,order_performance_staff_id:'555'},{...confirmed,order:{...confirmed.order,final_receivable_amount:'5.00'}}]){
      reply=bad;await w.confirm()
      expect(!!w.error.value&&!w.notice.value&&w.edit.value,'wrong attribution or amount cannot confirm')
      if(!w.edit.value)await confirm()
    }
    row={...confirmed,business_scenario:'normal'};reply=confirmed;await w.confirm()
    expect(!w.error.value&&!!w.notice.value&&!w.edit.value&&confirmKeys.length===3&&
      !!confirmKeys[0]&&new Set(confirmKeys).size===1,'confirmation retains original key through verification')
    expect(!unexpected,'unexpected product request')
  }finally{uni.request=original;p.close();w.reset()}
  assert.deepEqual(failures,[])
  console.log('PASS product/SKU, cart, queue, detail, confirm/edit/cancel receipts and unchanged edit replay')
}

async function run(){
  const cust=await mount('customer'),staff=await mount('staff')
  const c=cust.page,s=staff.page
  // Mount calls set the synthetic WeChat app audience. Login each role in the real page in that
  // corresponding context. Cold sessions later use the same storage bridge, not fake account data.
  await s.login();assert.equal(s.phase.value,'ready',s.error.value)
  // Set only the simulated wx login code for the customer call; all API authentication is real.
  const login=global.uni.login
  global.uni.login=async()=>({code:'local-customer'})
  try {await c.login()} finally {global.uni.login=login}
  assert.equal(c.phase.value,'ready',c.error.value)
  assert.equal(c.shop.value.store_id,STORE)
  const alternate=await tokenB()
  const productPage=()=>panel('customer','CustomerProducts',c.products)
  const staffPage=()=>panel('staff','StaffProductOrders',s.productOrders)
  const p=c.products,w=s.productOrders
  await verifyProductBindings(p,w)
  await c.showProducts();check(p)
  assert.deepEqual(new Set(p.catalog.value.map(p=>p.product_name)),new Set(['M31B Vue freezer','M31B Vue companion']))
  const frozen=p.catalog.value.find(x=>x.product_name==='M31B Vue freezer')
  assert.ok(frozen && frozen.product_id!==frozen.sku_id)
  assert.ok((await productPage()).html.includes(frozen.product_name))
  await p.openProduct(frozen.product_id);check(p)
  assert.equal(p.product.value.sku_id,frozen.sku_id)
  p.quantity.value='2'
  async function dropReceipt(action,method,suffix){
    const send=global.uni.request
    let ack
    try{
      global.uni.request=async args=>{
        const resp=await send(args)
        if(args.method===method && new URL(args.url).pathname.endsWith(suffix)){
          assert.ok(resp.statusCode>=200 && resp.statusCode<300)
          ack=resp
          throw Error('synthetic loss after commit')
        }
        return resp
      }
      await action();assert.ok(ack);return ack
    }finally{global.uni.request=send}
  }
  const added=await dropReceipt(async()=>(await productPage()).click('加入购物车'),'PUT','/cart')
  await stillUnconfirmed(p.pendingAdd,p.retryAdd,added,[{items:[]},{row_version:null},
    {items:[{...added.data.data.items[0],cart_quantity:3}]}])
  await p.retryAdd();check(p);assert.equal(p.pendingAdd.value,null)
  await p.showCart();check(p)
  const publicCalls=trace.filter(x=>x.path===PUBLIC)
  assert.ok(publicCalls.length>=2 && publicCalls.every(x=>!x.authorized))
  assert.ok(trace.some(x=>x.path===OWN+'/cart'&&x.authorized))
  assert.equal(p.cart.value.items[0].cart_quantity,2)
  assert.ok((await productPage()).html.includes(frozen.product_name))
  async function stock(sku=frozen.sku_id){
    const row=(await req('/staff/products?limit=50')).items.find(q=>q.sku_id===sku)
    return [row.on_hand_inventory_qty,row.reserved_inventory_qty,row.available_inventory_qty]
  }
  assert.deepEqual(await stock(),[5,0,5])

  // Drop only the committed response, not the POST. The real pending-recovery action must use
  // the same original request/key and read back its receipt without creating a second order.
  const orig=global.uni.request
  let delayed
  global.uni.request=async args=>{
    const reply=await orig(args)
    if(!delayed && args.method==='POST' && new URL(args.url).pathname.endsWith('/product-requests')){
      assert.equal(reply.statusCode,201)
      delayed={reply,id:id(reply.data.data),key:args.header['Idempotency-Key']}
      throw Error('Fixture deliberately drops a real response after commit')
    }
    return reply
  }
  try {await (await productPage()).click('提交购买需求')} finally {global.uni.request=orig}
  assert.ok(delayed && p.pending.value && !p.order.value)
  assert.deepEqual(await stock(),[5,0,5])
  await protectAttempt(p.pending,p.submitCart,'newpet:product:')
  const snap=delayed.reply.data.data
  await stillUnconfirmed(p.pending,p.retrySubmission,delayed.reply,[{order:{...snap.order,store_id:'1'}},
    {order:{...snap.order,order_type:'boarding'}},{items:[{...snap.items[0],requested_quantity:3}]},{items:[]}])
  await (await productPage()).click('核实上次提交');check(p)
  assert.equal(id(p.order.value),delayed.id)
  const requests=trace.filter(x=>x.path===OWN+'/product-requests')
  assert.equal(requests.length,2)
  assert.equal(requests[0].key,requests[1].key);assert.deepEqual(requests[0].data,requests[1].data)
  assert.equal(status(p.order.value),'pending')
  const oid=delayed.id

  const biz=s.business
  await biz.select('orders');check(biz)
  assert.ok(biz.next.value&&biz.orders.value.length===15)
  await biz.load(true);check(biz);assert.equal(biz.orders.value.length,30)
  const end=trace.length
  biz.filterPhone.value='19900000001'
  assert.equal(biz.next.value,null,'a changed filter invalidates the old business cursor')
  assert.equal(biz.orders.value.length,0)
  await biz.load(true);assert.equal(trace.length,end)
  const beforePhone=global.uni.request
  try{
    global.uni.request=async args=>{
      const res=await beforePhone(args)
      if(args.url.includes('/staff/customers?'))biz.filterPhone.value='different filter'
      return res
    }
    await biz.load()
  }finally{global.uni.request=beforePhone}
  assert.equal(trace.length,end+1,'stale phone lookup cannot cause a second query')
  assert.equal(biz.loaded.value,false);assert.equal(biz.busy.value,false)
  biz.reset();assert.equal(biz.filterPhone.value,'')
  await s.showProductOrders();check(w)
  const pending=w.groups.value.pending,due=w.groups.value.due,history=w.groups.value.history
  assert.equal(pending.length,52)
  assert.ok(trace.some(x=>x.path===staffPath&&x.query.order_type==='product'&&x.query.cursor))
  assert.deepEqual(ids(pending),ids([...pending].sort((a,b)=>byTime(a.order.created_at,b.order.created_at)||compare(id(a),id(b)))))
  assert.equal(due.length,4);assert.equal(history.length,1)
  assert.equal(due.at(-1).order_hold_expires_at,null)
  assert.ok(byTime(due[0].order_hold_expires_at,due[1].order_hold_expires_at)<0)
  assert.equal(due[1].order_hold_expires_at,due[2].order_hold_expires_at)
  assert.ok(compare(id(due[1]),id(due[2]))<0)
  const set1=new Set([...ids(pending),...ids(due),...ids(history)])
  assert.equal(set1.size,57)
  assert.ok((await staffPage()).html.includes('待处理'))
  w.group.value='due';assert.ok((await staffPage()).html.includes('待付款'))
  w.group.value='history';assert.ok((await staffPage()).html.includes('历史记录'));w.group.value='pending'
  w.orderNumber.value=oid
  assert.ok(w.groups.value.pending.every(o=>id(o).includes(oid)))
  w.orderNumber.value=''
  w.productName.value='not a displayed product';assert.equal(w.groups.value.pending.length,0)
  w.productName.value=''

  const start=trace.length
  w.phone.value='19900000001'
  await (await staffPage()).click('查找本店顾客');check(w)
  const around=trace.slice(start)
  assert.ok(around.some(x=>x.path==='/staff/customers'&&x.query.query==='19900000001'))
  assert.ok(!around.some(x=>x.path===staffPath),'Search selected a customer automatically')
  assert.equal(w.selectedCustomer.value,null)
  assert.deepEqual(new Set(w.customers.value.map(x=>x.customer_id)).size,2)
  assert.ok(!w.customers.value.some(x=>x.customer_name==='19900000001'),'Name/WeChat-only result leaked into phone choices')
  const phoneMatch=w.customers.value.find(x=>x.customer_id===STORE)
  assert.ok(phoneMatch)
  await (await staffPage()).click('选择 '+phoneMatch.customer_name);check(w)
  assert.equal(w.selectedCustomer.value.customer_id,STORE)
  assert.ok(trace.slice(start).some(x=>x.path===staffPath&&x.query.customer_id===STORE&&x.query.order_type==='product'))
  await w.openOrder(oid);check(w)
  await (await staffPage()).click('改单／移除商品');check(w)
  assert.ok(!(await staffPage()).html.includes('更改最终应收（选填'))
  const editStart=trace.length
  w.edit.value.amount='0.00'
  await w.saveEdit();check(w)
  const pendingEdit=trace.slice(editStart).find(x=>x.path===staffPath.replace('/orders','/product-orders')+'/'+oid+'/items')
  assert.ok(pendingEdit && !Object.hasOwn(pendingEdit.data,'final_receivable_amount'))
  assert.equal(status(w.order.value),'pending')
  await (await staffPage()).click('核对并确认需求');check(w)
  assert.equal(w.edit.value.staff,'','Attribution must require an explicit selection')
  const actor=w.attribution.value.find(x=>x.id===STORE)
  assert.ok(actor)
  w.edit.value.staff=actor.id
  w.edit.value.amount='20.00'
  await (await staffPage()).click('确认并预占');check(w)
  assert.equal(status(w.order.value),'pending_settlement')
  assert.deepEqual(await stock(),[5,2,3])
  await p.openOrder(oid);check(p);assert.equal(status(p.order.value),'pending_settlement')
  await s.payProductOrder(oid)
  const cash=s.cashier;check(cash)
  assert.equal(cash.current.value.final_receivable_amount,'20.00')
  for(const change of ['store','order','batch','detail']){
    const real=global.uni.request
    try{
      global.uni.request=async args=>{
        const res=await real(args)
        if(!args.url.includes('/staff/orders/'))return res
        const data=res.data.data
        if(args.url.includes('/settlements/')){
          if(change==='detail')data.settlement_id='999999'
        }else if(change==='store')data.order.store_id='42'
        else if(change==='order')data.order.order_id='999999'
        else if(change==='batch')data.settlements[0].order_id='999999'
        return res
      }
      await cash.open(oid)
      assert.equal(cash.current.value,null);assert.match(cash.error.value,/不一致/)
    }finally{global.uni.request=real}
  }
  await cash.open(oid);check(cash)
  cash.amount.value='20.00';cash.method.value=0
  const day=cash.day.value,prior=trace.length
  cash.day.value='2099-02-31';await cash.record()
  assert.equal(trace.length,prior);assert.match(cash.error.value,/收款时间/)
  cash.day.value=day
  // A confirmed POST is authoritative, including on the default non-wallet path.
  // Simulate a failed order refresh, then delivery of a stale order from a different store.
  async function readFault(action,state){
    const send=global.uni.request,orderId=cash.current.value.order_id,settlementId=cash.current.value.settlement_id
    let acknowledged=0,dropped=0,wrongStore=false
    try{
      global.uni.request=async args=>{
        if(acknowledged&&args.method==='GET'&&new URL(args.url).pathname.endsWith('/staff/orders/'+orderId)){
          if(!wrongStore){dropped++;throw Error('synthetic order refresh failure')}
          const stale=await send(args);stale.data.data.order.store_id='42'
          return stale
        }
        const reply=await send(args)
        if(args.method==='POST'&&reply.statusCode>=200&&reply.statusCode<300)acknowledged++
        return reply
      }
      await action()
      for(const step of ['failed','stale']){
        if(step==='stale'){wrongStore=true;await cash.refreshOriginal()}
        assert.equal(acknowledged,1);assert.equal(dropped,1)
        assert.equal(cash.posting.confirmed.value?.order_id,orderId)
        assert.equal(cash.posting.confirmed.value?.settlement_id,settlementId)
        assert.equal(cash.current.value?.settlement_status,state)
        assert.ok(cash.posting.receipt.value);assert.match(cash.error.value,/回执已确认/)
        assert.equal(cash.order.value,null)
      }
    }finally{global.uni.request=send}
    await cash.refreshOriginal();check(cash)
    assert.equal(cash.order.value.order.store_id,STORE)
  }
  await readFault(cash.record,'paid')
  assert.equal(cash.current.value.settlement_status,'paid')
  assert.deepEqual(await stock(),[3,0,3])
  await p.showOrders();check(p)
  assert.ok(p.orders.value.some(o=>o.order_id===oid&&o.customer_visible_status==='completed'))
  await p.openOrder(oid);check(p)
  assert.equal(p.order.value.order.paid_amount,'20.00')
  assert.ok((await productPage()).html.includes('20.00'))
  await s.payProductOrder(id(due.at(-1)));check(cash)
  assert.equal(cash.current.value.final_receivable_amount,'0.00')
  cash.waiverReason.value='Fixture UI waiver'
  await readFault(cash.waive,'waived')
  assert.equal(cash.current.value.settlement_status,'waived')
  await w.openOrder(oid);check(w)
  await (await staffPage()).click('登记此商品实际退货')
  w.returnForm.value.returned='1';w.returnForm.value.resale='1'
  const returned=await dropReceipt(async()=>(await staffPage()).click('登记已收到退货'),'POST','/returns')
  await stillUnconfirmed(w.pendingReturn,w.retryReturn,returned,[{order_id:'1'},{returned_qty:2},{resale_qty:0},{sku_id:frozen.sku_id==='1'?'2':'1'}])
  await w.retryReturn();check(w);assert.equal(w.pendingReturn.value,null)
  assert.equal(w.returnReceipt.value.product_return_id,returned.data.data.product_return_id)
  assert.deepEqual(await stock(),[4,0,4])
  await w.showCounter();check(w);w.addCounterSku(frozen.sku_id);w.counterAmount.value='8.00'
  const counter=await dropReceipt(async()=>(await staffPage()).click('确认柜台开单'),'POST','/staff/product-orders')
  await protectAttempt(w.pendingCounter,w.createCounter,'newpet:staff-product:')
  assert.deepEqual(markerErrors,[],'storage errors must not erase an uncertain order or permit a fresh write')
  const src=counter.data.data
  await stillUnconfirmed(w.pendingCounter,w.retryCounter,counter,[{order:{...src.order,store_id:'1'}},
    {order:{...src.order,final_receivable_amount:'7.00'}},{customer_id:'1'},{items:[]}])
  await w.retryCounter();check(w);assert.equal(w.pendingCounter.value,null)
  assert.equal(id(w.order.value),id(src));assert.deepEqual(await stock(),[4,1,3])
  assert.ok(!trace.some(x=>x.path.includes('/boardings/')&&x.path.endsWith('/product-requests')))
  console.log('PASS real customer/staff index and rendered feature templates: cart and dropped receipt recovery -> 5/2/3 -> cashier -> 3/0/3 -> customer bill, 2+ pages of three sorted groups and explicit phone selection')

  // A genuine authenticated store B is returned by the server. A store A response is physically
  // received first, then the device changes scope while the response remains queued.
  const pauseShop=hold((u)=>u.pathname.endsWith('/stores/'+STORE+'/products'))
  try{
    const stale=p.showProducts();await pauseShop.wait()
    const index=c.stores.value.findIndex(x=>x.store_id===alternate.store)
    assert.ok(index>=0,'Store B is not selectable')
    await c.chooseStore({detail:{value:index}})
    assert.equal(c.shop.value.store_id,alternate.store)
    pauseShop.release();await stale
    assert.ok(!p.catalog.value.some(x=>x.sku_id===frozen.sku_id) && !p.order.value)
    const home=c.stores.value.findIndex(x=>x.store_id===STORE)
    await c.chooseStore({detail:{value:home}})
    await c.showProducts()
  } finally {pauseShop.close()}

  const pauseLogout=hold((u)=>u.pathname.endsWith(OWN+'/orders/'+oid))
  try {
    const stale=p.openOrder(oid)
    await pauseLogout.wait()
    await c.signOut()
    assert.equal(c.phase.value,'login')
    pauseLogout.release();await stale
    assert.equal(p.order.value,null)
    assert.equal(p.catalog.value.length,0)
    assert.equal(key('customer'),undefined)
  } finally {pauseLogout.close()}

  const pauseStaff=hold((u,a)=>u.pathname.endsWith(staffPath+'/'+oid)&&a.method==='GET')
  try{
    const stale=w.openOrder(oid);await pauseStaff.wait()
    storage.set('newpet:staff:token',alternate.access)
    await staff.onShow()
    assert.equal(s.context.value.staff_context.store_id,alternate.store)
    await s.showProductOrders();check(w)
    pauseStaff.release();await stale
    assert.equal(w.order.value,null)
    assert.ok(!w.groups.value.pending.length && !w.groups.value.due.length && !w.groups.value.history.length)
  } finally {pauseStaff.close()}
  console.log('PASS actual late authenticated HTTP responses cannot populate a different customer store, signed-out customer or different staff store')
}
run().catch(e=>{console.error(e);process.exitCode=1})
