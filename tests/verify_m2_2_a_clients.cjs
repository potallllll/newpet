// Link the actual quick-order form and the page's business, service, settlement and customer flows to the test server.
const assert = require('node:assert/strict')
const {mount, mountComponent, storage, calls} = require('./verify_k2_clients.cjs')

async function run() {
  const {page:staff} = await mount('staff')
  await staff.login()
  assert.ok(staff.context.value.staff_context)
  staff.selectStaffTab('quick')
  staff.toggleQuick('member')
  let opened
  const {setup:quick, unmount} = await mountComponent('staff','QuickServiceForm.vue',{
    api:staff.api,mode:'member',onCreated:order=>{opened=staff.openQuickOrder(order)}
  })
  await quick.loadCustomer('910001')
  quick.togglePet('910001')
  quick.chooseItem('910001', String(quick.options('910001').findIndex(item=>item.service_item_id==='910001')))
  quick.draft.value.pets['910001'].price='28.00'
  for (const part of quick.inspections('910001')) quick.chooseCheck('910001',part.key,part.tags,0)
  try {
    await quick.submit(false)
    if (quick.matches.value.length) await quick.submit(true)
    assert.ok(opened)
    await opened
    assert.equal(staff.service.value.service_internal_status,'in_progress')
    assert.equal(staff.settlement.value.final_receivable_amount,'28.00')
    assert.equal(staff.staffTab.value,'business')
    assert.equal([...storage.keys()].filter(key=>key.startsWith('newpet:quick:')).length,0)
  } finally { unmount() }

  const serviceId = staff.service.value.service_record_id
  const orderId = staff.service.value.order_id
  staff.abnormal.value=false
  staff.serviceSummary.value='双端联调小结'
  await staff.completeSelected()
  assert.equal(staff.service.value.service_internal_status,'completed')
  staff.newReceivable.value='25.00'
  await staff.cashier.change('receivable')
  assert.equal(staff.settlement.value.manual_adjustment_amount,'-3.00')
  assert.ok(calls.some(([method,path,role])=>method==='POST' && path.endsWith('/receivable') && role==='staff'))
  await staff.cashier.change('hold')
  assert.equal(staff.settlement.value.order_on_hold,true)
  await staff.business.select('holds')
  assert.ok(staff.holdRows.value.some(row=>row.order_id===orderId))
  staff.contactNote.value='门店线下已联系'
  await staff.cashier.change('hold-contact')
  await staff.cashier.change('release-hold')
  assert.equal(staff.settlement.value.order_on_hold,false)
  await staff.cashier.change('hold')
  staff.method.value=0
  staff.receivedAmount.value='25.00'
  await staff.cashier.record()
  assert.equal(staff.settlement.value.settlement_status,'paid')
  assert.equal(staff.settlement.value.order_on_hold,false)
  assert.ok(staff.settlement.value.order_hold_released_at)

  const {page:customer} = await mount('customer')
  await customer.login()
  await customer.loadBills()
  assert.ok(customer.billRows.value.some(order=>order.order_id===orderId))
  await customer.openBill('910001',orderId)
  assert.equal(customer.ownBill.value.order.paid_amount,'25.00')
  assert.deepEqual(customer.billServices.value,[serviceId])
  assert.deepEqual(Object.keys(customer.ownBill.value).sort(),['items','order','settlements'])
  await customer.readService('910001',customer.billServices.value[0])
  assert.equal(customer.ownResult.value.service_summary,'双端联调小结')
  assert.equal(customer.viewAckFailed.value,false)
  assert.ok(calls.some(([method,path,role])=>method==='POST' && path.endsWith('/'+serviceId+'/viewed') && role==='customer'))
  console.log('PASS M2.2-A Vue flows: quick order, checks, completion, adjust, hold/contact/release, collect, customer result and acknowledgement')
}

run().catch(error=>{console.error(error);process.exitCode=1})
