'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),{scan,instrument}=require('./fidelity-control-source.cjs')
const ROOT=path.resolve(__dirname,'..'),base='apps/miniapp/src',src=['apps/shared/login.html','apps/shared/message-center.html',...fs.readdirSync(path.join(ROOT,base),{recursive:true}).filter(n=>n.endsWith('.vue')).map(n=>base+'/'+n.split(path.sep).join('/'))]
const registry=new Map()
let native=0
for(const file of src){
 const doc=fs.readFileSync(path.join(ROOT,file),'utf8');A.ok(!doc.includes('data-newpet-qa'), 'probes must not ship in '+file)
 const before=scan(file,doc),after=instrument(file,doc,registry);native+=(after.match(/ data-newpet-qa="/g)||[]).length
 A.deepEqual(scan(file,after).map(x=>x.id+'-'+x.occurrence),before.map(x=>x.id+'-'+x.occurrence),'injection must not alter any native binding, handler or guard')
}
A.equal(native,registry.size);A.ok(registry.size>500)
const sample='<button @click="save">A</button><button @click="save">B</button><input v-model="answer"/><button @click="save" v-if="owner">C</button>'
const temp=new Map(),annotated=instrument('fixture.html',sample,temp),items=[...temp.values()]
A.equal(items.length,4);A.equal(new Set(items.map(x=>x.ref)).size,4);A.ok(annotated.includes('data-newpet-qa='))
const primary=scan('fixture.html',sample);A.equal(primary[0].id,primary[1].id);A.notEqual(primary[0].occurrence,primary[1].occurrence);A.notEqual(primary[0].id,primary[3].id)
A.deepEqual(temp.get(primary[2].id+'-1').eligibleEvents,['change','input']);A.deepEqual(temp.get(primary[0].id+'-1').eligibleEvents,['click'])
const shared=items.find(x=>x.tag==='input');A.equal(shared.fileSHA,crypto.createHash('sha256').update(sample).digest('hex'))
const dist=path.join(ROOT,'apps/miniapp/dist/build/mp-weixin')
if(fs.existsSync(dist))for(const rel of fs.readdirSync(dist,{recursive:true}).filter(n=>/\.(?:wxml|wxss|js)$/i.test(n)))A.ok(!fs.readFileSync(path.join(dist,rel),'utf8').includes('data-newpet-qa'), 'probes must not enter real compiled output')
console.log('PASS verified source provenance without shipping markers: '+native+' native control occurrences, stable bindings/guards/duplicate ordinals, event-type filtering, source hashes and clear native build.')
