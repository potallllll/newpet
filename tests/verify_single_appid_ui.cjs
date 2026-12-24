// Drives real Vue setup and HTTP on one synthetic WeChat device. Not an IDE or phone receipt.
const assert=require('node:assert/strict')
const {mount,storage}=require('./verify_k2_clients.cjs')
const endpoint=new URL(process.argv[2])
assert.equal(endpoint.hostname,'127.0.0.1')
async function run(){
  storage.clear()
  const root=(await mount('customer',{},'same')).page
  assert.equal(root.phase.value,'login');assert.ok(root.shop.value)
  global.uni.login=async()=>({code:'local-customer'});await root.login()
  assert.equal(root.context.value.staff_context,null)
  await assert.rejects(()=>root.api.rotate('staff'),e=>e.code==='ACTION_FORBIDDEN')
  assert.equal(storage.has('newpet:staff:token'),false)
  await root.signOut()
  global.uni.login=async()=>({code:'local-owner'});await root.login()
  const id=root.context.value.platform_user_id,old=storage.get('newpet:customer:token')
  assert.equal(root.context.value.staff_context.role_key,'merchant_owner')
  const request=global.uni.request
  let resolve,started;const ready=new Promise(r=>{started=r})
  global.uni.request=async args=>{
    const result=await request(args)
    if(args.url.endsWith('/auth/session')&&args.header.Authorization==='Bearer '+old){
      started();await new Promise(r=>{resolve=r})
    }
    return result
  }
  const late=root.api.call('/auth/session');await ready
  try{
    await root.enterWorkbench()
    assert.equal(global.lastFixtureRoute,'/workbench/pages/index/index')
    assert.equal(storage.has('newpet:customer:token'),false);assert.ok(storage.get('newpet:staff:token'))
    resolve();await assert.rejects(late,/身份已更新/)
  }finally{global.uni.request=request}
  const shop=(await mount('staff',{},'same')).page
  assert.equal(shop.context.value.platform_user_id,id);assert.equal(shop.phase.value,'ready')
  assert.deepEqual(shop.staffTabs.map(x=>x.id),['workbench','business','quick','customers','me'])
  // A real inventory draft commits, the client loses its response, and the user changes modes.
  const intakePath='/staff/stock-intakes',body={stock_intake_method:'manual'}
  let originalID='',observedKey=''
  global.uni.request=async args=>{
    const r=await request(args)
    if(args.url.endsWith(intakePath)&&args.method==='POST'){
      assert.equal(r.statusCode,201);originalID=r.data.data.stock_intake_id;observedKey=args.header['Idempotency-Key']
      throw Error('lost original synthetic stock receipt')
    }
    return r
  }
  try{await assert.rejects(()=>shop.api.call(intakePath,'POST',body,'unified-stock-lost-01'))}
  finally{global.uni.request=request}
  assert.ok(originalID);assert.equal(observedKey,'unified-stock-lost-01')
  const firstStaff=storage.get('newpet:staff:token')
  await shop.leaveWorkbench()
  assert.equal(global.lastFixtureRoute,'/pages/index/index')
  assert.ok(storage.get('newpet:customer:token'));assert.equal(storage.has('newpet:staff:token'),false)
  const cold=(await mount('customer',{},'same')).page
  assert.equal(cold.context.value.platform_user_id,id)
  await cold.enterWorkbench()
  const resumed=(await mount('staff',{},'same')).page
  global.uni.request=async args=>{
    if(args.url.endsWith(intakePath)&&args.method==='POST')assert.equal(args.header['Idempotency-Key'],observedKey)
    return request(args)
  }
  try{
    const receipt=await resumed.api.call(intakePath,'POST',body,'new-screen-fresh-key-02')
    assert.equal(receipt.stock_intake_id,originalID)
    const original=await resumed.api.call(intakePath+'/'+originalID);assert.equal(original.stock_intake_id,originalID)
  }finally{global.uni.request=request}
  const secondStaff=storage.get('newpet:staff:token')
  const normal=(await mount('customer',{},'same')).page
  assert.equal(normal.context.value.platform_user_id,id);assert.equal(storage.has('newpet:staff:token'),false)
  for(const t of [old,firstStaff,secondStaff]){
    const r=await fetch(endpoint.href+'/auth/session',{headers:{Authorization:'Bearer '+t}})
    assert.equal(r.status,401);assert.equal((await r.json()).code,'SESSION_REVOKED')
  }
  const foreign='zz/../../'
  global.lastFixtureRoute=''
  await mount('customer',{invite_token:foreign},'same')
  assert.equal(global.lastFixtureRoute,'')
  console.log('PASS one-device real Vue + live HTTP: guest browse, no workbench for ordinary customer, owner switch, stale response discarded, role return and cold launch, all spent credentials rejected, invalid link ignored.')
}
run().catch(e=>{console.error(e);process.exitCode=1})
