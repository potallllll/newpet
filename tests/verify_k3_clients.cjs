const assert=require('node:assert/strict')
const {mount}=require('./verify_k2_clients.cjs')

async function run(){
  const {page:customer}=await mount('customer')
  await customer.login()
  const pet=customer.pets.value[0]
  customer.selected.value=[pet.pet_id]; customer.choices.value[pet.pet_id]='910001'
  customer.day.value=new Date(Date.now()+3*86400000).toISOString().slice(0,10)
  customer.time.value='11:17'
  await customer.submit()
  assert.equal(customer.error.value,'')
  const appt=customer.appointment.value.appointment_id
  const {page:staff}=await mount('staff')
  await staff.login()
  await staff.open(appt); await staff.confirm()
  assert.equal(staff.detail.value.appointment_status,'confirmed')
  const oldStorage=global.uni.setStorageSync
  let prevented=true,convertRequests=0
  const real=global.uni.request
  try{
    global.uni.setStorageSync=(name,value)=>{
      if(name.startsWith('newpet:k3:') && prevented)throw Error('store unavailable')
      return oldStorage(name,value)
    }
    global.uni.request=async r=>{if(r.url.endsWith('/convert'))convertRequests++;return real(r)}
    await staff.convertVisit();assert.equal(convertRequests,0,'no conversion without a scoped arrival review')
    staff.beginVisitReview('arrive');await staff.convertVisit();assert.equal(convertRequests,0,'opening alone is not arrival')
    staff.arrivalAttested.value=true
    try{await staff.convertVisit()}catch{}
    assert.equal(convertRequests,0)
    assert.equal(staff.serviceBusy.value,false,'a failed local receipt must not lock the convert button')
    assert.ok(staff.serviceError.value)
    prevented=false
    staff.beginVisitReview('arrive');staff.arrivalAttested.value=true
    await staff.convertVisit();assert.equal(staff.serviceError.value,'')
    assert.equal(convertRequests,1)
  }finally{global.uni.setStorageSync=oldStorage;global.uni.request=real}
  const id=staff.service.value.service_record_id
  // Re-enter the not-yet-started service from the original order before starting work.
  // The list summary contains pet IDs but intentionally omits the customer ID.
  const originalOrder=await staff.api.call('/staff/orders/'+staff.service.value.order_id)
  const summary=(await staff.api.all('/staff/appointments?view=confirmed')).find(x=>x.appointment_id===appt)
  assert.ok(summary && !('customer_id' in summary))
  staff.selectStaffTab('business')
  await staff.openBusinessOrder(originalOrder,id)
  assert.equal(staff.detail.value?.appointment_id,appt,staff.serviceError.value)
  assert.equal(staff.service.value.service_record_id,id)
  await staff.startSelected()
  assert.match(staff.serviceError.value,/六项/)
  for(const part of staff.parts)staff.work.choose(part.key,0)
  await staff.work.change(true);assert.equal(staff.serviceError.value,'')
  assert.equal(staff.service.value.service_internal_status,'in_progress')
  const restored=(await mount('staff')).page
  await restored.open(appt);assert.equal(restored.service.value.service_record_id,id)
  restored.abnormal.value=false;restored.serviceSummary.value='K3 页面复检完成'
  global.uni.chooseImage=async()=>({tempFilePaths:['local-test-image']})
  global.uni.getFileSystemManager=()=>({readFile:({success})=>success({data:Uint8Array.from([255,216,255]).buffer})})
  await restored.work.choosePhoto('full_body','before')
  assert.ok(restored.photoDrafts.value[id]['full_body:before'])
  await restored.refresh()
  assert.ok(restored.photoDrafts.value[id]['full_body:before'])
  await restored.work.change(false)
  assert.ok(restored.serviceError.value.includes('上传校验'))
  assert.equal(restored.service.value.service_internal_status,'in_progress')
  restored.work.removePhoto('full_body','before')
  await restored.work.change(false);assert.equal(restored.serviceError.value,'')
  assert.equal(restored.service.value.service_internal_status,'completed')
  assert.equal(restored.service.value.media.length,0)
  const cold=(await mount('customer')).page
  assert.deepEqual(cold.linkedServices.value,[id]);await cold.readService(cold.appointment.value.store_id,cold.linkedServices.value[0])
  assert.equal(cold.error.value,'')
  assert.equal(cold.ownResult.value.service_summary,'K3 页面复检完成')
  assert.equal(cold.ownResult.value.service_result_version,'1')
  assert.ok(!('pre_service_check_items' in cold.ownResult.value))
  const target=(await mount('customer',{store_id:'910001',service_record_id:id})).page
  assert.equal(target.ownResult.value.service_record_id,id)
  console.log('PASS actual Vue pages: customer booking, staff confirmation/conversion, six checks, staff reopen, zero-photo completion and customer cold result')
}
run().catch(e=>{console.error(e);process.exitCode=1})
