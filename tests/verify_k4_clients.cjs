const assert = require('node:assert/strict')
const {mount} = require('./verify_k2_clients.cjs')

async function run() {
  const customer = (await mount('customer')).page
  await customer.login()
  const pet = customer.pets.value[0]
  customer.selected.value = [pet.pet_id]
  customer.choices.value[pet.pet_id] = '910001'
  customer.day.value = new Date(Date.now()+3*86400000).toISOString().slice(0,10)
  customer.time.value = '11:17'
  await customer.submit()
  assert.equal(customer.error.value,'')
  const appt = customer.appointment.value.appointment_id

  const staff = (await mount('staff')).page
  await staff.login()
  await staff.open(appt)
  await staff.confirm()
  staff.beginVisitReview('arrive');staff.arrivalAttested.value=true
  await staff.convertVisit()
  for (const part of staff.parts) staff.work.choose(part.key,0)
  await staff.work.change(true)
  staff.abnormal.value = false
  await staff.work.change(false)
  assert.equal(staff.service.value.service_internal_status,'completed')
  const order = staff.service.value.order_id
  await customer.loadBills()
  assert.equal(customer.billRows.value.find(row=>row.order_id===order).paid_amount,'0.00')

  await staff.cashier.open(order)
  assert.equal(staff.payError.value,'')
  assert.equal(staff.settlement.value.settlement_status,'pending')
  await staff.cashier.record()
  assert.match(staff.payError.value,/请选择实际收款渠道/)
  staff.method.value = 1
  staff.receivedAmount.value = '70'
  await staff.cashier.record()
  assert.match(staff.payError.value,/与应收不一致/)
  assert.equal(staff.settlement.value.paid_amount,'0.00')
  staff.receivedAmount.value = '80'
  const real = global.uni.request
  let lost = 0
  global.uni.request = async options => {
    const res = await real(options)
    if(options.url.endsWith('/payments') && options.method==='POST' && res.statusCode===201){
      lost++
      throw new Error('local bridge dropped the response after commit')
    }
    return res
  }
  try { await staff.cashier.record() } finally { global.uni.request=real }
  assert.equal(lost,1)
  assert.equal(staff.settlement.value.paid_amount,'80.00')
  assert.equal(staff.payError.value,'')
  assert.equal(staff.bill.value.order.payment_status,'paid')
  const reopened=(await mount('staff')).page
  await reopened.open(appt)
  await reopened.cashier.open(reopened.service.value.order_id)
  assert.equal(reopened.settlement.value.settlement_status,'paid')

  const cold = (await mount('customer')).page
  await cold.loadBills()
  assert.equal(cold.billRows.value.find(row=>row.order_id===order).payment_status,'paid')
  await cold.openBill('910001',order)
  assert.equal(cold.ownBill.value.order.paid_amount,'80.00')
  await cold.readService('910001',cold.linkedServices.value[0])
  assert.equal(cold.ownResult.value.order_id,order)
  await cold.openBill(cold.resultStore.value,cold.ownResult.value.order_id)
  assert.deepEqual(Object.keys(cold.ownBill.value).sort(),['items','order','settlements'])
  assert.ok(!('order_amount_version' in cold.ownBill.value.settlements[0]))
  console.log('PASS actual Vue pages against live API: booking to paid original order, lost payment response recovered, both apps cold read back 80.00; order='+order)
}
run().catch(e=>{console.error(e);process.exitCode=1})
