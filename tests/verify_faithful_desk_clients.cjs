'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os'),build=require('esbuild')
const base=new URL(process.argv[2]);A.equal(base.hostname,'127.0.0.1')
const root=path.resolve(__dirname,'..'),temp=fs.mkdtempSync(path.join(os.tmpdir(),'newpet-desk-read-'))
const pause=n=>new Promise(r=>setTimeout(r,n)),calls=[]
async function http(route,method='GET',body,token,aud='staff'){
 const u=new URL(base.toString().replace(/\/$/,'')+route)
 const r=await fetch(u,{method,headers:{'Content-Type':'application/json','X-Miniapp-Client':aud,...token&&{Authorization:'Bearer '+token}},body:body===undefined?undefined:JSON.stringify(body)})
 A.ok(r.ok,[method,route,r.status]);return (await r.json()).data
}
;(async()=>{
 const file=path.join(temp,'desk.cjs');build.buildSync({stdin:{contents:"export {deskPresentation} from './apps/miniapp/src/workbench/pages/index/desk-present';export {ref} from 'vue'",resolveDir:root,loader:'ts'},platform:'node',target:'node22',bundle:true,format:'cjs',outfile:file,logLevel:'silent'})
 const {ref,deskPresentation}=require(file),s=await http('/auth/wechat/exchange','POST',{wx_login_code:'local-owner'},null,'customer')
 const verified=await http('/auth/session/switch','POST',{target_context:'staff'},s.access_token,'customer'),token=verified.access_token
 const snapshot=await http('/staff/workbench','GET',undefined,token),desk=ref(null),scope=ref(verified.context),phase=ref('ready'),identity=()=>scope.value?[scope.value.platform_user_id,scope.value.staff_context.store_id,scope.value.staff_context.staff_id].join(':'):''
 const api={phase,context:scope,call:async route=>{calls.push(route);return http(route,'GET',undefined,token)}},model=deskPresentation(api,desk,identity);desk.value=snapshot
 for(let i=0;i<120&&(model.regular.value.length!==1||model.petNames.value.length!==2||Object.keys(model.facts.value).length!==2);i++)await pause(30)
 A.equal(model.regular.value.length,1);A.equal(model.fact(model.regular.value[0]).amount,'45.00')
 A.ok(model.issues.value.some(e=>e.kind==='settlement'&&model.fact(e).type==='held'))
 A.ok(model.issues.value.some(e=>e.kind==='boarding'));A.equal(model.issues.value.some(e=>e.kind==='settlement'&&model.fact(e).type==='regular'),false)
 A.equal(model.activeCount.value,2);A.deepEqual(new Set(model.petNames.value),new Set(['云团','煤球']))
 scope.value=null;A.deepEqual(model.facts.value,{});A.deepEqual(model.petNames.value,[]);A.equal(model.activeCount.value,0);A.deepEqual(model.issues.value,[]);A.deepEqual(model.regular.value,[])
 A.ok(calls.some(r=>r.startsWith('/staff/orders/')));console.log('PASS actual canonical due/hold scope, distinct receipt amounts, no doubled settlement, two actual boarding names and cleared projection at identity loss; overview issued GET only.')
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{if(path.dirname(temp)===os.tmpdir()&&path.basename(temp).startsWith('newpet-desk-read-'))fs.rmSync(temp,{recursive:true,force:true})})
