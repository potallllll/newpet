// Pure math and native-callback adapter; synthetic coordinates, not a WeChat/device result.
const assert=require('node:assert/strict'),es=require('esbuild'), Module=require('node:module'),path=require('node:path')
const out=es.buildSync({entryPoints:[path.join(__dirname,'../apps/shared/nearby-store.ts')],platform:'node',format:'cjs',bundle:true,write:false})
const m=new Module(__filename);m._compile(out.outputFiles[0].text,__filename+'.geo');const {nearestShop,locateStore,metres,validPoint}=m.exports
const p={latitude:30,longitude:104},pin=(id,lat,lng)=>({store_id:id,store_gcj02_latitude:lat,store_gcj02_longitude:lng})
const ns=d=>pin('1',30+(d/6371008.8)*180/Math.PI,104)
async function main(){
 for(const [a,b] of [[0,0],[91,10],[2,181],[null,30],['30',104],[NaN,20],[30,Infinity]])assert.equal(validPoint(a,b),false)
 assert.equal(nearestShop(p,[ns(5000)]).id,'1');assert.equal(nearestShop(p,[ns(5000.001)]).kind,'outside')
 assert.ok(metres({latitude:0,longitude:179.99},{latitude:0,longitude:-179.99})<2300)
 assert.equal(nearestShop(p,[ns(6),pin('2',30,104),pin('3',null,null)]).id,'2')
 assert.equal(nearestShop(p,[ns(6),{...ns(6),store_id:'2'}]).kind,'ambiguous')
 assert.equal(nearestShop(p,[pin('1',undefined,null)]).kind,'outside')
 let locs=0,auths=0,allow=true,privacy=false,live=true,delay=false,release;const host={
  getSetting:o=>o.success({authSetting:{'scope.userLocation':allow}}),getPrivacySetting:o=>o.success({needAuthorization:privacy}),
  requirePrivacyAuthorize:o=>{auths++;if(!allow)o.fail();else o.success({})},
  getLocation:o=>{locs++;assert.equal(o.type,'gcj02');delay?release=()=>o.success(p):allow?o.success({...p,accuracy:8}):o.fail({})}}
 assert.equal((await locateStore([ns(10)],false,()=>live,host)).kind,'found')
 allow=false;privacy=true;assert.equal((await locateStore([ns(10)],false,()=>live,host)).kind,'cancelled');assert.equal(locs,1);assert.equal(auths,0)
 assert.equal((await locateStore([ns(10)],true,()=>live,host)).kind,'unavailable');assert.equal(auths,1);assert.equal(locs,1)
 privacy=false;allow=true;delay=true;const waiting=locateStore([ns(10)],true,()=>live,host);await new Promise(r=>setImmediate(r));live=false;release();assert.equal((await waiting).kind,'cancelled')
 assert.equal((await locateStore([ns(10)],true,()=>true,{...host,getLocation:o=>o.success({...p,accuracy:6000})})).kind,'invalid')
 assert.equal((await locateStore([],true,()=>true,{})).kind,'unavailable')
 // Accelerate only the timer clock (not the function under test). A late success cannot replace a timeout.
 const original=setTimeout;let late;global.setTimeout=(cb,ms,...args)=>original(cb,ms===10000?5:ms,...args)
 try{const res=await locateStore([ns(100)],true,()=>true,{...host,getLocation:o=>{late=o.success}})
 assert.equal(res.kind,'unavailable');late(p);assert.equal(res.kind,'unavailable')}finally{global.setTimeout=original}
 console.log('PASS GCJ-02 math/boundary, invalid pins, ordering/ties, preauthorization, privacy refusal, inaccurate fix, timeout, obsolete response.')
}
main().catch(e=>{console.error(e);process.exitCode=1})
