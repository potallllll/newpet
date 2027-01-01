'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),{transformSync}=require('esbuild')
const name=require('node:path').join(__dirname,'../apps/miniapp/src/workbench/pages/index/coupon-template-terms.ts'),box={exports:{}}
vm.runInNewContext(transformSync(fs.readFileSync(name,'utf8'),{format:'cjs',loader:'ts'}).code,{module:box,exports:box.exports})
const same=box.exports.sameTemplateTerms,a={coupon_type:'percentage_discount',discount_rate:'0.90',minimum_spend:'80.00',max_discount_amount:'11.00',validity_days:30,applicable_scope:{business_types:['wash','product'],sku_ids:['20','18']}}
const copy=()=>JSON.parse(JSON.stringify(a));A.ok(same(a,copy()));A.ok(same(a,{...copy(),discount_rate:'0.9',applicable_scope:{business_types:['product','wash'],sku_ids:['18','20']}}))
for(const diff of [{discount_rate:'0.91'},{discount_rate:0.9},{discount_rate:'9e-1'},{discount_rate:'0.90001'},{minimum_spend:'8.00'},{max_discount_amount:'110.00'},{validity_days:31},{applicable_scope:{business_types:['wash','product'],sku_ids:['20','20']}},{applicable_scope:{business_types:['wash','product']}},{applicable_scope:{business_types:['wash','groom'],sku_ids:['18','20']}}])A.equal(same(a,{...copy(),...diff}),false)
console.log('PASS 12 template receipt terms: exact money/rules, equivalent legal rate and reordered scope without floating point, mismatches remain unresolved.')
