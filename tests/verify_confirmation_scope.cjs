// Offline race tests against actual Vue setup functions. No token, network or real orders.
const assert=require('node:assert/strict')
const {ref,nextTick}=require('vue')
if(!process.argv[2])process.argv[2]='http://127.0.0.1:19027/api/v1'
const {mount,mountComponent}=require('./verify_k2_clients.cjs')
global.fetch=async()=>{throw new Error('Unexpected network')}
function pending(){
  let resume
  const wait=new Promise(resolve=>{resume=resolve})
  return {wait,resume}
}
let passed=0
async function run(name,test){
  try{await test();passed++}
  catch(e){console.error(name,e);process.exitCode=1}
}
async function staff(){
  const {page:s}=await mount('staff')
  s.context.value={platform_user_id:'1',entry_mode:'staff',staff_context:{store_id:'41',staff_id:'10',role_key:'merchant_owner'}}
  s.phase.value='ready';await nextTick()
  const writes=[],reads=[],row=id=>({store_id:'41',appointment_id:id,appointment_version:'1',appointment_type:'wash',items:[]})
  s.api.call=async(path,verb)=>{if(verb==='POST')writes.push(path);return {}}
  s.api.all=async()=>[]
  s.api.detailWithServices=async path=>{reads.push(path);return {data:row(path.split('/').pop()),ids:[]}}
  await run('reviewed price is bound to exact store, order, batch, version, input and reason',async()=>{
    const changed=[],orig=s.ordinaryCash.change; s.ordinaryCash.change=async a=>{changed.push(a)}
    const bill=(id,batch,version)=>{
      s.bill.value={order:{order_id:id,store_id:'41',order_type:'wash_groom',customer_visible_status:'pending_settlement'},items:[],settlements:[],service_record_ids:[],boarding_ids:[]}
      s.settlement.value={order_id:id,settlement_id:batch,order_amount_version:version,settlement_status:'pending',order_on_hold:false,coupon_instance_id:null,paid_amount:'0.00',original_receivable_amount:'80.00',final_receivable_amount:'80.00'}
    }
    const prepare=()=>{s.openCashScreen('price');s.newReceivable.value='63.25';s.settlementReason.value='当面核对';s.reviewCashAmount()}
    try{
      bill('80','90','1');await s.cashier.change('receivable');assert.deepEqual(changed,[])
      prepare();s.newReceivable.value='65.25';s.newReceivable.value='63.25';await s.cashier.change('receivable');assert.deepEqual(changed,[])
      prepare();s.settlementReason.value='另一说明';await s.cashier.change('receivable');assert.deepEqual(changed,[])
      prepare();bill('81','91','1');await s.cashier.change('receivable');assert.deepEqual(changed,[])
      prepare();bill('81','91','2');await s.cashier.change('receivable');assert.deepEqual(changed,[])
      prepare();s.backCashScreen();await s.cashier.change('receivable');assert.deepEqual(changed,[])
      prepare();await s.cashier.change('receivable');assert.deepEqual(changed,['receivable'])
    }finally{s.ordinaryCash.change=orig;s.cashActive.value=false;s.cashier.reset()}
  })
  await run('arrival acknowledgment is specific to selected appointment and version, not a flag carried forward',async()=>{
    const a=id=>({...row(id),appointment_status:'confirmed',confirmed_start_at:new Date(Date.now()-1000).toISOString()})
    const original=s.work.convert, converted=[]
    s.work.convert=async v=>{converted.push(v.appointment_id)}
    try{
      s.detail.value=a('51');await s.convertVisit();assert.deepEqual(converted,[])
      s.beginVisitReview('arrive');await s.convertVisit();assert.deepEqual(converted,[])
      s.arrivalAttested.value=true;s.detail.value=a('52');await s.convertVisit();assert.deepEqual(converted,[])
      s.beginVisitReview('arrive');s.arrivalAttested.value=true;s.leaveStaffVisit();await s.convertVisit();assert.deepEqual(converted,[])
      s.beginVisitReview('arrive');s.arrivalAttested.value=true;await s.convertVisit();assert.deepEqual(converted,['52'])
    }finally{s.work.convert=original;s.clearVisitReview()}
  })
  await run('interruption confirmation cannot move to another pet or submit a changed explanation',async()=>{
    const prior=global.uni.showModal,edit=s.work.edit,accepted=[]
    s.work.edit=async(...args)=>{accepted.push(args);return false}
    const service=id=>({service_record_id:id,order_id:'70',pet_id:id==='51'?'91':'92',service_record_version:'1',service_internal_status:'in_progress',service_type:'wash'})
    try{
      s.service.value=service('51');s.beginStop(s.service.value);let modal=pending();global.uni.showModal=()=>modal.wait;const stale=s.confirmStop();await nextTick()
      s.service.value=service('52');s.beginStop(s.service.value);const current=pending();global.uni.showModal=()=>current.wait;const hold=s.confirmStop();await nextTick()
      modal.resume({confirm:true});await stale;assert.deepEqual(accepted,[]);assert.equal(s.stopConfirming.value,true,'old prompt cannot release a newer pending confirmation')
      s.serviceReason.value='changed after prompt';current.resume({confirm:true});await hold;assert.deepEqual(accepted,[])
      s.beginStop(s.service.value);global.uni.showModal=async()=>({confirm:true});await s.confirmStop();assert.deepEqual(accepted,[['interrupt',{audit_reason:null}]])
    }finally{s.work.edit=edit;global.uni.showModal=prior;s.clearStopDraft();s.service.value=null}
  })
  for(const action of ['cancel','mark-no-show']){
    await run(action+' modal from A cannot act on B',async()=>{
      writes.length=0;s.detail.value=row('51')
      const modal=pending();global.uni.showModal=()=>modal.wait
      const late=s.confirmAppointmentAction(action,'确认？')
      s.detail.value=row('52')
      modal.resume({confirm:true});await late
      assert.deepEqual(writes,[]);assert.equal(s.detail.value.appointment_id,'52')
    })
  }
  for(const action of ['confirm','reject']){
    for(const fails of [false,true]){
      await run(action+' late '+(fails?'failure':'success')+' on A cannot reopen it over B',async()=>{
        reads.length=0;s.detail.value=row('51')
        const api=s.api.call,gate=pending()
        s.api.call=async(path,verb,...args)=>{
          if(verb==='POST'){await gate.wait;if(fails)throw new Error('Old A failed')}
          return api(path,verb,...args)
        }
        try{
          const late=action==='confirm'?s.confirm():s.appointmentAction(action)
          s.detail.value=row('52');s.error.value='new B';s.changeError.value='new B'
          gate.resume();await late
          assert.deepEqual(reads,[]);assert.equal(s.detail.value.appointment_id,'52')
          assert.equal(s.error.value,'new B');assert.equal(s.changeError.value,'new B')
        }finally{s.api.call=api}
      })
    }
  }
  await run('a stale service resumption cannot use a newer record version',async()=>{
    const id='13',original={service_record_id:id,order_id:'14',service_record_version:'1'}
    s.service.value=original
    const modal=pending(),sent=[];global.uni.showModal=()=>modal.wait
    const oldEdit=s.work.edit
    s.work.edit=async(action)=>{sent.push([action,s.service.value.service_record_version]);return false}
    try{
      const late=s.serviceEdit('reopen')
      s.service.value={...original,service_record_version:'2'}
      modal.resume({confirm:true});await late
      assert.deepEqual(sent,[])
      await s.serviceEdit('reopen')
      assert.deepEqual(sent,[['reopen','2']])
    }finally{s.work.edit=oldEdit}
  })
  await run('a stale roster dialog cannot remove a refreshed member',async()=>{
    const original={staff_id:'200',row_version:'1'}
    s.team.value=[original];s.panel.value='team'
    const modal=pending();global.uni.showModal=()=>modal.wait
    writes.length=0
    const late=s.removeEmployee(s.team.value[0])
    s.team.value=[{...original,row_version:'2'}]
    modal.resume({confirm:true});await late
    assert.deepEqual(writes,[])
    await s.removeEmployee(s.team.value[0])
    assert.deepEqual(writes,['/owner/staff/200/remove'])
  })
  await run('same appointment approved once',async()=>{
    writes.length=0;s.detail.value=row('51')
    global.uni.showModal=async()=>({confirm:true})
    await s.confirmAppointmentAction('cancel','确认？')
    assert.deepEqual(writes,['/staff/appointments/51/cancel'])
  })
}
async function inbox(role){
  for(const change of ['store','identity','roundtrip','hidden','unmount','none']){
    await run(role+' mark-all stays on the confirmed inbox: '+change,async()=>{
      const modal=pending(),calls=[],scope=ref(role+':1:41')
      const w={scope:()=>scope.value,visible:ref(true),busy:ref(false),count:async()=>{},markAll:async()=>{calls.push(scope.value)}}
      global.uni.showModal=()=>modal.wait
      const {setup,unmount}=await mountComponent(role,'../../components/MessageCenter.vue',{inbox:w})
      try{
        const late=setup.confirmAll()
        if(change==='store')scope.value=role+':1:42'
        if(change==='identity')scope.value=role+':2:41'
        if(change==='roundtrip'){scope.value=role+':2:41';scope.value=role+':1:41'}
        if(change==='hidden'){w.visible.value=false;w.visible.value=true}
        if(change==='unmount')unmount()
        modal.resume({confirm:true});await late
        assert.deepEqual(calls,change==='none'?[role+':1:41']:[])
      }finally{if(change!=='unmount')unmount()}
    })
  }
}
async function main(){
  await staff();await inbox('customer');await inbox('staff')
  await run('reduced-motion focus is instant and still requires the exact original scope',async()=>{
    const {page}=await mount('customer'),durations=[];global.uni.pageScrollTo=p=>durations.push(p.duration)
    page.reducedMotion.value=true
    assert.equal(await page.focusOpened(false,'own-appointment',()=>true),false)
    assert.equal(await page.focusOpened(true,'own-appointment',()=>false),false)
    assert.equal(await page.focusOpened(true,'own-appointment',()=>true),true)
    page.reducedMotion.value=false;assert.equal(await page.focusOpened(true,'own-appointment',()=>true),true)
    assert.deepEqual(durations,[0,220])
  })
  console.log('Appointment & inbox confirmation scopes: '+passed+'/25 (synthetic Vue)')
  assert.equal(passed,25)
}
main().catch(e=>{console.error(e);process.exitCode=1})
