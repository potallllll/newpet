'use strict'
// Real customer page setup; the synthetic bridge never opens a network socket.
const assert=require('node:assert/strict')
process.argv[2]='http://127.0.0.1:9100/api/v1'
const {mount,storage}=require('./verify_k2_clients.cjs')
const date='2026-01-04T03:00:00.000Z',store={store_id:'41',store_name:'模拟甲店'}
const page=(items,next_cursor=null)=>({items,next_cursor})
const ok=data=>({statusCode:200,data:{data},header:{}})
const money={original_receivable_amount:null,final_receivable_amount:'0.00',paid_amount:'0.00',refund_amount:'0.00',payment_status:'unpaid'}
const header={...money,order_id:'12',store_id:'41',customer_visible_status:'pending_settlement',order_type:'boarding',created_at:date}
const item={order_item_id:'31',pet_id:'3',service_item_id:null,sku_id:null,item_name:'寄养',requested_quantity:1,
  confirmed_quantity:0,item_original_unit_price:'20.00',item_original_amount:'0.00'}
const batch={...money,settlement_id:'16',order_id:'12',manual_adjustment_amount:'-0.10',settled_at:null}
const bill={order:header,items:[item],settlements:[batch,{...batch,settlement_id:'17',manual_adjustment_amount:null}]}
const event={boarding_event_id:'37',boarding_event_type:'walking',boarding_event_content:null,
  boarding_event_media_refs:['synthetic-asset'],occurred_at:date}
const stay={boarding_id:'21',pet_id:'3',order_id:'12',boarding_status:'pending_settlement',check_in_at:date,expected_checkout_at:date,
  actual_checkout_at:date,boarding_billable_nights:0,care_timeline:[event]}
const service={service_record_id:'99',order_id:'95',pet_id:'3',service_type:'wash',service_customer_status:'completed',
  service_result_version:'1',service_summary:'完成',media:[]}
