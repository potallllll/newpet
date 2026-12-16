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

// One checkout intent must never resolve to a different pet's settlement,
// even when the two pets came in together. All calls are in-memory.
async function checkBoardingLinks(boardingWork,context){
  const issues=[]
  let checks=0
  const check=(ok,why)=>{checks++;if(!ok)issues.push(why)}
  const when='2025-01-05T03:00:00Z'
  const stay={boarding_id:'17',order_id:'12',order_item_id:'81',customer_id:'1',pet_id:'2',boarding_status:'in_store',
    check_in_at:when,expected_checkout_at:'2025-01-07T03:00:00Z',actual_checkout_at:null,boarding_checkout_confirmed_at:null,
    boarding_billable_nights:null,settlement_id:null,row_version:'1',order_amount_version:'1',item_original_unit_price:'20.00',care_timeline:[]}
  const other={...stay,boarding_id:'18',order_item_id:'82',pet_id:'3'}
  const header={order_id:'12',store_id:'10',order_type:'boarding',customer_visible_status:'in_progress'}
  const pet={pet_id:'2',pet_name:'甲'},customer={customer_id:'1',pets:[pet,{pet_id:'3',pet_name:'乙'}]}
  const bill={order:header,customer_id:'1',order_amount_version:'1',boarding_ids:['17','18'],settlements:[],
    items:[{order_item_id:'81',pet_id:'2',item_original_unit_price:'20.00'},{order_item_id:'82',pet_id:'3',item_original_unit_price:'20.00'}]}
  const cashier=[],admissions=[],writes=[]
  let first,second,order,cust,writeResult
  function reset(){first=stay;second=other;order=bill;cust=customer;writes.length=0}
  const flow=boardingWork({context,call:async(p,method,body,key)=>{
    if(method&&method!=='GET'){writes.push({p,method,body,key});return writeResult}
    if(p.startsWith('/staff/boardings?'))return {items:[],next_cursor:null}
    if(p==='/staff/boardings/17')return first
    if(p==='/staff/boardings/18')return second
    if(p==='/staff/orders/12')return order
    if(p==='/staff/customers/1')return cust
    throw Error('Unexpected boarding lookup')
  }},async(...args)=>{cashier.push(args)},r=>admissions.push(r),()=>{},()=>{})
  for(const [label,change] of [
    ['wrong stay',()=>{first=other}],
    ['wrong order',()=>{order={...bill,order:{...header,order_id:'13'}}}],
    ['wrong store',()=>{order={...bill,order:{...header,store_id:'11'}}}],
    ['wrong customer',()=>{cust={...customer,customer_id:'2'}}],
    ['missing requested stay',()=>{order={...bill,boarding_ids:['18']}}],
    ['duplicate stay',()=>{order={...bill,boarding_ids:['17','17']}}],
    ['wrong sibling',()=>{second=stay}],
    ['sibling of another customer',()=>{second={...other,customer_id:'2'}}],
    ['mixed order versions',()=>{second={...other,order_amount_version:'2'}}]
  ]){
    reset();change()
    check(!await flow.open('17')&&!flow.row.value&&!flow.order.value&&!flow.siblings.value.length&&!!flow.error.value,label)
  }
  reset()
  assert.ok(await flow.open('17'))
  flow.beginCheckout()
  const chosen=flow.checkout.value.items[0]
  chosen.selected=true;chosen.checkOut='2025-01-06 11:00:00'
  const settlement={order_id:'12',settlement_id:'80',order_amount_version:'2',settlement_scope:'boarding_batch',
    settlement_status:'pending',boarding_ids:['17']}
  writeResult={...settlement,boarding_ids:['18']}
  await flow.submitCheckout()
  check(!cashier.length&&!!flow.error.value&&!!flow.checkout.value,'wrong batch must keep original checkout intent')
  writeResult=settlement
  first={...stay,order_amount_version:'2',row_version:'2',boarding_status:'checked_out',settlement_id:'80',
    boarding_billable_nights:1,actual_checkout_at:'2025-01-06T03:00:00Z',boarding_checkout_confirmed_at:'2025-01-06T03:00:00Z'}
  second={...other,order_amount_version:'2'}
  order={...bill,order_amount_version:'2',settlements:[settlement]}
  await flow.submitCheckout()
  check(writes.length===2&&!!writes[0].key&&writes[0].key===writes[1].key&&JSON.stringify(cashier)==='[["12","80"]]','checkout replay')
  reset();assert.ok(await flow.open('17'));flow.rate.value='20'
  writeResult=other;await flow.setRate()
  check(!!flow.error.value&&flow.row.value?.boarding_id==='17','wrong rate receipt')
  writeResult={...stay,customer_id:'2'};await flow.setRate()
  check(!!flow.error.value&&flow.row.value?.customer_id==='1','wrong customer for rate')
  writeResult={...stay,order_item_id:'82'};await flow.setRate()
  check(!!flow.error.value&&flow.row.value?.order_item_id==='81','wrong line for rate')
  writeResult=stay;await flow.setRate()
  check(writes.length===4&&writes.every(w=>w.key===writes[0].key)&&!flow.error.value,'rate NOOP replay')
  reset();assert.ok(await flow.open('17'));flow.beginCare()
  Object.assign(flow.care.value,{type:'walking',content:'原检查',at:'2025-01-05 12:00:00',visibility:'store_internal'})
  const care={boarding_event_id:'33',boarding_id:'17',row_version:'1',boarding_event_type:'walking',boarding_event_content:'原检查',
    boarding_event_visibility:'store_internal',occurred_at:'2025-01-05T04:00:00Z',boarding_event_media_refs:[],notify_customer:false}
  writeResult={...care,boarding_event_visibility:'customer_visible'};await flow.saveCare()
  check(!!flow.care.value&&!!flow.error.value,'unexpected care visibility')
  writeResult=care;await flow.saveCare()
  check(writes.length===2&&writes[0].key===writes[1].key&&!flow.error.value&&!flow.care.value,'care replay')
  const pending={...care,boarding_event_type:'other',notify_customer:true,boarding_abnormal_handling_status:'pending'}
  const handled={...pending,row_version:'2',boarding_abnormal_handling_status:'handled',boarding_abnormal_handling_result:'完成复查'}
  reset();first={...stay,care_timeline:[pending]};assert.ok(await flow.open('17'));flow.beginCare(pending)
  Object.assign(flow.care.value,{handled:true,outcome:'完成复查'})
  for(const [label,reply] of [['not handled',pending],['other outcome',{...handled,boarding_abnormal_handling_result:'待复查'}],
      ['changed notification intent',{...handled,notify_customer:false}]]){
    writeResult=reply;await flow.saveCare()
    check(flow.care.value?.outcome==='完成复查'&&!!flow.error.value,label)
  }
  writeResult=handled;first={...stay,care_timeline:[handled]};await flow.saveCare()
  check(writes.length===4&&writes.every(w=>w.key===writes[0].key&&w.method==='PUT')&&!flow.error.value&&!flow.care.value,'handled same-key replay')
  reset()
  const legacy={...care};delete legacy.notify_customer
  first={...stay,care_timeline:[legacy]};assert.ok(await flow.open('17'));flow.beginCare(legacy)
  writeResult=legacy;await flow.saveCare()
  check(writes.length===1&&!flow.error.value&&!flow.care.value,'historical NOOP without optional notification')
  reset()
  flow.prepareVisit({appointment_id:'15',appointment_version:'2',appointment_type:'boarding',appointment_status:'confirmed',
    confirmed_start_at:when,boarding_checkout_at:stay.expected_checkout_at,customer_id:'1',items:[pet]})
  Object.assign(flow.admission.value.pets[0],{checkIn:'2025-01-05 11:00:00',expected:'2025-01-07 11:00:00',check:'no_obvious_issue',accepted:true,rate:'20.00'})
  writeResult=bill;await flow.admit()
  check(!admissions.length&&!!flow.admission.value&&!!flow.error.value,'other pet in admission')
  order=writeResult={...bill,boarding_ids:['17'],items:[bill.items[0]]};await flow.admit()
  check(admissions.length===1&&writes.length===2&&writes[0].key===writes[1].key&&!flow.admission.value,'admission replay')

  const many=Array.from({length:20},(_,i)=>({...stay,boarding_id:String(20+i),customer_id:String(50+i),pet_id:String(70+i)}))
  let peak=0,active=0,calls=0,abort=false,page={items:many,next_cursor:null}
  const names=boardingWork({context,call:async p=>{
    if(p.startsWith('/staff/boardings?'))return page
    const n=Number(p.split('/').pop())
    calls++;peak=Math.max(peak,++active)
    await new Promise(done=>setImmediate(done));active--
    if(abort)names.reset()
    return {customer_id:String(n),pets:[{pet_id:String(n+20),pet_name:'测试'+n}]}
  }},async()=>{},()=>{},()=>{})
  await names.list()
  check(calls===20&&peak<=4&&peak>1&&names.petName('89')==='测试69','bounded parallel customer lookups')
  console.log('Boarding list: '+calls+' distinct customers, peak '+peak+' concurrent requests')
  abort=true;calls=0;names.reset();await names.list()
  check(calls<=4&&!names.rows.value.length&&names.petName('89')==='宠物 89','cancel queued reads after leaving')
  abort=false;calls=0;names.reset()
  page={items:[stay,{...other,customer_id:''}],next_cursor:null}
  await names.list()
  check(!calls&&!names.loaded.value&&!names.rows.value.length&&!!names.listError.value,'no lookups for malformed page')
  page={items:[many[0]],next_cursor:'a'};await names.list()
  page={items:[many[1]],next_cursor:'b'};await names.list('in_store',true)
  page={items:[many[2]],next_cursor:'a'};await names.list('in_store',true)
  check(calls===2&&names.rows.value.length===2&&!names.next.value&&!!names.listError.value,'no lookups on cursor cycle')
  console.log('Staff boarding: '+(checks-issues.length)+'/'+checks+' checks passed')
  assert.deepEqual(issues,[])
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
  const r={boarding_id:'17',order_id:'12',order_item_id:'81',customer_id:'1',pet_id:'2',boarding_status:'in_store',row_version:'1',
    order_amount_version:'1',item_original_unit_price:'20.00',check_in_at:'2026-01-01T00:00:00Z',
    expected_checkout_at:'2026-01-02T00:00:00Z',actual_checkout_at:null,boarding_checkout_confirmed_at:null,
    boarding_billable_nights:null,settlement_id:null,care_timeline:[]}
  const writes=[]
  const retryApi={context:staffApi.context,call:async(p,method,body,key)=>{
    if(p.endsWith('/care-events')){
      writes.push({p,method,body:JSON.parse(JSON.stringify(body)),key})
      if(writes.length===1)throw Error('已提交但回包丢失')
      return {boarding_event_id:'21',boarding_id:'17',row_version:'1',...body}
    }
    if(p==='/staff/boardings/17')return r
    if(p==='/staff/orders/12')return {order:{order_id:'12',store_id:'10',order_type:'boarding'},customer_id:'1',
      order_amount_version:'1',items:[{order_item_id:'81',pet_id:'2',item_original_unit_price:'20.00'}],settlements:[],boarding_ids:['17']}
    if(p.startsWith('/staff/boardings?'))return {items:[],next_cursor:null}
    if(p==='/staff/customers/1')return {customer_id:'1',pets:[{pet_id:'2',pet_name:'甲'}]}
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
  await checkBoardingLinks(boardingWork,staffApi.context)
  console.log('PASS production Vue state: Beijing cutoff incl. milliseconds/leap-day, exact fen arithmetic, stale store response dropped, mandatory intake and positive daily rate.')
}
run().catch(e=>{console.error(e);process.exitCode=1})
