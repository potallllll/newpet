const stillUnconfirmed=require('./receipt_faults.cjs')
// Compile the B Vue components and exercise their actions against the isolated HTTP server.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const {parse,compileTemplate} = require('@vue/compiler-sfc')
const {nextTick} = require('vue')
const {mount,mountComponent} = require('./verify_k2_clients.cjs')
const S='910001',TARGET='921201'
const root=path.join(__dirname,'..')
const needed=[
  ['staff','OwnerCouponTemplates.vue'],['staff','StaffCustomerCoupons.vue'],
  ['staff','CouponPicker.vue'],['staff','StaffWallet.vue'],['customer','CustomerCoupons.vue'],
]
function actualTemplates(){
  for(const [side,file] of needed){
    const filename=path.join(root,'apps','miniapp','src',side==='staff'?'workbench':'','pages','index',file)
    const {descriptor,errors}=parse(fs.readFileSync(filename,'utf8'),{filename})
    assert.deepEqual(errors,[],filename)
    assert.ok(descriptor.scriptSetup && descriptor.template,filename)
    const result=compileTemplate({source:descriptor.template.content,filename,id:file})
    assert.deepEqual(result.errors,[],filename)
  }
}
async function waitFor(read, description){
  for(let i=0;i<300;i++){
    const result=read();if(result)return result
    await new Promise(r=>setTimeout(r,25))
  }
  throw Error(description)
}
const currentRows=c=>c.list.rows.value
async function main(){
  actualTemplates()
  const staff=(await mount('staff')).page
  await staff.login()
  assert.equal(staff.phase.value,'ready')
  const guest=(await mount('customer')).page
  const loginAsSeededGuest=global.uni.login
  try {
    global.uni.login=async()=>({code:'local-new'})
    await guest.login()
  } finally { global.uni.login=loginAsSeededGuest }
  assert.equal(guest.phase.value,'ready')
  const mounts=[]
  async function component(side,name,props){
    const c=await mountComponent(side,name,props)
    mounts.push(c);return c.setup
  }
  global.uni.showModal=async()=>({confirm:true,cancel:false})
  const original=global.uni.request
  const receipts=[]
  let tplReceipt,dropTemplate=true,giftReceipt,dropGrant=true,drop=false, failRead=false
  global.uni.request=async function(r){
    const u=new URL(r.url)
    if(failRead&&r.method==='GET'&&u.pathname.endsWith('/staff/customers/'+TARGET+'/wallet')){
      throw Error('B acceptance: wallet read failed after committed recharge')
    }
    const res=await original(r)
    if(dropTemplate&&r.method==='POST'&&u.pathname.endsWith('/owner/coupon-templates')&&res.statusCode===201){
      tplReceipt=res;dropTemplate=false;throw Error('test: original template stored, acknowledgement lost')
    }
    if(dropGrant&&r.method==='POST'&&u.pathname.endsWith('/coupons/grants')&&res.statusCode===201){
      giftReceipt=res;dropGrant=false;throw Error('test: committed manual gift response lost')
    }
    if(r.method==='POST'&&u.pathname.endsWith('/staff/customers/'+TARGET+'/recharges')){
      receipts.push({key:r.header['Idempotency-Key'],body:JSON.stringify(r.data),
                      status:res.statusCode,id:res.data?.data?.recharge_id})
      if(drop){drop=false;assert.equal(res.statusCode,201);throw Error('B acceptance: committed recharge receipt lost')}
    }
    return res
  }
  try {
    const tpl=await component('staff','OwnerCouponTemplates.vue',{api:staff.api,store:S})
    await tpl.newForm()
    Object.assign(tpl.form.value,{
      name:'B 双端发券测试',type:'direct_discount',amount:'5.00',days:'14',businesses:['wash'],note:'B PRIVATE NOTE ONLY',
    })
    await tpl.save()
    assert.ok(tpl.pending.value);const saved=tplReceipt.data.data,terms=saved.terms
    await stillUnconfirmed(tpl.pending,tpl.retry,tplReceipt,[
      {terms:{...terms,discount_amount:'50.00'}},{terms:{...terms,minimum_spend:'80.00'}},
      {terms:{...terms,validity_days:99}},{terms:{...terms,applicable_scope:{business_types:['product']}}},
      {coupon_note:'different private note'},{coupon_enabled:false}])
    await tpl.retry();assert.equal(tpl.pending.value,null)
    const t=await waitFor(()=>currentRows(tpl).find(x=>x.coupon_name==='B 双端发券测试'),'created template not shown in owner Vue')
    assert.ok(t.coupon_template_id)
    const gift=[{coupon_template_id:t.coupon_template_id,coupon_grant_quantity:1}]
    const member={id:TARGET,name:'B 独立 Vue 顾客'}
    const staffCoupons=await component('staff','StaffCustomerCoupons.vue',{api:staff.api,store:S,customer:member})
    staffCoupons.gifts.value=gift
    await staffCoupons.grant()
    assert.ok(staffCoupons.pending.value)
    await stillUnconfirmed(staffCoupons.pending,staffCoupons.retry,giftReceipt,[
      {coupon_instance_ids:[]},{coupon_instance_ids:['']},{coupon_instance_ids:['1','1']}])
    assert.equal(staffCoupons.notice.value,'')
    await staffCoupons.retry();assert.equal(staffCoupons.pending.value,null)
    const manual=await waitFor(()=>currentRows(staffCoupons).find(x=>x.coupon_source_type==='manual_grant'&&x.coupon_template_id===t.coupon_template_id),'manual grant missing after clicking action')
    assert.equal(manual.coupon_status,'available')
    assert.equal(Object.hasOwn(manual,'coupon_note'),false)

    const own=await component('customer','CustomerCoupons.vue',{api:guest.api,store:S})
    await own.load()
    const all=()=>own.rows.value
    assert.ok(all().some(x=>x.coupon_instance_id===manual.coupon_instance_id))
    assert.ok(all().every(x=>!JSON.stringify(x).includes('B PRIVATE NOTE ONLY')))
    staffCoupons.selected.value=[manual.coupon_instance_id]
    await staffCoupons.removeSelected()
    await own.load()
    own.tab.value='history'
    assert.ok(own.visible.value.some(x=>x.coupon_instance_id===manual.coupon_instance_id&&x.coupon_status==='removed'))

    const wallet=await component('staff','StaffWallet.vue',
      {api:staff.api,customer:member,store:S,writable:true,onReceipt:staff.rememberWalletReceipt})
    await waitFor(()=>wallet.wallet.value,'staff wallet not loaded')
    const customerLedger='/customer/stores/'+S+'/wallet/ledger'
    const ledgerBefore=(await guest.api.all(customerLedger)).length
    wallet.principal.value='10.11'
    wallet.bonusItems.value=[{coupon_template_id:t.coupon_template_id,coupon_grant_quantity:2}]
    await wallet.submit()
    assert.match(wallet.error.value,/备注/)
    assert.equal(receipts.length,0)
    wallet.note.value='B Vue gift reason'
    drop=true
    await wallet.submit()
    assert.equal(receipts.length,1)
    assert.ok(wallet.pending.value)
    assert.equal(wallet.result.value,null)
    failRead=true
    await wallet.refresh()
    assert.equal(wallet.wallet.value,null)
    failRead=false
    await wallet.retry()
    assert.equal(receipts.length,2)
    assert.equal(receipts[0].status,201)
    assert.equal(receipts[1].status,201)
    assert.equal(receipts[0].key,receipts[1].key)
    assert.equal(receipts[0].body,receipts[1].body)
    assert.equal(wallet.result.value.recharge_id,receipts[0].id)
    assert.equal(wallet.result.value.recharge_bonus_coupon_items[0].coupon_grant_quantity,2)
    assert.equal((await guest.api.all(customerLedger)).length,ledgerBefore+1)
    await own.load()
    own.tab.value='current';await nextTick()
    const gifts=own.visible.value.filter(x=>x.coupon_source_type==='recharge_gift'&&x.coupon_template_id===t.coupon_template_id)
    assert.equal(gifts.length,2)
    assert.equal(new Set(gifts.map(x=>x.coupon_instance_id)).size,2)
    console.log('PASS actual B Vue template create, manual coupon grant and remove/history; gifted recharge committed before lost response, wallet read failed, same-key original receipt, one ledger row and two gift instances')
  } finally {
    global.uni.request=original
    for(const c of mounts.reverse()) c.unmount()
  }
}
main().catch(e=>{console.error(e);process.exitCode=1})
