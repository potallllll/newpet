// Link the actual quick-order form and the page's business, service, settlement and customer flows to the test server.
const assert = require('node:assert/strict')
const {mount, mountComponent, storage, calls} = require('./verify_k2_clients.cjs')

async function run() {
  const {page:staff} = await mount('staff')
  const login=global.uni.login
  global.uni.login=async ()=>({code:'local-join'})
  try{await staff.login()}finally{global.uni.login=login}
  assert.ok(staff.context.value.staff_context)
  staff.selectStaffTab('quick')
  staff.toggleQuick('member')
  let opened
  const {setup:quick, unmount} = await mountComponent('staff','QuickServiceForm.vue',{
    api:staff.api,mode:'member',onCreated:order=>{opened=staff.openQuickOrder(order)}
  })
  await quick.loadCustomer('910001')
  await require('vue').nextTick()
  assert.equal([...storage.keys()].some(name=>name.startsWith('newpet:quick:')),false,
    'unsubmitted input must not survive a cold start')
  quick.togglePet('910001')
  quick.chooseItem('910001', String(quick.options('910001').findIndex(item=>item.service_item_id==='910001')))
  assert.ok(!quick.selected.value.pets.find(pet=>pet.pet_id==='910001').pet_breed)
  quick.draft.value.pets['910001'].breed='不详'
  quick.draft.value.pets['910001'].price='50.00'
  for (const part of quick.inspections('910001')) quick.chooseCheck('910001',part.key,part.tags,0)
  try {
    const prior=global.uni.request
    const recover=()=>quick.submit(!!quick.matches.value.length)
    const marker=()=>[...storage].find(([name])=>name.startsWith('newpet:quick:'))?.[1]?.pending
    let original,firstKey
    try{
      global.uni.request=async r=>{
        const answer=await prior(r)
        if(r.url.endsWith('/staff/service-orders')){
          assert.equal(answer.statusCode,201)
          original=answer;firstKey=r.header['Idempotency-Key']
          throw Error('synthetic loss after quick order commit')
        }
        return answer
      }
      await assert.rejects(async()=>{
        await recover()
        if(quick.matches.value.length)await recover()
      },/未能确认|synthetic loss|网络连接失败/)
      assert.ok(original);assert.equal(marker()?.key,firstKey)
      assert.deepEqual(Object.keys([...storage].find(([name])=>name.startsWith('newpet:quick:'))[1]),['pending'])
      const src=original.data.data
      for(const answer of [{statusCode:409,data:{code:'STATE_CONFLICT'},header:{}},
                    ...[{items:[]},{customer_id:'2'},{service_record_ids:[]},
                       {order:{...src.order,store_id:'2'}},
                       {items:[{...src.items[0],item_original_unit_price:'49.99'}]}]
                      .map(fields=>({...original,data:{...original.data,data:{...src,...fields}}}))]){
        let tries=0
        global.uni.request=async r=>{
          assert.ok(r.url.endsWith('/staff/service-orders'))
          assert.equal(r.header['Idempotency-Key'],firstKey);tries++
          return answer
        }
        await assert.rejects(recover)
        assert.equal(tries,1);assert.equal(marker()?.key,firstKey)
        assert.equal(opened,undefined)
      }
      // A different draft cannot silently replace the unconfirmed original.
      quick.draft.value.pets['910001'].price='49.00'
      let sent
      global.uni.request=async r=>{if(r.url.endsWith('/staff/service-orders'))sent=r;return prior(r)}
      staff.closeQuick()
      assert.equal(marker()?.key,firstKey)
      const restarted=await mountComponent('staff','QuickServiceForm.vue',{
        api:staff.api,mode:'member',onCreated:order=>{opened=staff.openQuickOrder(order)}
      })
      try{
        assert.equal(restarted.setup.draft.value.customer,'')
        assert.equal(restarted.setup.pending.value.key,firstKey)
        await restarted.setup.submit(false)
      }finally{restarted.unmount()}
      assert.equal(sent.header['Idempotency-Key'],firstKey)
      assert.equal(sent.data.items[0].item_original_unit_price,'50.00')
    }finally{global.uni.request=prior}
    assert.ok(opened)
    await opened
    assert.equal(staff.service.value.service_internal_status,'in_progress')
    assert.equal(staff.settlement.value.final_receivable_amount,'50.00')
    const person=await staff.api.call('/staff/customers/910001')
    assert.equal(person.pets.find(pet=>pet.pet_id==='910001').pet_breed,'不详')
    assert.equal(staff.staffTab.value,'business')
    assert.equal([...storage.keys()].filter(key=>key.startsWith('newpet:quick:')).length,0)
  } finally { unmount() }

  const serviceId = staff.service.value.service_record_id
  const orderId = staff.service.value.order_id
  staff.openCashScreen('price');staff.newReceivable.value='45.00';staff.reviewCashAmount()
  await staff.cashier.change('receivable')
  assert.equal(staff.settlement.value.manual_adjustment_amount,'-5.00')
  assert.ok(calls.some(([method,path,role])=>method==='POST' && path.endsWith('/receivable') && role==='staff'))
  await staff.toggleCare()
  const care=staff.careItems.value.find(row=>row.service_item_name==='护理加项')
  assert.ok(care)
  staff.selectCare(staff.careItems.value.indexOf(care))
  assert.equal(staff.carePrice.value,'15.00')
  await staff.addCare()
  await staff.addCare()
  assert.equal(staff.settlement.value.original_receivable_amount,'65.00')
  assert.equal(staff.settlement.value.final_receivable_amount,'60.00')
  assert.equal(staff.settlement.value.manual_adjustment_amount,'-5.00')
  assert.equal(staff.bill.value.items.length,2)
  staff.abnormal.value=false
  staff.serviceSummary.value='双端联调小结'
  await staff.completeSelected()
  assert.equal(staff.service.value.service_internal_status,'completed')
  await staff.cashier.change('hold')
  assert.equal(staff.settlement.value.order_on_hold,true)
  await staff.serviceEdit('reopen')
  assert.match(staff.serviceError.value,/先解除挂单/)
  assert.equal(staff.service.value.service_internal_status,'completed')
  await staff.business.select('holds')
  assert.ok(staff.holdRows.value.some(row=>row.order_id===orderId))
  staff.contactNote.value='门店线下已联系'
  await staff.cashier.change('hold-contact')
  await staff.cashier.change('release-hold')
  assert.equal(staff.settlement.value.order_on_hold,false)
  await staff.cashier.change('hold')
  staff.method.value=0
  staff.receivedAmount.value='60.00'
  await staff.cashier.record()
  assert.equal(staff.settlement.value.settlement_status,'paid')
  assert.equal(staff.settlement.value.order_on_hold,false)
  assert.ok(staff.settlement.value.order_hold_released_at)

  const {page:customer} = await mount('customer')
  await customer.login()
  await customer.loadBills()
  assert.ok(customer.billRows.value.some(order=>order.order_id===orderId))
  await customer.openBill('910001',orderId)
  assert.equal(customer.ownBill.value.order.paid_amount,'60.00')
  assert.deepEqual(customer.billServices.value,[serviceId])
  assert.deepEqual(Object.keys(customer.ownBill.value).sort(),['items','order','settlements'])
  await customer.readService('910001',customer.billServices.value[0])
  assert.equal(customer.ownResult.value.service_summary,'双端联调小结')
  assert.equal(customer.viewAckFailed.value,false)
  assert.ok(calls.some(([method,path,role])=>method==='POST' && path.endsWith('/'+serviceId+'/viewed') && role==='customer'))
  const guest=await staff.api.call('/staff/customers','POST',{
    customer_name:'多宠联调顾客',customer_contact_wechat:'synthetic-m22-ui'
  },'m22a-ui-multi-customer')
  const pets=[]
  for(const name of ['先完成','继续服务']){
    pets.push(await staff.api.call('/staff/customers/'+guest.customer_id+'/pets','POST',{
      pet_name:name,pet_type:'dog',pet_breed:'不详'
    },'m22a-ui-multi-pet-'+pets.length))
  }
  const check={check_kind:'wash_groom'}
  for(const part of ['skin','ears','eyes','mouth','nails','coat']) check[part]={result:'no_obvious_issue'}
  const order=await staff.api.call('/staff/service-orders','POST',{
    customer_id:guest.customer_id,entry_kind:'temporary',
    items:pets.map(pet=>({pet_id:pet.pet_id,service_item_id:'910001',item_original_unit_price:'50.00',
      pre_service_check_items:check}))
  },'m22a-ui-multi-order')
  const [first,second]=order.service_record_ids
  await staff.openQuickOrder(order)
  await staff.selectService(first)
  await staff.toggleCare()
  staff.selectCare(staff.careItems.value.findIndex(row=>row.service_item_id===care.service_item_id))
  staff.serviceReason.value='第一只宠物的原因'
  assert.equal(staff.carePrice.value,'15.00')
  const request=global.uni.request
  let release
  const slowed=new Promise(resolve=>{release=resolve})
  global.uni.request=async options=>{
    if(options.method==='GET' && options.url.endsWith('/staff/service-records/'+second))await slowed
    return request(options)
  }
  try{
    const switching=staff.selectService(second)
    assert.equal(staff.showCare.value,false)
    assert.equal(staff.careProject.value,'')
    assert.equal(staff.serviceReason.value,'')
    await staff.addCare()
    release()
    await switching
  }finally{release();global.uni.request=request}
  assert.equal(staff.service.value.service_record_id,second)
  await staff.addCare()
  assert.equal(staff.bill.value.items.length,2)
  assert.equal(staff.settlement.value.final_receivable_amount,'100.00')
  await staff.toggleCare()
  staff.selectCare(staff.careItems.value.findIndex(row=>row.service_item_id===care.service_item_id))
  await staff.addCare()
  assert.equal(staff.bill.value.items.filter(item=>item.service_item_id===care.service_item_id).length,1)
  assert.equal(staff.bill.value.items.find(item=>item.service_item_id===care.service_item_id).pet_id,pets[1].pet_id)
  assert.equal(staff.settlement.value.final_receivable_amount,'115.00')
  await staff.selectService(first)
  staff.abnormal.value=false
  await staff.completeSelected()
  await staff.business.select('pending_settlement')
  assert.ok(staff.businessServices.value.some(row=>row.service_record_id===first))
  assert.ok(!staff.businessServices.value.some(row=>row.service_record_id===second))
  assert.equal(staff.dueForPayment.value,false)
  await staff.business.select('in_progress')
  assert.ok(staff.businessServices.value.some(row=>row.service_record_id===second))
  await staff.selectService(second)
  staff.abnormal.value=false
  await staff.completeSelected()
  assert.equal(staff.dueForPayment.value,true)
  console.log('PASS M2.2-A Vue flows: breed completion, same-page amount and care, delayed pet switch, multi-pet settlement, hold warning, customer receipt and acknowledgement')
}

run().catch(error=>{console.error(error);process.exitCode=1})