const failures=[],requests=[],marks=[],views=[],unexpected=[],purchases=[]
const productRow={...header,order_type:'product',customer_visible_status:'pending',final_receivable_amount:null}
const productResult={order:productRow,items:[{...item,pet_id:null,sku_id:'68',confirmed_quantity:null,item_original_amount:null}],settlements:[]}
let purchase={...productResult,settlements:null}
let count=0
function check(value,message){count++;if(!value)failures.push(message)}
let record=stay,detail=bill,orders=page([header]),stays=page([stay]),messages=[],viewReply={acknowledged:false}
global.fetch=()=>{throw Error('network disabled')}
storage.set('newpet:customer:token','synthetic-token')
uni.request=async r=>{
  const url=new URL(r.url),p=url.pathname.slice('/api/v1'.length)
  requests.push(p)
  if(url.origin!=='http://127.0.0.1:9100'||r.header['X-Miniapp-Client']!=='customer')unexpected.push('wrong endpoint')
  if(r.method==='GET'){
    if(p==='/auth/session')return ok({entry_mode:'customer',platform_user_id:'51',staff_context:null})
    if(p==='/stores')return ok(page([store]))
    if(p==='/stores/41')return ok(store)
    if(p.endsWith('/business-hours'))return ok({store_business_hours:[],store_temporary_closures:[]})
    if(p.endsWith('/products'))return ok(page([{product_id:'67',sku_id:'68',boarding_feed_enabled:true,inventory_status:'available'}]))
    if(p.endsWith('/appointment-services'))return ok(page([]))
    if(p==='/customer/pets')return ok(page([{pet_id:'3',pet_name:'测试宠物'}]))
    if(p==='/messages')return ok(page(messages))
    if(p==='/customer/stores/41/boardings/21')return ok(await record)
    if(p==='/customer/stores/41/boardings')return ok(await stays)
    if(p==='/customer/stores/41/orders/12')return ok(await detail)
    if(p==='/customer/stores/41/orders')return ok(await orders)
    if(p==='/customer/stores/41/service-records/99')return ok(service)
  }
  if(r.method==='POST'&&p.endsWith('/product-requests')){
    purchases.push([p,r.header['Idempotency-Key'],JSON.stringify(r.data)]);return ok(purchase)
  }
  if(r.method==='POST'&&p.endsWith('/read')){marks.push([p,url.search]);return ok({acknowledged:true})}
  if(r.method==='POST'&&p.endsWith('/viewed')){views.push(r.header['Idempotency-Key']);return ok(viewReply)}
  unexpected.push(p);throw Error('unexpected route')
}
function delay(){let resolve;const reply=new Promise(done=>{resolve=done});return {resolve,reply}}
async function run(){
  const c=(await mount('customer')).page
  assert.equal(c.phase.value,'ready');assert.equal(c.currentStore(),'41')
  const b=c.boarding,m=c.inbox
  let sequence=40
  async function open(kind,accept,why){
    m.reset()
    const id=String(++sequence),target=kind==='boarding'?{boarding_id:'21'}:{order_id:'12'}
    messages=[{message_id:id,read_status:false,jump_target:{kind,store_id:'41',...target}}]
    await m.list()
    const n=marks.length,ret=await m.open(messages[0])
    const rendered=kind==='boarding'?!!b.row.value:!!c.ownBill.value
    check(rendered===accept,why+': display')
    check(ret===accept&&m.rows.value[0]?.read_status===accept&&marks.length===n+Number(accept),why+': read receipt')
    if(accept)assert.deepEqual(marks.at(-1),['/messages/'+id+'/read','?store_id=41'])
  }
  await open('boarding',true,'zero-night stay')
  for(const [name,row] of [
    ['different stay',{...stay,boarding_id:'22'}],['empty detail',null],
    ['missing timeline',{...stay,care_timeline:null}],
    ['staff-only event',{...stay,care_timeline:[{...event,boarding_event_visibility:'internal'}]}],
    ['duplicate timeline event',{...stay,care_timeline:[event,event]}],
    ['invalid time',{...stay,actual_checkout_at:'2026-02-30T00:00:00Z'}]
  ]){record=row;await open('boarding',false,name)}
  record=stay
  await open('order',true,'two settlements')
  for(const [name,row] of [
    ['different order',{...bill,order:{...header,order_id:'13'}}],
    ['different shop',{...bill,order:{...header,store_id:'42'}}],
    ['wrong settlement parent',{...bill,settlements:[{...batch,order_id:'13'}]}],
    ['duplicate settlement',{...bill,settlements:[batch,batch]}],
    ['missing items',{...bill,items:null}],
    ['invalid quantity',{...bill,items:[{...item,confirmed_quantity:-1}]}],
    ['invalid total',{...bill,order:{...header,paid_amount:'-1.00'}}]
  ]){detail=row;await open('order',false,name)}
  detail=bill
  const late=delay();detail=late.reply
  const previous=c.openBill('41','12')
  detail=bill;assert.equal(await c.openBill('41','12'),true)
  late.resolve({...bill,items:[]})
  check(await previous===false&&c.ownBill.value?.items?.length===1,'late order cannot overwrite a new detail')
  orders=page([{...header,store_id:'42'}]);await c.loadBills()
  check(!c.billsLoaded.value&&!c.billRows.value.length,'wrong-shop list is not a valid empty page')
  orders=page([header],'A');await c.loadBills()
  orders=page([{...header,order_id:'13'}],'B');await c.loadBills(true)
  orders=page([{...header,order_id:'14'}],'A');await c.loadBills(true)
  check(c.billRows.value.length===2&&c.billCursor.value===null,'repeated order cursor stops, keeps valid rows')
  orders=page([header],'C');await c.loadBills()
  orders=page([header]);await c.loadBills(true)
  check(c.billRows.value.length===1&&c.billCursor.value===null,'duplicate order page is not appended')
  stays=page([{...stay,care_timeline:null}]);await b.list()
  check(!b.loaded.value&&!b.rows.value.length&&!!b.error.value,'invalid stay list is not empty success')
  const slow=delay();stays=slow.reply
  const active=b.list();await b.list(true);slow.resolve(page([stay],'A'));await active
  check(!b.loading.value&&b.rows.value.length===1&&b.next.value==='A','early more cannot cancel active stay load')
  stays=page([stay],'A');await b.list()
  stays=page([{...stay,boarding_id:'22'}],'A');await b.list(true)
  check(b.rows.value.length===1&&b.next.value===null&&!!b.error.value,'repeated stay cursor rejected')
  const pending=delay();record=pending.reply
  const original=b.open('21');b.reset();pending.resolve(stay)
  check(!await original&&!b.row.value,'reset ignores late stay')
  const product={...header,order_type:'product'}
  orders=page([product]);await c.products.showOrders()
  check(c.products.orders.value.length===1,'legitimate product order')
  orders=page([header]);await c.products.showOrders()
  check(!c.products.orders.value.length&&!!c.products.error.value,'unrelated product list')
  detail={order:{...product,store_id:'42'},items:[],settlements:[]};await c.products.openOrder('12')
  check(!c.products.order.value&&!!c.products.error.value,'wrong-shop product detail')
  const p=c.products
  await p.showProducts();p.product.value=p.catalog.value[0]
  await p.submitDirect()
  check(!!p.pending.value&&!p.order.value,'malformed product receipt retains the original attempt')
  purchase=detail=productResult;await p.retrySubmission()
  check(!p.pending.value&&p.order.value?.order.order_id==='12'&&purchases.length===2&&!!purchases[0][1]&&
    JSON.stringify(purchases[0])===JSON.stringify(purchases[1]),'ordinary purchase same-key replay')
  record={...stay,boarding_status:'boarding',actual_checkout_at:null,boarding_billable_nights:null}
  check(await b.open('21')&&c.snacks.mayStart.value,'in-store stay, nullable nights and actual checkout')
  const snack=c.snacks
  const realRequest=uni.request
  try{
    let badList=false
    const good={product_id:'67',sku_id:'68',boarding_feed_enabled:true,inventory_status:'available'}
    const line={cart_item_id:'72',sku_id:'68',cart_quantity:1}
    uni.request=async req=>{
      const path=new URL(req.url).pathname
      if(req.method==='GET'&&path.endsWith('/products'))return ok(page(badList?[good,good]:[good]))
      if(req.method==='GET'&&path.endsWith('/cart'))
        return ok({cart_id:'71',row_version:'2',cart_note:null,items:[line,{...line,cart_item_id:'73'}]})
      return realRequest(req)
    }
    await snack.start('cart')
    check(!snack.cartReady.value&&!snack.cart.value&&!!snack.error.value,'duplicate SKUs cannot enter snack cart review')
    badList=true;await snack.start('direct')
    check(!snack.catalogue.value.length&&!!snack.error.value,'duplicate products cannot be selected for a snack')
  }finally{uni.request=realRequest}
  await snack.start('direct');snack.add('68')
  purchase={...productResult,items:[{...productResult.items[0],order_item_id:null}]};await snack.submit()
  check(!!snack.pending.value&&!snack.receipt.value,'malformed snack receipt retains the original attempt')
  const get=uni.getStorageSync,priorKey=snack.pending.value?.key
  try{
    for(const mode of ['missing','unreadable','replaced']){
      uni.getStorageSync=k=>{
        if(!k.startsWith('newpet:boarding-snack:attempt:'))return get(k)
        if(mode==='unreadable')throw Error('simulated storage failure')
        return mode==='missing'?'':{...get(k),key:'k2-replaced'}
      }
      await snack.retry()
      check(snack.pending.value?.key===priorKey&&!!snack.error.value&&purchases.length===3,
        'unresolved snack attempt retained without a new POST: '+mode)
    }
  }finally{uni.getStorageSync=get}
  purchase=productResult;await snack.retry()
  const pair=purchases.filter(([p])=>p.endsWith('/boardings/21/product-requests'))
  check(!snack.pending.value&&snack.receipt.value?.order.order_id==='12'&&pair.length===2&&!!pair[0][1]&&
    JSON.stringify(pair[0])===JSON.stringify(pair[1]),'snack purchase same-key replay')
  await c.readService('41','99')
  check(c.viewAckFailed.value&&c.ownResult.value?.service_record_id==='99','false acknowledgement offers retry, does not hide result')
  viewReply={};await c.acknowledgeResult()
  check(c.viewAckFailed.value,'missing acknowledgement not successful')
  viewReply={acknowledged:true};await c.acknowledgeResult()
  check(!c.viewAckFailed.value&&views.length===3&&views[0]&&new Set(views).size===1,'same-key retry until acknowledged')
  const byId=delay();detail=byId.reply
  const inFlight=c.openBill('41','12')
  c.context.value={...c.context.value}
  byId.resolve(bill)
  check(!await inFlight&&!c.ownBill.value,'new session for same user rejects an old detail')
  assert.deepEqual(unexpected,[])
  console.log('Customer records: '+(count-failures.length)+'/'+count+' checks passed')
  assert.deepEqual(failures,[])
}
run().catch(e=>{console.error(e);process.exitCode=1})
