// Run the shipped discovery model against real JSON/Link/session responses. Only uni's HTTP/storage bindings are bridged.
'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os'),esbuild=require('esbuild')
const base=new URL(process.argv[2]); A.equal(base.hostname,'127.0.0.1')
const root=path.resolve(__dirname,'..'),temp=fs.mkdtempSync(path.join(os.tmpdir(),'newpet-feed-client-')),seen=[]
const pause=n=>new Promise(r=>setTimeout(r,n)),store=new Map()
global.uni={getStorageSync:k=>store.get(k),setStorageSync:(k,v)=>store.set(k,v),removeStorageSync:k=>store.delete(k),
 getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),async request({url,method,header,data}){
  A.equal(new URL(url).origin,base.origin);const reply=await fetch(url,{method,headers:{...header,'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)})
  seen.push([method,new URL(url).pathname.replace(/^\/api\/v1/,'')]);return {statusCode:reply.status,header:Object.fromEntries(reply.headers),data:reply.status===204?undefined:await reply.json()}
 }}
async function raw(route,method='GET',body,token,aud='customer',key){const r=await fetch(base.toString().replace(/\/$/,'')+route,{method,headers:{'Content-Type':'application/json','X-Miniapp-Client':aud,...token&&{Authorization:'Bearer '+token},...key&&{'Idempotency-Key':'fh-client-'+key}},body:body===undefined?undefined:JSON.stringify(body)});A.ok(r.ok,[method,route,r.status]);return (await r.json()).data}
async function credential(name){const r=await raw('/auth/wechat/exchange','POST',{wx_login_code:'local-'+name});A.equal(r.state,'authenticated');return r.access_token}
;(async()=>{
 const file=path.join(temp,'feed.cjs');await esbuild.build({stdin:{contents:"export {currentServices} from './apps/miniapp/src/pages/index/current-services';export {currentResultState} from './apps/miniapp/src/pages/index/current-result-state';export {miniapp} from './apps/shared/k2';",resolveDir:root,loader:'ts'},outfile:file,platform:'node',target:'node22',bundle:true,format:'cjs',define:{'import.meta.env':JSON.stringify({VITE_NEWPET_API_BASE:base.toString().replace(/\/$/,'')})},logLevel:'silent'})
 const {currentServices,currentResultState,miniapp}=require(file);
 for(const value of [null,'',0,1,'0','01','18446744073709551616'])A.equal(currentResultState({service_customer_status:'completed',service_result_version:value,service_result_viewed:false}),'invalid')
 for(const viewed of [undefined,null,0,'false'])A.equal(currentResultState({service_customer_status:'completed',service_result_version:'1',service_result_viewed:viewed}),'invalid')
 A.equal(currentResultState({service_customer_status:'completed',service_result_version:'1',service_result_viewed:false}),'unread')
 A.equal(currentResultState({service_customer_status:'completed',service_result_version:'1',service_result_viewed:true}),'read')
 let token=await credential('customer');store.set('newpet:customer:token',token)
 const api=miniapp('customer');await api.boot();A.equal(api.phase.value,'ready')
 const scope={store:'910001',user:api.context.value.platform_user_id,token};let selected=scope
 const pets=await api.all('/customer/pets'),feed=currentServices(api,()=>selected,()=>pets)
 await feed.refresh();A.equal(feed.error.value,'');A.equal(feed.rows.value.length,4);const first=feed.rows.value[0];A.equal(first.kind,'service');A.equal(first.status,'洗护中');A.ok(first.title.includes('K1 豆豆'));A.equal(feed.rows.value.slice(0,3).length,3)
 await feed.next();A.equal(feed.more.value,false);A.equal(feed.rows.value.filter(r=>r.kind==='appointment').length,3);A.equal(seen.filter(x=>x[0]==='POST').length,0)
 const route='/customer/stores/910001/service-records/'+first.id
 const ow=await credential('owner'),employee=(await raw('/auth/session/switch','POST',{target_context:'staff'},ow)).access_token
 const staff=await raw('/staff/service-records/'+first.id,'GET',undefined,employee,'staff')
 await raw('/staff/service-records/'+first.id+'/complete','POST',{service_record_version:staff.service_record_version,post_service_has_new_abnormality:false,service_summary:'本次洗护已完成'},employee,'staff','finish')
 await feed.refresh();const done=feed.rows.value.find(r=>r.id===first.id&&r.kind==='service');A.equal(done?.done,true)
 feed.defer(done.key);A.ok(feed.rows.value.some(r=>r.key===done.key));const fresh=await raw(route,'GET',undefined,token);A.equal(fresh.service_result_viewed,false)
 A.equal(seen.filter(x=>x[0]==='POST').length,0)
 await raw(route+'/viewed','POST',{service_result_version:fresh.service_result_version},token,'customer','view')
 A.equal((await raw(route,'GET',undefined,token)).service_result_viewed,true)
 const second=await credential('customer');A.notEqual(second,token);A.equal((await raw(route,'GET',undefined,second)).service_result_viewed,true)
 await feed.refresh();A.ok(!feed.rows.value.some(r=>r.key===done.key));A.equal((await raw('/customer/stores/910001/orders','GET',undefined,second)).items.some(r=>r.order_id===staff.order_id),true)
 // Resolve a genuine delayed first response after switching scope: no stale items may appear.
 let release,entered;const gate=new Promise(r=>release=r),hasEntered=new Promise(r=>entered=r)
 const delayed={...api,call:async(...args)=>{const real=await api.call(...args);entered();await gate;return real}}
 const other=currentServices(delayed,()=>selected,()=>pets),pending=other.refresh();await hasEntered;selected=null;other.reset();release();await pending;A.deepEqual(other.rows.value,[]);A.equal(other.ready.value,false)
 console.log('PASS real current feed cold start, 3+more, late response after identity reset, unread completed result retained, explicit acknowledgement across sessions, unchanged historical order; listing sends zero POSTs.')
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>fs.rmSync(temp,{recursive:true,force:true}))
