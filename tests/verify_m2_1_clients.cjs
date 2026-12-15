const assert = require('node:assert/strict')
const { mount } = require('./verify_k2_clients.cjs')

async function run(){
  require('node:child_process').execFileSync(process.execPath,[require.resolve('./verify_confirmation_scope.cjs')],{stdio:'inherit'})
  const staff = (await mount('staff')).page
  await staff.login()
  await staff.manage.run(staff.manage.loadHours)
  assert.ok(staff.manage.hours.value.store_business_hours.length)
  await staff.manage.run(staff.manage.loadItems)
  assert.ok(staff.manage.items.value.length)
  staff.manage.query.value='附近的小猫'
  await staff.manage.run(staff.manage.findCustomers)
  assert.equal(staff.manage.customers.value[0].customer_name,'本地熟客')
  await staff.manage.run(()=>staff.manage.openCustomer(staff.manage.customers.value[0].customer_id))
  assert.equal(staff.manage.customer.value.pets[0].pet_name,'附近的小猫')
  await staff.manage.run(staff.manage.loadTeam)
  assert.ok(staff.manage.team.value.length>0)
  staff.manage.newName.value='门店老板'
  await staff.manage.run(staff.manage.rename)
  assert.equal(staff.manage.error.value,'')
  assert.equal(staff.context.value.staff_context.staff_display_name,'门店老板')

  const customer = (await mount('customer')).page
  await customer.login()
  assert.ok(customer.openHours.value.store_business_hours.length)
  await customer.loadOwnAppointments()
  assert.ok(customer.ownAppointments.value.length)
  customer.editPet(customer.pets.value[0])
  customer.petName.value='改过昵称的宠物'
  await customer.savePet()
  assert.equal(customer.error.value,'')
  const pet=customer.pets.value[0]
  assert.equal(pet.pet_name,'改过昵称的宠物')
  customer.selected.value=[pet.pet_id]; customer.choices.value[pet.pet_id]='910001'
  customer.day.value=new Date(Date.now()+4*86400000).toISOString().slice(0,10)
  customer.time.value='11:17'
  await customer.submit()
  assert.equal(customer.error.value,'')
  const id=customer.appointment.value.appointment_id
  await staff.open(id)
  assert.equal(staff.detail.value.items[0].pet_name,'改过昵称的宠物')
  assert.notEqual(staff.detail.value.items[0].pet_id,pet.pet_id)
  staff.beginReschedule()
  staff.changeTime.value='12:10'
  await staff.appointmentAction('reschedule-proposals')
  assert.equal(staff.changeError.value,'')
  assert.equal(staff.detail.value.appointment_status,'awaiting_customer')
  await customer.readBack()
  assert.equal(customer.appointment.value.appointment_status,'awaiting_customer')
  await customer.appointmentAction('accept')
  assert.equal(customer.changeError.value,'')
  assert.equal(customer.appointment.value.appointment_status,'confirmed')
  await customer.appointmentAction('cancel')
  assert.equal(customer.appointment.value.appointment_status,'cancelled')
  await customer.signOut()
  assert.equal(customer.phase.value,'login')
  console.log('PASS actual M2.1 Vue flows: hours, staff list, customer/pet search, staff proposal, customer acceptance/cancel and logout')
}
run().catch(error=>{console.error(error);process.exitCode=1})
