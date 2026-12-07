// Real index.vue setup, both clients, real local API. No mock business responses, dummy payment, or fake store context.
const assert = require('node:assert/strict')
const {mount,calls} = require('./verify_k2_clients.cjs')
const day = n => new Date(Date.now() + 8*3600000 + n*86400000).toISOString().slice(0,10)
const wall = (n,clock) => day(n)+' '+clock
const ids = (rows,k) => rows.map(r=>r[k])
async function eventually(read, predicate, label) {
  const end=Date.now()+18000
  for(;;){
    const x=await read()
    if(predicate(x)) return x
    if(Date.now()>=end) throw Error(label)
    await new Promise(r=>setTimeout(r,250))
  }
}
async function run(){
  if(process.env.M22B_SINGLE_ONLY==='1'){ console.log('Single-pet HTTP/DB first pass only; Vue gate is separate.');return }

  const {page:c}=await mount('customer')
  await c.login()
  assert.equal(c.phase.value,'ready',c.error.value)
  c.petName.value='Vue 联调乙';c.breed.value='短毛';c.petType.value='cat'
  await c.savePet()
  const second=c.pets.value.find(p=>p.pet_name==='Vue 联调乙')
  assert.ok(second,c.error.value)
  c.kind.value='boarding';c.day.value=day(4);c.time.value='11:13'
  c.endDay.value=day(6);c.endTime.value='12:16'
  c.selected.value=['910001',second.pet_id]
  await c.submit()
  assert.equal(c.error.value,'')
  const appt=c.appointment.value
  assert.equal(appt.appointment_type,'boarding');assert.equal(appt.appointment_status,'pending')

  const {page:s}=await mount('staff')
  await s.login();assert.equal(s.phase.value,'ready',s.error.value)
  await s.open(appt.appointment_id);await s.confirm()
  assert.equal(s.detail.value.appointment_status,'confirmed',s.error.value)
  const flow=s.boarding
  flow.prepareVisit(s.detail.value)
  assert.equal(flow.admission.value.pets.length,2)
  const ba=flow.admission.value.pets.find(p=>p.petId==='910001')
  const bb=flow.admission.value.pets.find(p=>p.petId!==ba.petId)
  // No implied admission from a booking or from opening the form; blank per-pet inspection must not POST.
  let n=calls.length
  await flow.admit()
  assert.ok(flow.error.value)
  assert.ok(!calls.slice(n).some(([,p])=>p.endsWith('/convert')||p.endsWith('/staff/boarding-orders')))
  for(const [p,rate,inTime] of [[ba,'40.00','02:00:00'],[bb,'27.00','03:00:00']]){
    p.rate=rate;p.check='no_obvious_issue';p.accepted=true;p.checkIn=wall(-3,inTime);p.expected=wall(-1,'12:00:00')
  }
  ba.belongings=['food','leash']
  await flow.admit()
  assert.ok(flow.row.value,flow.error.value)
  const oid=flow.row.value.order_id
  assert.ok(calls.some(([m,p,r])=>m==='POST'&&r==='staff'&&p.endsWith('/appointments/'+appt.appointment_id+'/convert')))
  const sa=flow.siblings.value.find(r=>r.pet_id===ba.petId).boarding_id
  const sb=flow.siblings.value.find(r=>r.pet_id===bb.petId).boarding_id
  assert.notEqual(sa,sb)
  await flow.open(sa)
  assert.deepEqual(flow.row.value.boarding_belongings,['food','leash'])
  flow.rate.value='42.00';await flow.setRate()
  assert.equal(flow.row.value.item_original_unit_price,'42.00',flow.error.value)
  assert.ok(calls.some(([m,p,r])=>m==='POST'&&r==='staff'&&p.endsWith('/'+sa+'/daily-rate')))
  // Private care is the default. Explicitly public care remains visible with no notification or pictures requested.
  flow.beginCare()
  assert.equal(flow.care.value.visibility,'store_internal')
  Object.assign(flow.care.value,{type:'other',content:'仅内部：Vue',at:wall(-3,'02:10:00'),notify:true,abnormal:true})
  await flow.saveCare()
  const internal=flow.row.value.care_timeline.find(v=>v.boarding_event_visibility==='store_internal')
  assert.equal(internal.notify_customer,true)
  assert.equal(internal.boarding_abnormal_handling_status,'pending')
  flow.beginCare(internal)
  assert.equal(flow.care.value.abnormal,true)
  flow.care.value.handled=true;flow.care.value.outcome='店员已核对'
  await flow.saveCare()
  assert.equal(flow.row.value.care_timeline[0].boarding_abnormal_handling_result,'店员已核对')
  flow.beginCare()
  flow.care.value.type='feeding';flow.care.value.content='早餐';flow.care.value.visibility='customer_visible'
  flow.care.value.at=wall(-3,'02:15:00')
  await flow.saveCare()
  assert.equal(flow.row.value.care_timeline.length,2,flow.error.value)
  const visible=flow.row.value.care_timeline.find(v=>v.boarding_event_visibility==='customer_visible')
  flow.beginCare(visible);flow.care.value.content='已进食';await flow.saveCare()
  assert.equal(flow.row.value.care_timeline.length,2)
  await c.boarding.list();await c.boarding.open(sa)
  assert.equal(c.boarding.row.value.boarding_status,'boarding',c.boarding.error.value)
  assert.deepEqual(c.boarding.row.value.care_timeline.map(e=>e.boarding_event_content),['已进食'])

  // Select only A. A 02:00→03:00 is one night; B stays, remains billable, and isn't in A's receipt.
  flow.beginCheckout()
  assert.ok(flow.checkout.value.items.every(p=>!p.selected))
  n=calls.length;await flow.submitCheckout()
  assert.ok(flow.error.value)
  assert.ok(!calls.slice(n).some(([,p])=>p.endsWith('/boarding-checkouts')))
  const a=flow.checkout.value.items.find(p=>p.id===sa)
  a.selected=true;a.checkOut=wall(-3,'03:00:00')
  assert.match(flow.estimate(a),/1 晚.*42\.00/)
  await flow.submitCheckout()
  assert.ok(s.settlement.value,flow.error.value || s.payError.value)
  const first=s.settlement.value.settlement_id
  assert.deepEqual(s.settlement.value.boarding_ids,[sa]);assert.equal(s.settlement.value.final_receivable_amount,'42.00')
  assert.equal(s.settlement.value.settlement_status,'pending');assert.equal(s.settlement.value.order_on_hold,false)
  await flow.list('pending_settlement');assert.ok(ids(flow.rows.value,'boarding_id').includes(sa))
  await flow.list('in_store');assert.ok(!ids(flow.rows.value,'boarding_id').includes(sa));assert.ok(ids(flow.rows.value,'boarding_id').includes(sb))
  await c.boarding.open(sa);assert.equal(c.boarding.row.value.boarding_status,'pending_settlement')
  await c.boarding.open(sb);assert.equal(c.boarding.row.value.boarding_status,'boarding')
  // Re-open the original batch and correct a time. Never infer the first settlement in a multi-batch order.
  await flow.open(sa);flow.beginCheckout(first)
  assert.deepEqual(ids(flow.checkout.value.items,'id'),[sa])
  flow.checkout.value.items[0].checkOut=wall(-2,'03:00:00')
  await flow.submitCheckout()
  assert.equal(s.settlement.value.settlement_id,first);assert.equal(s.settlement.value.final_receivable_amount,'84.00')
  assert.ok(calls.some(([m,p,r])=>m==='POST'&&r==='staff'&&p.endsWith('/'+first+'/boarding-times')))
  await s.cashier.change('hold');assert.equal(s.settlement.value.order_on_hold,true,s.payError.value)
  s.method.value=0;s.receivedAmount.value='84.00';await s.cashier.record()
  assert.equal(s.settlement.value.settlement_status,'paid',s.payError.value)
  assert.equal(s.settlement.value.order_on_hold,false);assert.ok(s.settlement.value.order_hold_released_at)
  await c.boarding.open(sa);assert.equal(c.boarding.row.value.boarding_status,'completed')
  await c.boarding.open(sb);assert.equal(c.boarding.row.value.boarding_status,'boarding')

  await flow.open(sb);flow.beginCheckout()
  const b=flow.checkout.value.items[0]
  assert.equal(b.id,sb);b.selected=true;b.checkOut=wall(-3,'10:00:00')
  assert.match(flow.estimate(b),/0 晚.*0\.00/) // 03:00 check-in excludes that cutoff.
  b.checkOut=wall(-2,'03:00:00')
  await flow.submitCheckout()
  const secondBatch=s.settlement.value.settlement_id;assert.notEqual(secondBatch,first)
  assert.equal(s.settlement.value.final_receivable_amount,'27.00')
  s.method.value=0;s.receivedAmount.value='27.00';await s.cashier.record()
  assert.equal(s.settlement.value.settlement_status,'paid',s.payError.value)
  await c.boarding.open(sb);assert.equal(c.boarding.row.value.boarding_status,'completed')
  await c.openBill('910001',oid)
  assert.equal(c.ownBill.value.order.paid_amount,'111.00',c.error.value)
  assert.deepEqual(ids(c.ownBill.value.settlements,'settlement_id').sort(),[first,secondBatch].sort())
  await s.cashier.open(oid,first);assert.deepEqual(s.settlement.value.boarding_ids,[sa])
  assert.equal(s.settlement.value.final_receivable_amount,'84.00')

  // Both applications execute the real inbox page loaders. Only use an explicit customer store selector if the
  // frozen/approved API actually declares one; a local-only filter is not proof of server-side access control.
  const spec=require('../contracts/openapi.batch-a.json')
  const selector=(spec.paths['/messages'].get.parameters||[]).some(p=>(p.name || spec.components.parameters[p.$ref?.split('/').pop()]?.name)==='store_id')
  const staffRows=await eventually(async()=>{await s.inbox.list();return s.inbox.rows.value},
    rows=>rows.some(m=>m.message_type==='staff.appointment.create'),'no appointment notice in staff Vue inbox')
  assert.equal(s.inbox.error.value,'')
  const staffMessage=staffRows.find(m=>m.message_type==='staff.appointment.create')
  assert.equal(staffMessage.jump_target.appointment_id,appt.appointment_id)
  await s.inbox.open(staffMessage);assert.equal(s.inbox.error.value,'')
  if(selector){
    const rows=await eventually(async()=>{await c.inbox.list();return c.inbox.rows.value},
      rows=>rows.some(m=>m.jump_target?.kind==='boarding'&&m.jump_target.boarding_id===sa),'no authorized boarding notice in customer Vue inbox')
    const msg=rows.find(m=>m.jump_target?.kind==='boarding'&&m.jump_target.boarding_id===sa)
    await c.inbox.open(msg);assert.equal(c.inbox.error.value,'')
    await c.inbox.list()
    assert.ok(c.inbox.rows.value.find(x=>x.message_id===msg.message_id)?.read_status)
    assert.ok(calls.some(([m,p,r])=>m==='POST'&&r==='customer'&&p.endsWith('/messages/'+msg.message_id+'/read')))
  } else {
    await c.inbox.list()
    assert.equal(c.inbox.error.value,'')
    assert.ok(!c.inbox.rows.value.some(m=>m.jump_target?.store_id==='910001'),'Do not expose store messages without a selected store')
    console.log('LIMIT customer inbox: frozen API supplies no store selector; store-message open/read not counted as passed.')
  }
  console.log('PASS two compiled Vue setup flows on the live API: original appointment, admissions, rate edit, privacy, selective checkout, correction, return to batch, collection, customer history and inbox access boundary.')
}
run().catch(e=>{console.error(e);process.exitCode=1})
