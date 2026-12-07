// Exercise the actual staff and customer page setup functions against the live API.
const assert=require('node:assert/strict')
const {mount,calls}=require('./verify_k2_clients.cjs')

function chinaDay(offset){
  return new Date(Date.now()+8*3600000+offset*86400000).toISOString().slice(0,10)
}

async function run(){
  const {page:customer}=await mount('customer')
  await customer.login()
  assert.equal(customer.phase.value,'ready')
  const pet=customer.pets.value.find(row=>row.pet_id==='910001')
  assert.ok(pet)
  customer.kind.value='boarding'
  customer.selected.value=[pet.pet_id]
  customer.day.value=chinaDay(8)
  customer.time.value='10:17'
  customer.endDay.value=chinaDay(9)
  customer.endTime.value='11:00'
  await customer.submit()
  assert.equal(customer.error.value,'')
  assert.equal(customer.appointment.value.appointment_type,'boarding')
  const appointment=customer.appointment.value.appointment_id
  const {page:staff}=await mount('staff')
  await staff.login()
  await staff.open(appointment)
  await staff.confirm()
  assert.equal(staff.detail.value.appointment_status,'confirmed')
  staff.boarding.startForm(staff.detail.value)
  const row=staff.boardingIntake.value[0]
  assert.equal(row.pet,'910001')
  row.inAt=chinaDay(-2)+'T02:30:00.000'
  row.price='30.00';row.check=0;row.accept=true;row.items=['food','bowl']
  await staff.submitBoardingIntake()
  assert.equal(staff.boardingError.value,'')
  const opened=staff.boardingStay.value
  assert.equal(opened.boarding_status,'in_store')
  assert.deepEqual(opened.boarding_belongings,['food','bowl'])
  await customer.loadBoardings()
  assert.ok(customer.boardingRows.value.some(item=>item.boarding_id===opened.boarding_id))
  staff.boarding.editCare()
  Object.assign(staff.boardingCare.value,{type:3,when:chinaDay(-2)+'T02:40:00',content:'联调观察',notify:true,abnormal:true})
  await staff.boarding.run(staff.boarding.saveCare)
  assert.equal(staff.boardingError.value,'')
  assert.equal(staff.boardingStay.value.care_timeline[0].boarding_abnormal_handling_status,'pending')
  await staff.boarding.run(()=>staff.boarding.prepareCheckout())
  assert.equal(staff.boardingLines.value.length,1)
  const line=staff.boardingLines.value[0]
  line.outAt=chinaDay(-2)+'T03:00:00.000'
  assert.equal(staff.boarding.preview(line),'1 晚，¥30.00')
  await staff.boarding.run(staff.boarding.checkout)
  assert.equal(staff.boardingError.value,'')
  assert.equal(staff.boardingStay.value.boarding_status,'checked_out')
  assert.equal(staff.settlement.value.final_receivable_amount,'30.00')
  assert.equal(staff.dueForPayment.value,true)
  await customer.readBoarding(opened.boarding_id)
  assert.equal(customer.ownBoarding.value.boarding_status,'pending_settlement')
  assert.equal(customer.ownBoarding.value.care_timeline[0].boarding_event_content,'联调观察')
  staff.method.value=0
  await staff.recordPayment()
  assert.equal(staff.settlement.value.settlement_status,'paid')
  await customer.readBoarding(opened.boarding_id)
  assert.equal(customer.ownBoarding.value.boarding_status,'completed')
  await customer.openBill('910001',opened.order_id)
  assert.equal(customer.ownBill.value.order.paid_amount,'30.00')
  let notification
  for(let i=0;i<30;i++){
    await customer.inbox.load()
    notification=customer.inboxRows.value.find(message=>message.message_type==='boarding.care'
      && message.jump_target?.boarding_id===opened.boarding_id)
    if(notification)break
    await new Promise(resolve=>setTimeout(resolve,200))
  }
  assert.ok(notification)
  await customer.inbox.open(notification)
  assert.equal(customer.inboxSelected.value.read_status,true)
  await customer.jumpCustomerMessage(customer.inboxSelected.value.jump_target)
  assert.equal(customer.ownBoarding.value.boarding_id,opened.boarding_id)
  await staff.boarding.open(opened.boarding_id)
  assert.equal(staff.boardingStay.value.care_timeline[0].boarding_abnormal_handling_status,'pending')
  await staff.inbox.load()
  const staffNotice=staff.inboxRows.value.find(item=>item.jump_target?.appointment_id===appointment)
  assert.ok(staffNotice)
  await staff.inbox.open(staffNotice)
  assert.equal(staff.inboxSelected.value.read_status,true)
  assert.ok(calls.some(([method,path,role])=>method==='POST' && path.endsWith('/boarding-checkouts') && role==='staff'))
  assert.ok(calls.some(([method,path,role])=>method==='POST' && path.endsWith('/read') && role==='customer'))
  console.log('PASS M2.2-B actual Vue: customer booking, staff admission, care, original batch payment, both inboxes and customer readback')
}
run().catch(e=>{console.error(e);process.exitCode=1})
