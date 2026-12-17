// BRD-06 on the actual staff and customer Vue setups. Drop only an already-accepted response.
const assert=require('node:assert/strict')
const {mount,calls}=require('./verify_k2_clients.cjs')
const day=n=>new Date(Date.now()+8*3600000+n*86400000).toISOString().slice(0,10)

async function run(){
  const {page:c}=await mount('customer')
  await c.login()
  c.petName.value='拒收复验乙';c.breed.value='短毛';c.petType.value='cat'
  await c.savePet()
  c.kind.value='boarding';c.day.value=day(4);c.time.value='11:13'
  c.endDay.value=day(6);c.endTime.value='12:16'
  c.selected.value=['910001',c.pets.value.find(p=>p.pet_name==='拒收复验乙').pet_id]
  await c.submit()
  assert.equal(c.error.value,'')
  const id=c.appointment.value.appointment_id
  const {page:s}=await mount('staff')
  await s.login();await s.open(id);await s.confirm()
  const detail=s.detail.value, b=s.boarding
  assert.equal(detail.appointment_status,'confirmed',s.error.value)
  s.beginVisitBoarding()
  assert.equal(typeof b.decline,'function','no staff boarding refusal entry')
  const start=calls.length
  let modals=0
  uni.showModal=async()=>{modals++;return {confirm:false}}
  await b.decline()
  assert.ok(b.error.value)
  const draft=b.admission.value
  const pet=draft.pets.find(p=>p.petId==='910001'), second=draft.pets.find(p=>p!==pet)
  assert.equal(pet.name,'K1 豆豆')
  assert.equal(pet.declined,false)
  pet.declined=true
  await b.decline()
  assert.ok(b.error.value)
  for(const status of ['abnormal','unable_to_check']){
    pet.check=status;pet.notes='   '
    await b.decline()
    assert.ok(b.error.value)
  }
  pet.notes=' BRD06-private '
  pet.special='not a refusal'; pet.pictures=[{key:'not for upload'}]
  second.accepted=true
  await b.decline()
  assert.ok(b.error.value)
  await b.admit()
  assert.ok(b.error.value)
  second.accepted=false
  assert.equal(modals,0)
  await b.decline()
  assert.equal(modals,1)
  assert.equal(b.admission.value,draft)
  uni.showModal=async()=>{pet.notes='Changed';return {confirm:true}}
  await b.decline()
  assert.ok(b.error.value)
  uni.showModal=async()=>{s.beginVisitBoarding();return {confirm:true}}
  await b.decline()
  assert.notEqual(b.admission.value,draft)
  b.prepareWalkin({customer_id:detail.customer_id,customer_name:detail.customer_name,pets:detail.items},[pet.petId])
  Object.assign(b.admission.value.pets[0],{declined:true,check:'no_obvious_issue'})
  await b.decline()
  assert.ok(b.error.value)
  assert.equal(calls.length,start,'no cancellation or upload before explicit confirmation')

  s.beginVisitBoarding()
  const form=b.admission.value
  Object.assign(form.pets.find(p=>p.petId===pet.petId),{declined:true,check:'unable_to_check',notes:' BRD06-private ',special:'not for upload',pictures:[{key:'not for upload'}]})
  const original=uni.request, sent=[],modalTitles=[]
  uni.showModal=async options=>{modalTitles.push(options.title);return {confirm:true}}
  uni.request=async options=>{
    const response=await original(options)
    if(new URL(options.url).pathname.endsWith('/staff/appointments/'+id+'/cancel')){
      sent.push({key:options.header['Idempotency-Key'],body:structuredClone(options.data),status:response.statusCode})
      if(sent.length===1)throw Error('simulated dropped reply')
      if(sent.length===2)response.data.data.appointment_id='0'
      if(sent.length===3)response.data.data.appointment_version='777'
      if(sent.length===4)response.data.data.appointment_version=Number(response.data.data.appointment_version)
    }
    return response
  }
  for(let i=1;i<=4;i++){
    await Promise.all([b.decline(),b.decline()])
    assert.equal(sent.length,i)
    assert.ok(b.error.value)
    assert.equal(b.admission.value,form)
  }
  await b.decline()
  assert.equal(b.error.value,'')
  assert.equal(b.admission.value,null)
  assert.equal(s.detail.value,null)
  assert.match(b.info.value,/已取消/)
  assert.equal(sent.length,5)
  assert.equal(modalTitles.length,5)
  assert.ok(modalTitles.every(t=>t.includes('整笔')))
  assert.ok(sent[0].key)
  assert.equal(sent[0].status,200)
  assert.deepEqual(sent[0].body,{appointment_version:detail.appointment_version,
    declined_boarding_checks:[{pet_id:pet.petId,boarding_admission_check_status:'unable_to_check',
      boarding_admission_decision:'declined',boarding_admission_notes:'BRD06-private'}]})
  for(const attempt of sent.slice(1))assert.deepEqual(attempt,sent[0])
  assert.equal(calls.slice(start).filter(([m])=>m!=='GET').length,5)
  uni.request=original
  const {page:cold}=await mount('customer')
  assert.equal(cold.appointment.value.appointment_id,id)
  assert.equal(cold.appointment.value.appointment_status,'cancelled')
  assert.doesNotMatch(JSON.stringify(cold.appointment.value),/BRD06-private|boarding_admission_/)
  console.log('BRD-06 Vue: explicit refusal, stale/changed confirmation, lost/wrong reply, same-key replay, customer privacy passed')
}
run().catch(e=>{console.error(e);process.exitCode=1})
