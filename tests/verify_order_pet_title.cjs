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
