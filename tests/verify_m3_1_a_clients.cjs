// Staff index.vue + its live inventory work object; all business responses come from the disposable local server.
const assert = require('node:assert/strict')
const { nextTick } = require('vue')
const { mount, storage, calls } = require('./verify_k2_clients.cjs')
const endpoint = new URL(process.argv[2])
assert.equal(endpoint.hostname,'127.0.0.1')
global.uni.showModal = async () => ({confirm:true,cancel:false})


// Compile and render the real SFC (including its child form); no dummy render() or copied warning.
// Walking the resulting Vue nodes lets this regression activate the real visible post button.
async function stockPanel(work) {
  if(!stockPanel.component) {
    const fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
    const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild')
    const filename=path.resolve(__dirname,'../apps/miniapp/src/workbench/pages/index/StaffStock.vue')
    const built=await build({entryPoints:[filename],bundle:true,write:false,format:'cjs',platform:'node',external:['vue'],
      define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(endpoint.href.replace(/\/$/,''))},
      plugins:[{name:'render-real-wechat-template',setup(ctx){
        ctx.onLoad({filter:/\.vue$/},({path:file})=>{
          const native=tag=>['view','text','picker','switch'].includes(tag)
          const {descriptor,errors}=parse(fs.readFileSync(file,'utf8'),{filename:file,templateParseOptions:{isCustomElement:native}})
          assert.deepEqual(errors,[])
          const {content}=compileScript(descriptor,{id:path.basename(file),inlineTemplate:true,
            templateOptions:{compilerOptions:{isCustomElement:native}}})
          return {contents:content,loader:'ts',resolveDir:path.dirname(file)}
        })
      }}]})
    const mod=new Module(filename,module);mod.paths=Module._nodeModulePaths(path.dirname(filename))
    mod._compile(built.outputFiles[0].text,filename+'.cjs');stockPanel.component=mod.exports.default
  }
  const {createSSRApp}=require('vue'),{renderToString}=require('@vue/server-renderer')
  const component=stockPanel.component
  let tree
  const app=createSSRApp({...component,setup(props,ctx){
    const render=component.setup(props,ctx)
    return (...args)=>{tree=render(...args);return tree}
  }},{work})
  const html=await renderToString(app)
  const flatten=node=>!node?[]:Array.isArray(node)?node.flatMap(flatten):typeof node==='object'?[node,...flatten(node.children)]:[]
  const contents=node=>Array.isArray(node)?node.map(contents).join(''):typeof node==='object'&&node?contents(node.children):String(node??'')
  function click(label) {
    const button=flatten(tree).find(n=>n.type==='button'&&contents(n).includes(label))
    assert.ok(button && !button.props?.disabled && typeof button.props.onClick==='function','No enabled button: '+label)
    return button.props.onClick({})
  }
  return {html,click}
}

