// Fast, deterministic tests of the production Vue state/composables. Fake transport ONLY here;
// the actual HTTP + DB + Vue flow is verify_m2_2_b.py / verify_m2_2_b_clients.cjs.
const assert=require('node:assert/strict')
const path=require('node:path')
const Module=require('node:module')
const {buildSync}=require('esbuild')
const {ref}=require('vue')
const root=path.resolve(__dirname,'..')
function source(relative){
  const file=path.join(root,relative)
  const code=buildSync({entryPoints:[file],bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env.VITE_NEWPET_API_BASE':'"http://127.0.0.1"'}}).outputFiles[0].text
  const m=new Module(file,module);m.paths=Module._nodeModulePaths(root);m._compile(code,file+'.test.cjs')
  return m.exports
}
// Either an unread query or a read acknowledgement can arrive last. Simulate
// each order explicitly rather than relying on mobile or CI scheduling.
async function checkInboxOrdering(messageInbox){
  const msg=id=>({message_id:String(id),read_status:false,jump_target:null,created_at:'2025-01-05T03:00:00Z'})
  const page=(items,next_cursor=null)=>({items,next_cursor})
  const context=ref({entry_mode:'customer',platform_user_id:'1'})
  const ack={acknowledged:true},errors=[]
  for(const all of [false,true]){
    let release,counts=0
    const posted=[]
    const box=messageInbox({context,call:async(p,m)=>{
      if(m==='POST'){posted.push(p);return ack}
      if(p.includes('unread_only')&&++counts===1)
        return new Promise(done=>{release=()=>done(page([msg(1),msg(2)]))})
      return page([msg(1),msg(2)].map(r=>({...r,read_status:posted.includes('/messages/'+r.message_id+'/read?store_id=10')})))
    }},()=> '10',async()=>true)
    const old=box.count()
    await box.list()
    if(all)await box.markAll()
    else assert.ok(await box.open(msg(1)))
    release();await old
    assert.equal(posted.length,all?2:1)
    assert.equal(box.rows.value.filter(r=>!r.read_status).length,all?0:1)
    if(box.unreadCount.value!==(all?0:1))errors.push('stale unread page after '+(all?'mark all':'single read'))
  }
  {
    // A server-side read can precede its response. A newer count already
    // excludes that message: subtracting it again would hide the other one.
    let release
    const box=messageInbox({context,call:async(p,m)=>{
      if(m==='POST')return new Promise(done=>{release=()=>done(ack)})
      return page(p.includes('unread_only')?[msg(2)]:[msg(1),msg(2)])
    }},()=> '10',async()=>true)
    await box.list()
    const reading=box.open(msg(1))
    await box.count();assert.equal(box.unreadCount.value,1)
    release();await reading
    if(box.unreadCount.value!==1)errors.push('ack double-decremented a fresher count')
  }
  for(const unread of [false,true]){
    let releaseRead,releasePage,gets=0
    const box=messageInbox({context,call:async(p,m)=>{
      if(m==='POST')return new Promise(done=>{releaseRead=()=>done(ack)})
      if(++gets===1)return page([msg(1),msg(2)])
      return new Promise(done=>{releasePage=()=>done(page([msg(1),msg(2)]))})
    }},()=> '10',async()=>true)
    box.unread.value=unread;await box.list()
    const reading=box.open(msg(1)),refresh=box.list()
    releaseRead();await reading
    releasePage();await refresh
    const first=box.rows.value.find(r=>r.message_id==='1')
    if(unread?!!first:first?.read_status!==true)errors.push('stale refresh in '+(unread?'unread':'all'))
    assert.equal(box.rows.value.find(r=>r.message_id==='2').read_status,false)
  }
  {
    const cursors=['A','B','A']
    let requests=0
    const box=messageInbox({context,call:async()=>page([msg(++requests)],cursors.shift()??null)},()=> '10',async()=>true)
    await box.list();await box.list(true);await box.list(true)
    if(box.next.value!==null||!box.error.value||box.rows.value.length!==2)errors.push('cycle across manual pages')
    await box.list();assert.equal(box.error.value,'');assert.equal(box.rows.value.length,1)
  }
  {
    // A capped badge needs another page after a read; decrementing 100
    // would render "99" although a 101st unread exists.
    let rows=Array.from({length:101},(_,n)=>msg(n+1)),posts=0
    const box=messageInbox({context,call:async(p,m)=>{
      if(m==='POST'){posts++;rows=rows.slice(1);return ack}
      if(!p.includes('unread_only'))return page(rows.slice(0,2))
      const start=Number(new URL(p,'http://127.0.0.1').searchParams.get('cursor')||'0')
      return page(rows.slice(start,start+50),rows.length>start+50?String(start+50):null)
    }},()=> '10',async()=>true)
    await box.count();await box.list()
    assert.equal(box.unreadCount.value,100);assert.ok(await box.open(msg(1)))
    await new Promise(done=>setImmediate(done))
    assert.equal(box.unreadCount.value,100);assert.equal(posts,1)
  }
  {
    // An ambiguous response is not evidence of a read. Only a confirmed
    // replay with the original key may affect a refresh or pending badge.
    const keys=[]
    const box=messageInbox({context,call:async(p,m,b,k)=>{
      if(m==='POST'){keys.push(k);return keys.length===1?{acknowledged:false}:ack}
      return page([msg(1)])
    }},()=> '10',async()=>true)
    await box.count();await box.list()
    assert.equal(await box.open(msg(1)),false)
    assert.equal(box.unreadCount.value,1);assert.equal(box.rows.value[0].read_status,false)
    assert.ok(await box.open(msg(1)))
    assert.equal(box.unreadCount.value,0);assert.equal(box.rows.value[0].read_status,true)
    assert.ok(keys[0]);assert.equal(keys.length,2);assert.equal(keys[0],keys[1])
  }
  {
    // No badge should survive a scope switch or a rejected load.
    let shop='10',release
    const box=messageInbox({context,call:async(p)=>{
      if(p.includes('store_id=10'))return new Promise(done=>{release=()=>done(page([msg(1)]))})
      throw Error('badge unavailable')
    }},()=>shop,async()=>true)
    const old=box.count();shop='11';box.reset();await box.count();release();await old
    assert.equal(box.unreadCount.value,null)
  }
  assert.deepEqual(errors,[])
  console.log('PASS mailbox: late unread snapshots, late read acknowledgements, refresh order, cursor cycles and scope reset.')
}
async function run(){
  const {localClock,toInstant,nights,baseFee}=source('apps/shared/boarding-clock.ts')
  const a='2026-01-01 ',b='2026-01-02 '
  assert.equal(nights(a+'02:59:59.999',a+'03:00:00'),1)
  assert.equal(nights(a+'03:00:00',a+'23:59:59'),0)
  assert.equal(nights(a+'03:00:00',b+'02:59:59.999'),0)
  assert.equal(nights(a+'03:00:00',b+'03:00:00'),1)
  assert.equal(nights('2025-12-31 03:00:00',a+'03:00:00'),1)
  assert.equal(nights('2024-02-28 02:59:59','2024-03-01 03:00:00'),3)
  assert.equal(nights(a+'03:00:00',a+'03:00:00'),0)
  assert.throws(()=>nights(b+'03:00:00',a+'03:00:00'))
  assert.throws(()=>toInstant('2026-02-30 10:00:00'))
  assert.equal(localClock('2025-12-31T19:00:00Z'),a+'03:00:00')
  assert.equal(Date.parse(toInstant(a+'03:00:00')),Date.parse('2025-12-31T19:00:00Z'))
  assert.equal(baseFee('31.25',3),'93.75')
  assert.equal(baseFee('9007199254740993.99',2),'18014398509481987.98')
  assert.equal(baseFee('2.01',0),'0.00')
  const {ownBoarding}=source('apps/customer-miniapp/src/pages/index/boarding.ts')
  const {boardingWork}=source('apps/staff-miniapp/src/pages/index/boarding.ts')
  let selected='10',done,called=[]
  const api={context:ref({entry_mode:'customer',platform_user_id:'1'}),
             call:async(p)=>{called.push(p);return await new Promise(ok=>{done=ok})}}
  const customer=ownBoarding(api,()=>selected)
  const old=customer.open('21')
  assert.equal(called[0],'/customer/stores/10/boardings/21')
  selected='11';customer.reset();done({boarding_id:'21',care_timeline:[]})
  assert.equal(await old,false);assert.equal(customer.row.value,null,'late old-store detail may not repopulate')
  const staffApi={context:ref({platform_user_id:'8',staff_context:{store_id:'10',staff_id:'8'}}),
                  call:async()=>{throw Error('frontend guard submitted a request')}}
  const staff=boardingWork(staffApi,()=>{throw Error('opened cashier')},()=>{throw Error('admitted')},()=>{})
  staff.prepareVisit({appointment_id:'15',appointment_version:'2',appointment_type:'boarding',appointment_status:'confirmed',
    confirmed_start_at:'2026-01-01T02:00:00Z',boarding_checkout_at:'2026-01-03T03:00:00Z',customer_id:'1',
    items:[{pet_id:'2',pet_name:'甲'}]})
  const pet=staff.admission.value.pets[0]
  assert.equal(pet.check,'');assert.equal(pet.accepted,false)
  pet.rate='2.00';pet.checkIn=a+'03:00:00';pet.expected=b+'03:00:00'
  await staff.admit();assert.match(staff.error.value,/检查/)
  pet.check='abnormal';pet.accepted=true
  await staff.admit();assert.match(staff.error.value,/说明/)
  pet.check='no_obvious_issue';pet.rate='0.00'
  await staff.admit();assert.match(staff.error.value,/日价/)
  assert.equal(staff.row.value,null)
  const r={boarding_id:'17',order_id:'12',customer_id:'1',pet_id:'2',boarding_status:'in_store',row_version:'1',
    order_amount_version:'1',item_original_unit_price:'20.00',check_in_at:'2026-01-01T00:00:00Z',care_timeline:[]}
  const writes=[]
  const retryApi={context:staffApi.context,call:async(p,method,body,key)=>{
    if(p.endsWith('/care-events')){
      writes.push({p,method,body:JSON.parse(JSON.stringify(body)),key})
      if(writes.length===1)throw Error('已提交但回包丢失')
      return {}
    }
    if(p==='/staff/boardings/17')return r
    if(p==='/staff/orders/12')return {boarding_ids:['17']}
    if(p==='/staff/customers/1')return {pets:[{pet_id:'2',pet_name:'甲'}]}
    throw Error('Unexpected call '+p)
  }}
  const flow=boardingWork(retryApi,async()=>{},()=>{},()=>{})
  assert.ok(await flow.open('17'));flow.beginCare()
  Object.assign(flow.care.value,{type:'walking',at:'2026-01-01 13:00:00',content:'一次遛狗',visibility:'customer_visible'})
  await flow.saveCare();assert.match(flow.error.value,/回包丢失/)
  await flow.saveCare();assert.equal(flow.error.value,'')
  assert.equal(writes.length,2);assert.deepEqual(writes[0],writes[1]);assert.ok(writes[0].key?.length>=8)
  const {messageInbox}=source('apps/shared/messages.ts')
  const mail={message_id:'27',read_status:false,jump_target:{kind:'boarding',store_id:'10',boarding_id:'17'}}
  let finish,allowTarget=false,requests=[]
  const mailApi={context:api.context,call:async(p,m='GET')=>{
    requests.push([m,p])
    if(m==='GET')return await new Promise(resolve=>{finish=resolve})
    if(m==='POST')return {acknowledged:true}
    throw Error(m)
  }}
  selected='10';const inbox=messageInbox(mailApi,()=>selected,async()=>allowTarget)
  let listing=inbox.list();finish({items:[mail],next_cursor:null});await listing
  assert.equal(await inbox.open(mail),false)
  assert.equal(requests.filter(([m])=>m==='POST').length,0,'failed target read must not mark its notice')
  allowTarget=true;assert.ok(await inbox.open(mail))
  assert.deepEqual(requests.filter(([m])=>m==='POST'),[['POST','/messages/27/read?store_id=10']])
  assert.equal(inbox.rows.value[0].read_status,true)
  listing=inbox.list();selected='11';inbox.reset();finish({items:[mail],next_cursor:null});await listing
  assert.deepEqual(inbox.rows.value,[],'late previous-store mailbox must not render on a new store')
  // A slow acknowledgement and rapid double tap must never decrement the same badge twice.
  selected='10'
  const pending=[],plain={...mail,jump_target:null},issues=[]
  const double=messageInbox({context:api.context,call:async(p,m)=>{
    if(m==='POST')return new Promise(ok=>pending.push(()=>ok({acknowledged:true})))
    return {items:[plain,{...plain,message_id:'28'}],next_cursor:null}
  }},()=>selected,async()=>true)
  await double.list();await double.count();assert.equal(double.unreadCount.value,2)
  const first=double.open(plain),second=double.open(plain)
  for(const finish of pending)finish()
  await Promise.all([first,second])
  if(pending.length!==1||double.unreadCount.value!==1||double.busy.value)issues.push('overlapping reads')
  // Old responses can neither alter a fresh tab after reset nor consume a newly bound badge.
  double.reset();await double.list();await double.count()
  const detached=double.open(plain);double.reset();await double.list();await double.count()
  pending.at(-1)();await detached
  if(double.unreadCount.value!==2||double.rows.value[0].read_status)issues.push('reset with in-flight acknowledgement')
  let tries=0
  const loop=messageInbox({context:api.context,call:async()=>{
    if(++tries>3)throw Error('cursor ceiling')
    return {items:[{...mail,jump_target:{...mail.jump_target,store_id:'11'}}],next_cursor:tries===2?'B':'A'}
  }},()=>selected,async()=>true)
  await loop.list()
  if(tries!==3||!loop.error.value||loop.next.value||loop.loaded.value||loop.busy.value)issues.push('filtered cursor cycle')
  assert.deepEqual(issues,[])
  selected='';listing=inbox.list();finish({items:[],next_cursor:null});await listing
  assert.ok(!requests.at(-1)[1].includes('store_id='))
  await checkInboxOrdering(messageInbox)
  console.log('PASS production Vue state: Beijing cutoff incl. milliseconds/leap-day, exact fen arithmetic, stale store response dropped, mandatory intake and positive daily rate.')
}
run().catch(e=>{console.error(e);process.exitCode=1})
