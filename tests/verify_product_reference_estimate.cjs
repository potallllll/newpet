'use strict'
// Pure display math. Arbitrary precision expected values; no write, token or formal ledger in this module.
const A=require('node:assert/strict'),path=require('node:path'),vm=require('node:vm'),{buildSync}=require('esbuild')
const box={exports:{}},filename=path.resolve(__dirname,'../apps/miniapp/src/pages/index/product-estimate.ts')
vm.runInNewContext(buildSync({entryPoints:[filename],bundle:true,platform:'node',format:'cjs',write:false}).outputFiles[0].text,{module:box,exports:box.exports})
const {referenceLine:f,referenceTotal:sum,nextRequestedQuantity:step}=box.exports
A.equal(f('0.10',3),'0.30');A.equal(f('0.20','2'),'0.40');A.equal(sum([f('0.10',3),f('0.20',2)]),'0.70')
A.equal(f('0.00',2),'0.00');A.equal(sum(['0.00','0.00']),'0.00')
for(const val of ['',null,undefined,'unknown','1','-1.00','0.123','00.10',NaN,0.2])A.equal(f(val,1),null)
for(const q of [0,'0','01',-1,'2.1',2147483648,'3e2',NaN,null])A.equal(f('1.00',q),null)
const cents=9999999999999999999n*2147483647n,word=String(cents)
A.equal(f('99999999999999999.99','2147483647'),word.slice(0,-2)+'.'+word.slice(-2))
A.equal(sum(['100000000000000000.01','0.09']),'100000000000000000.10');A.equal(sum(['bogus']),null);A.equal(sum(['1.0']),null);A.equal(sum(['-1.00']),null);A.equal(sum([]),null);A.equal(sum([null,'1.00']),null)
A.equal(step(1,-1),null);A.equal(step('01',1),null);A.equal(step(2147483647,1),null);A.equal(step(2,1),'3')
console.log('PASS exact reference estimates and bounded quantity changes; unavailable is not zero, no floating rounding or implied settlement.')