// Scope changes and network latency are injected only *after* the live server has replied.
function holdResponse(matches) {
  const real=global.uni.request, records=[]
  let release,notify,once=true
  const held=new Promise(ok=>{release=ok}), started=new Promise(ok=>{notify=ok})
  global.uni.request=async args=>{
    const result=await real(args)
    if(matches(args)){
      records.push({key:args.header['Idempotency-Key'],data:result.data?.data})
      if(once){once=false;notify();await held}
    }
    return result
  }
  return {records,release,async arrived(){
    let timer
    try {await Promise.race([started,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Live response never arrived')),12000)})])}
    finally {clearTimeout(timer)}
  },close(){release();global.uni.request=real}}
}

async function request(path, method='GET', data, token, key) {
  const headers={'Content-Type':'application/json','X-Miniapp-Client':(path.startsWith('/auth/')||path==='/owner/store')?'customer':'staff'}
  if(token)headers.Authorization='Bearer '+token
  if(key)headers['Idempotency-Key']=key
  const r=await fetch(endpoint.href.replace(/\/$/,'')+path,{method,headers,body:data===undefined?undefined:JSON.stringify(data)})
  const packet=await r.json()
  assert.ok(r.ok,path+' '+r.status+' '+packet.code)
  return packet.data
}

async function otherShop() {
  const exchange=()=>request('/auth/wechat/exchange','POST',{wx_login_code:'local-founder'})
  let a=await exchange()
  if(a.state==='wechat_authenticated')a=await request('/auth/wechat/phone','POST',{wx_phone_code:'local-founder-phone'},a.access_token)
  const shop=await request('/owner/store','POST',{store_name:'Vue alternate shop',store_address:'Fixture'},a.access_token,'m31-vue-other-shop')
  const s=await request('/auth/session/switch','POST',{target_context:'staff'},(await exchange()).access_token);return {id:shop.store_id,token:s.access_token}
}

async function run(){
  const { page:s,onShow }=await mount('staff')
  await s.login();assert.equal(s.phase.value,'ready',s.error.value)
  const store=s.context.value.staff_context.store_id
  assert.equal(store,'910001')
  await s.showStock()
  const w=s.stock
  const okay=()=>assert.equal(w.error.value,'')
  const freshStock=async()=>{await w.showProducts();okay()}
  const pick=name=>{const p=w.products.value.find(x=>x.product_name===name);assert.ok(p,'Missing '+name);return p}
  const assertStock=(p,n)=>assert.deepEqual([p.on_hand_inventory_qty,p.reserved_inventory_qty,p.available_inventory_qty],[n,0,n])
  await w.showCategories();okay();w.editCategory()
  Object.assign(w.categoryForm.value,{name:'Vue stock category',sort:'4'})
  await w.saveCategory();okay()
  const category=w.categories.value.find(c=>c.product_category_name==='Vue stock category');assert.ok(category)
  await freshStock();w.editProduct()
  const name='Vue freeze dried'
  Object.assign(w.productForm.value,{category:category.product_category_id,name,price:'25.20',spec:'桶 500g'})
  await w.saveProduct();okay();await freshStock()
  const p=pick(name);assertStock(p,0);assert.deepEqual(p.sku_spec_values,{label:'桶 500g'})
  assert.ok((await stockPanel(w)).html.includes('桶 500g'),'Nonempty spec is not displayed on actual product list')
  w.editProduct(p);w.productForm.value.spec='桶 1kg';await w.saveProduct();okay();await freshStock()
  assert.deepEqual(pick(name).sku_spec_values,{label:'桶 1kg'})
  const originalRequest=global.uni.request
  const updates=[]
  global.uni.request=args=>{
    if(args.method==='PUT'&&new URL(args.url).pathname.endsWith('/staff/products/'+p.sku_id))updates.push(args.data)
    return originalRequest(args)
  }
  try {
    w.editProduct(pick(name));w.productForm.value.price='26.20';await w.saveProduct();okay();await freshStock()
    assert.equal(updates.length,1)
    assert.ok(!Object.hasOwn(updates[0],'sku_spec_values')&&!Object.hasOwn(updates[0],'product_image_refs'))
    assert.equal(pick(name).sale_price,'26.20')
    assert.deepEqual(pick(name).sku_spec_values,{label:'桶 1kg'})
  } finally {global.uni.request=originalRequest}
  console.log('PASS Vue price edit omits untouched spec and image fields')
  // Server has committed the draft, but its receipt has not reached the form. Navigating away then
  // re-entering retries the same persisted command, never a second editing draft.
  const receipt=holdResponse(a=>a.method==='POST'&&new URL(a.url).pathname.endsWith('/staff/stock-intakes'))
  try {
    const opening=w.start(), secondTap=w.start()
    await receipt.arrived();await secondTap
    assert.equal(receipt.records.length,1)
    await w.showProducts();receipt.release();await opening
    const slot=()=>[...storage].find(([k])=>k.endsWith(':command:POST:/staff/stock-intakes'))?.[1]?.key
    const set=global.uni.setStorageSync,send=global.uni.request
    const first=receipt.records[0].key
    try{
      for(const row of [{...receipt.records[0].data,stock_intake_id:''},
                        {...receipt.records[0].data,stock_intake_status:'posted'}]){
        global.uni.request=async r=>r.url.endsWith('/staff/stock-intakes')&&r.method==='POST'
          ?{statusCode:201,data:{data:row}}:send(r)
        await w.start()
        assert.ok(w.error.value&&!w.draft.value,'a damaged draft head cannot be bound')
        assert.equal(slot(),first)
      }
      global.uni.request=send
      global.uni.setStorageSync=(k,v)=>{
        if(k.endsWith(':active'))throw Error('synthetic storage pressure')
        set(k,v)
      }
      await w.start()
      assert.ok(w.error.value)
      assert.equal(slot(),first,'retain the create key until the active draft id has actually been saved')
    }finally{global.uni.request=send;global.uni.setStorageSync=set}
    await w.start();okay()
    assert.equal(receipt.records.length,3)
    assert.equal(receipt.records[0].key,receipt.records[1].key)
    assert.equal(receipt.records[0].key,receipt.records[2].key)
    assert.equal(slot(),undefined)
    assert.ok(receipt.records[0].key)
    assert.equal(receipt.records[0].data.stock_intake_id,receipt.records[1].data.stock_intake_id)
    assert.equal(w.draft.value.stock_intake_id,receipt.records[0].data.stock_intake_id)
  } finally {receipt.close()}
  const panel=await stockPanel(w)
  assert.ok(w.localDraftNotice.includes('当前设备') && w.localDraftNotice.includes('换设备') && panel.html.includes(w.localDraftNotice),'Current-device-only warning is not visible in the intake page')
  const lot=w.draft.value.stock_intake_id
  assert.equal(w.draft.value.stock_intake_status,'editing')
  w.addExisting(pick(name));const chosen=w.lines.value.find(l=>l.sku===p.sku_id);assert.ok(chosen)
  chosen.qty='10';await nextTick()
  const credential=storage.get('newpet:staff:token')
  const before=await request('/staff/stock-intakes/'+lot,'GET',undefined,credential)
  assert.equal(before.stock_intake_status,'editing');assert.deepEqual(before.items,[])
  let live=await request('/staff/products?q=Vue','GET',undefined,credential)
  assertStock(live.items.find(x=>x.sku_id===p.sku_id),0)
  // Same device re-opens the server's header plus *its own* unsent local lines.
  const restored=await mount('staff')
  await restored.page.showStock()
  const flow=restored.page.stock
  await flow.resume()
  assert.equal(flow.draft.value?.stock_intake_id,lot,flow.error.value)
  assert.equal(flow.lines.value.find(l=>l.sku===p.sku_id)?.qty,'10')
  const fresh=async()=>{await flow.showProducts();assert.equal(flow.error.value,'')}
  // Only the session crosses this simulated device boundary: same account/store, different local storage.
  const device=new Map(storage)
  storage.clear();storage.set('newpet:staff:token',credential)
  try {
    const elsewhere=await mount('staff');await elsewhere.page.showStock()
    assert.ok(!elsewhere.page.stock.lines.value.some(l=>l.sku===p.sku_id),'Unsubmitted line crossed devices')
  } finally {storage.clear();for(const [k,v] of device)storage.set(k,v)}
  const reviewing=await stockPanel(flow);await reviewing.click('核对实际到货');assert.ok(flow.review.value)
  const confirm=await stockPanel(flow), countPosts=()=>calls.filter(([m,path])=>m==='POST'&&path.endsWith('/'+lot+'/post')).length
  const initialPosts=countPosts()
  const bridge=global.uni.request,keys=[]
  global.uni.request=async r=>{
    const reply=await bridge(r)
    if(r.url.endsWith('/'+lot+'/post')&&r.method==='POST'){
      keys.push(r.header['Idempotency-Key'])
      if(keys.length===1)return {...reply,data:{...reply.data,data:{...reply.data.data,items:[]}}}
    }
    return reply
  }
  try{
    await Promise.all([confirm.click('确认入库'),confirm.click('确认入库')])
    assert.ok(flow.error.value&&flow.draft.value?.stock_intake_id===lot)
    assert.equal(countPosts()-initialPosts,1,'Double tap issued two posting calls')
    await (await stockPanel(flow)).click('确认入库')
    assert.equal(flow.error.value,'');assert.ok(keys[0]);assert.deepEqual(keys,[keys[0],keys[0]])
  }finally{global.uni.request=bridge}
  await fresh();assertStock(flow.products.value.find(x=>x.sku_id===p.sku_id),10)
  assert.match((await stockPanel(flow)).html,/总库存<\/text>\s*<text[^>]*>10<\/text>/)
  await flow.showHistory();await flow.openHistory(lot)
  assert.equal(flow.detail.value.stock_intake_status,'posted',flow.error.value)
  assert.ok(flow.detail.value.stock_intake_posted_at)
  assert.equal(flow.detail.value.items[0].stock_intake_quantity,10)
  assert.ok(calls.some(([m,path,role])=>m==='POST'&&role==='staff'&&path.endsWith('/'+lot+'/post')))

  // Pause an actual entitled A-shop HTTP response after fetch, then change the authenticated session to B.
  const second=await otherShop()
  const prior=holdResponse(a=>a.method==='GET'&&new URL(a.url).pathname.endsWith('/staff/products'))
  try{
    const delayed=flow.showProducts()
    await prior.arrived()
    storage.set('newpet:staff:token',second.token)
    await restored.onShow()
    assert.equal(restored.page.context.value.staff_context.store_id,second.id)
    await restored.page.showStock()
    prior.release();await delayed
    assert.ok(!flow.products.value.some(x=>x.sku_id===p.sku_id),'Stale A data shown in B')
    assert.ok(!flow.lines.value.some(x=>x.sku===p.sku_id),'A draft data shown in B')
    assert.ok(!flow.detail.value || flow.detail.value.stock_intake_id!==lot,'A history shown in B')
  }finally{prior.close()}

  console.log('PASS real staff Vue + live HTTP: category -> rendered SKU/spec 0 -> visible device-only draft notice, local reopen/device isolation -> confirm button -> 10 posted -> history; late response rejected after authenticated store switch')
}
run().catch(e=>{console.error(e);process.exitCode=1})
