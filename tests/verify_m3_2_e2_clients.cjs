// Drive actual Vue setup/template logic against the isolated, real HTTP application.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const {parse,compileTemplate,compileScript}=require('@vue/compiler-sfc')
const {mount,mountComponent,calls}=require('./verify_k2_clients.cjs')
const {store,boarding,otherBoarding,snackSku,regularSku,nonProductOrder}=JSON.parse(process.argv[3])
assert.equal(new URL(process.argv[2]).hostname,'127.0.0.1')
for(const id of [store,boarding,otherBoarding,snackSku,regularSku,nonProductOrder])assert.match(id,/^[1-9]\d{0,19}$/)
assert.notEqual(boarding,otherBoarding)
function source(role,name){
  const f=path.join(__dirname,'..','apps','miniapp','src',role==='staff'?'workbench':'','pages','index',name+'.vue')
  const p=parse(fs.readFileSync(f,'utf8'),{filename:f})
  assert.deepEqual(p.errors,[])
  const markup=p.descriptor.template.content
  assert.deepEqual(compileTemplate({filename:f,id:'e2-live-component',source:markup}).errors,[])
  if(name==='BoardingSnacks'){
    const {content}=compileScript(p.descriptor,{id:'e2-live-component',inlineTemplate:true})
    assert.doesNotMatch(content,/\b_ctx\.w\./,'BoardingSnacks visible handlers must bind setup work, not missing render-context w')
  }
  return markup
}
const has=(rows,id)=>rows.some(o=>o.order.order_id===id)
async function run(){
  const home=source('customer','index'),card=source('customer','BoardingSnacks')
  assert.ok(home.indexOf('<BoardingSnacks')>0 && home.indexOf('<BoardingSnacks')<home.indexOf('照护时间轴'))
  assert.match(home,/@order="snackOrder"/)
  assert.match(card,/这是商品购买需求，不是付款或喂食指令。门店实际喂食仍按本次寄养要求办理。/)
  assert.match(card,/提交加餐购买需求/)
  assert.match(source('staff','StaffProductOrders'),/productScenario\(r\).*productScenario\(order\)/s)
  assert.match(source('staff','index'),/productScenario\(row\)/)

  const customer=(await mount('customer')).page
  await customer.login()
  assert.equal(customer.phase.value,'ready')
  const originalUser=customer.context.value.platform_user_id
  // The remembered store belongs to the authenticated viewer, not the guest handoff.
  const chooseFixture=async()=>{
    await customer.openStoreChooser()
    assert.ok(customer.stores.value.some(x=>x.store_id===store),'fixture store is available')
    await customer.pickListedStore(store)
    assert.equal(customer.shop.value?.store_id,store)
  }
  await chooseFixture()
  assert.equal(await customer.boarding.open(boarding),true)
  const w=customer.snacks, eventCount=customer.ownStay.value.care_timeline.length
  const ui=await mountComponent('customer','BoardingSnacks.vue',{work:w})
  const prefix='/customer/stores/'+store, submissions=[]
  const real=global.uni.request, originalLogin=global.uni.login
  const originalCart=await customer.api.call(prefix+'/cart')
  let missing=true, expired=false, orderId='', lost
  try{
    global.uni.request=async r=>{
      const isSnack=r.method==='POST' && /\/boardings\/[1-9]\d*\/product-requests$/.test(r.url)
      if(isSnack){
        submissions.push([new URL(r.url).pathname,r.header['Idempotency-Key'],JSON.parse(JSON.stringify(r.data))])
        assert.match(r.header['Idempotency-Key'],/^k2-/)
        if(expired){expired=false;return {statusCode:401,data:{code:'SESSION_REVOKED'}}}
      }
      const response=await real(r)
      if(isSnack && missing){
        assert.equal(response.statusCode,201);orderId=response.data.data.order.order_id
        lost=response;missing=false;throw new Error('simulated browser network loss AFTER real HTTP 201')
      }
      return response
    }
    assert.equal(w.mayStart.value,true)
    await w.start('direct');assert.equal(w.error.value,'')
    assert.ok(w.catalogue.value.some(p=>p.sku_id===snackSku))
    assert.ok(!w.catalogue.value.some(p=>p.sku_id===regularSku))
    w.add(regularSku);assert.equal(w.selected.value.length,0)
    const selectIndex=w.catalogue.value.findIndex(p=>p.sku_id===snackSku)+1
    ui.setup.pickSku({detail:{value:selectIndex}})
    assert.equal(w.selected.value[0].sku_id,snackSku)
    w.note.value='本次加餐购买备注'
    await w.submit()
    assert.equal(w.receipt.value,null);assert.ok(w.pending.value)
    assert.deepEqual(submissions[0][2],{items:[{sku_id:snackSku,requested_quantity:1}],cart_note:'本次加餐购买备注'})
    assert.deepEqual(await customer.api.call(prefix+'/cart'),originalCart)

    await require('./receipt_faults.cjs')(w.pending,w.retry,lost,
      [{items:[]},{items:[{...lost.data.data.items[0],requested_quantity:2}]},
       {order:{...lost.data.data.order,store_id:'2'}}])
    expired=true;await w.retry()
    assert.equal(customer.phase.value,'login');assert.equal(w.pending.value,null);assert.deepEqual(submissions[1],submissions[0])
    global.uni.login=async()=>({code:'local-new'})
    await customer.login()
    if(customer.phase.value==='phone')await customer.phone('local-new-phone')
    assert.equal(customer.phase.value,'ready')
    assert.notEqual(customer.context.value.platform_user_id,originalUser)
    // Choose through the real handler for this distinct viewer before asserting isolation.
    await chooseFixture()
    assert.equal(w.pending.value,null);assert.deepEqual(w.recoveryIds.value,[])
    assert.equal(await customer.boarding.open(boarding),false)
    await w.retry();assert.equal(submissions.length,2)

    await customer.signOut();global.uni.login=originalLogin;await customer.login()
    assert.equal(customer.context.value.platform_user_id,originalUser)
    assert.ok(w.recoveryIds.value.includes(boarding))
    assert.equal(await customer.boarding.open(otherBoarding),true)
    assert.equal(w.pending.value,null)
    assert.equal(await customer.boarding.open(boarding),true)
    assert.ok(w.pending.value)
    await w.retry()
    assert.deepEqual(submissions[2],submissions[0]);assert.equal(w.pending.value,null)
    assert.equal(w.receipt.value.order.order_id,orderId);assert.match(w.message.value,/已核实/)
    assert.equal(customer.ownStay.value.care_timeline.length,eventCount)
    await customer.snackOrder(orderId)
    assert.equal(customer.ownBill.value.order.order_id,orderId)
    assert.ok(!('business_scenario' in customer.ownBill.value))

    // Ordinary cart remains a real store-wide cart. Submit only when every SKU qualifies.
    const put=async(items,tag)=>{
      const c=await customer.api.call(prefix+'/cart')
      return customer.api.call(prefix+'/cart','PUT',{items,...(c.row_version?{row_version:c.row_version}:{})},'e2vue-cart-'+tag)
    }
    await put([{sku_id:snackSku,cart_quantity:1},{sku_id:regularSku,cart_quantity:1}],'mixed')
    assert.equal(await customer.boarding.open(otherBoarding),true)
    await w.start('cart');assert.equal(w.cartReady.value,false)
    const mixed=await customer.api.call(prefix+'/cart')
    await w.submit();assert.equal(submissions.length,3)
    assert.deepEqual(await customer.api.call(prefix+'/cart'),mixed)
    const accepted=await put([{sku_id:snackSku,cart_quantity:1}],'eligible')
    await w.start('cart');assert.equal(w.cartReady.value,true)
    await w.submit();assert.equal(w.message.value,'已提交，待门店确认')
    assert.deepEqual(submissions[3][2],{cart_id:accepted.cart_id,row_version:accepted.row_version})
    assert.notEqual(w.receipt.value.order.order_id,orderId)
    assert.deepEqual((await customer.api.call(prefix+'/cart')).items,[])

    const normal=await customer.api.call(prefix+'/product-requests','POST',{items:[{sku_id:regularSku,requested_quantity:1}]},'e2vue-normal-product')
    const staff=(await mount('staff')).page
    await staff.login()
    const start=calls.length
    await staff.showProductOrders()
    const p=staff.productOrders
    const panel=await mountComponent('staff','StaffProductOrders.vue',{work:p})
    try{
      const rows=p.groups.value.pending
      assert.ok(has(rows,orderId));assert.ok(has(rows,normal.order.order_id))
      assert.equal(calls.slice(start).filter(([,route])=>/\/staff\/orders\/[1-9]\d*$/.test(route)).length,0,'list performs no one-GET-per-label fanout')
      const label=panel.setup.productScenario
      const snack=rows.find(row=>row.order.order_id===orderId),plain=rows.find(row=>row.order.order_id===normal.order.order_id)
      assert.equal(label(snack),'寄养加餐');assert.equal(label(plain),'普通商品')
      assert.equal(snack.order.source_channel,plain.order.source_channel)
      assert.equal(label({...snack,business_scenario:undefined}),'')
      assert.equal(label({...snack,business_scenario:'unknown'}),'')
      await p.openOrder(orderId);assert.equal(label(p.order.value),'寄养加餐')
      await p.openOrder(normal.order.order_id);assert.equal(label(p.order.value),'普通商品')
      const other=await staff.api.call('/staff/orders/'+nonProductOrder)
      assert.equal(other.business_scenario,null);assert.equal(label(other),'')
    }finally{panel.unmount()}
  }finally{global.uni.request=real;global.uni.login=originalLogin;ui.unmount()}
  console.log('PASS real E2 customer/staff Vue against localhost: direct/cart, noneligible SKU, commit with lost 201, identity-scoped 401 recovery, original readback, classification on two GETs only.')
}
run().catch(e=>{console.error(e);process.exitCode=1})
