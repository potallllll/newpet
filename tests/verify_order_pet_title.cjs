'use strict'
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),{transformSync}=require('esbuild')
const filename=require('node:path').resolve(__dirname,'../apps/shared/order-pet-title.ts'),moduleBox={exports:{}}
vm.runInNewContext(transformSync(fs.readFileSync(filename,'utf8'),{format:'cjs',loader:'ts'}).code,{module:moduleBox,exports:moduleBox.exports})
const title=moduleBox.exports.orderPetTitle,known=[{pet_id:'101',pet_name:'同名'},{pet_id:'102',pet_name:'同名'},{pet_id:'103',pet_name:'小栗'}]
assert.equal(title([null],known),'')
assert.equal(title(['999'],known),'')
assert.equal(title(['101','101'],known),'同名')
assert.equal(title(['101','102'],known),'同名（宠物 101）、同名（宠物 102）')
assert.equal(title(['103','999'],known),'小栗 等 2 只')
assert.equal(title(['103','101'],known),'小栗、同名')
console.log('PASS 6 original-order name cases: missing, repeated line, distinct same-name pets, partial authorized labels and exact supplied order.')

const path=require('node:path')

const heldBuild=require('esbuild').buildSync({entryPoints:[require('node:path').resolve(__dirname,'../apps/miniapp/src/workbench/pages/index/hold-row.ts')],bundle:true,write:false,platform:'node',format:'cjs'})
const heldBox={exports:{}};require('node:vm').runInNewContext(heldBuild.outputFiles[0].text,{module:heldBox,exports:heldBox.exports});const presentHeld=heldBox.exports.holdRowLabel
const batch={order_id:'12',settlement_id:'81',settlement_scope:'whole_order',order_amount_version:'1',boarding_ids:[],final_receivable_amount:'67.25'}
const order={order:{store_id:'9',order_id:'12',order_type:'wash_groom'},customer_id:'11',settlements:[batch],items:[{pet_id:'101',item_name:'现场护理'},{pet_id:'102',item_name:'现场护理'}]}
const person={customer_id:'11',customer_name:'本人登记的姓名',pets:known}
const held=(r,o=order,c=person,store='9')=>Object.assign({},presentHeld(r,store,o,c))
assert.equal(held(batch).title,'同名（宠物 101）、同名（宠物 102） · 现场护理');assert.equal(held(batch).customer,person.customer_name)
assert.equal(held({...batch,settlement_id:'91'}).title,'订单 12');assert.equal(held(batch,order,person,'10').title,'订单 12')
assert.equal(held({...batch,order_id:'17'}).customer,'');assert.equal(held(batch,order,{...person,customer_id:'99'}).title,'现场护理')
assert.equal(held({...batch,order_amount_version:'2'}).title,'订单 12');assert.equal(held({...batch,settlement_scope:'boarding_batch'}).customer,'')
const sibling={...batch,settlement_scope:'boarding_batch',boarding_ids:['31']};assert.equal(held(sibling,{...order,order:{...order.order,order_type:'boarding'},settlements:[sibling]}).title,'寄养离店 · 1 只')
const product={...order,order:{...order.order,order_type:'product'},items:[{pet_id:null,item_name:'本店商品'}]};assert.equal(held(batch,product).title,'本店商品')
assert.equal(held({...batch,settlement_id:'missing'},product).glyph,'np-i-receipt')
console.log('PASS original hold card projections: matching order/batch/store/customer, two genuinely distinct same-name pets, missing links and separate boarding batch / product never borrow sibling pets or amounts.')
