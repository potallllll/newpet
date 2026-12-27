'use strict'
// Isolated frontend contract: these are disposable fixture lease objects, not a production media gateway.
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os'),esbuild=require('esbuild')
const ROOT=path.resolve(__dirname,'..'),temp=fs.mkdtempSync(path.join(os.tmpdir(),'newpet-thumb-boundary-'))
;(async()=>{
 const f=path.join(temp,'thumb.cjs');esbuild.buildSync({entryPoints:[path.join(ROOT,'apps/miniapp/src/pages/index/published-thumbnails.ts')],outfile:f,bundle:true,format:'cjs',platform:'node',target:'node22',logLevel:'silent'})
 const {scopedThumbnails}=require(f),q={purpose:'pet-avatar',viewer:'10',store:'41',resource:'5',asset:'88'},used=[]
 const none=scopedThumbnails(null);await none.replace([q],()=>true);A.deepEqual(none.urls.value,{})
 const lease=(s,local='wxfile://tmp/frame')=>{const v={subject:s,local,freed:0,release(){this.freed++}};used.push(v);return v}
 for(const key of ['purpose','viewer','store','resource','asset']){
  const bad=scopedThumbnails({open:async s=>lease({...s,[key]:key==='purpose'?'product-thumbnail':'999'})})
  await bad.replace([q],()=>true);A.deepEqual(bad.urls.value,{});A.equal(used.at(-1).freed,1)
 }
 const remote=scopedThumbnails({open:async s=>lease(s,'https://invalid.example/should-never-render')})
 await remote.replace([q],()=>true);A.deepEqual(remote.urls.value,{});A.equal(used.at(-1).freed,1)
 const allowed=scopedThumbnails({open:async s=>lease(s,'wxfile://tmp/approved-local')});await allowed.replace([q],()=>true);A.equal(allowed.urls.value['5'],'wxfile://tmp/approved-local');allowed.drop('5','old');A.equal(used.at(-1).freed,0);allowed.drop('5','wxfile://tmp/approved-local');A.equal(used.at(-1).freed,1)
 let signal,changed=false;const pending=scopedThumbnails({open:s=>new Promise(r=>signal=()=>r(lease(s)))});const job=pending.replace([q],()=>!changed);changed=true;pending.reset();signal();await job;A.deepEqual(pending.urls.value,{});A.equal(used.at(-1).freed,1)
 let n=0;const invalid=scopedThumbnails({open:async s=>{n++;return lease(s)}});await invalid.replace([{...q,asset:'https://invalid.example/ref'},{...q,purpose:'service_photo'}],()=>true);A.equal(n,0)
 for(const v of used)A.equal(v.freed,1)
 const product=fs.readFileSync(path.join(ROOT,'apps/miniapp/src/pages/index/products.ts'),'utf8'),index=fs.readFileSync(path.join(ROOT,'apps/miniapp/src/pages/index/index.vue'),'utf8')
 for(const source of [product,index])A.ok(!source.includes("'/media/'"),'avatar/product UI must not create an unapproved generic download')
 console.log('PASS thumbnail scope: 0 default transports, all 5 subject fields enforced, local frames only, revoked/stale frames released once, no generic media/download in avatar or product UI.')
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{if(path.dirname(temp)===os.tmpdir()&&path.basename(temp).startsWith('newpet-thumb-boundary-'))fs.rmSync(temp,{recursive:true,force:true})})
