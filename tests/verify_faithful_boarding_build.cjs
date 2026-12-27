// Execute *this checkout's built mp-weixin code* and the handlers named by its actual WXML.
// The event registry and component registration below are host adapters, NOT a native WeChat environment.
'use strict'
const A=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),{createRequire}=require('node:module')
const base=new URL(process.argv[2]);A.equal(base.hostname,'127.0.0.1');A.equal(base.pathname,'/api/v1')
const root=path.resolve(__dirname,'..'),dist=process.env.UNI_OUTPUT_DIR||path.join(root,'apps/miniapp/dist/build/mp-weixin')
const file=path.join(dist,'workbench/pages/index/StaffBoarding.js'),req=createRequire(file)
const calls=[]
global.wx={getSystemInfoSync:()=>({platform:'devtools',SDKVersion:'3.0.0'}),getAppBaseInfo:()=>({language:'zh_CN',SDKVersion:'3.0.0'})}
global.App=global.Page=global.Component=()=>{};global.getApp=()=>({globalData:{}});global.getCurrentPages=()=>[]
const vendor=req('../../../common/vendor.js'),{boardingWork}=req('./boarding.js')
let component; const native={...vendor,o:fn=>fn,p:props=>props}
vm.runInNewContext(fs.readFileSync(file,'utf8'),{require:s=>s==='../../../common/vendor.js'?native:req(s),wx:{createComponent:def=>{component=def}}},{timeout:2000})
async function http(route,method,body,token,client){
 const resp=await fetch(base.href+route,{method,headers:{'Content-Type':'application/json','X-Miniapp-Client':client,...token&&{Authorization:'Bearer '+token}},body:body?JSON.stringify(body):undefined});calls.push([method,route.split('?')[0],resp.status]);A.ok(resp.ok,[method,route,resp.status]);return (await resp.json()).data
}
async function run(){
 const customer=await http('/auth/wechat/exchange','POST',{wx_login_code:'local-owner'},null,'customer')
 const s=await http('/auth/session/switch','POST',{target_context:'staff'},customer.access_token,'customer')
 const api={context:vendor.ref(s.context),call:route=>http(route,'GET',undefined,s.access_token,'staff')}
 const work=boardingWork(api,()=>{},()=>{},()=>{},()=>{}),render=component.setup({work},{emit:()=>{}})
 await work.browse('in_store');A.equal(work.rows.value.length,2)
 const xml=fs.readFileSync(file.replace(/\.js$/,'.wxml'),'utf8'),m=xml.match(/<button wx:for="{{(\w+)}}" wx:for-item="(\w+)"[^>]*class="[^"]*fd-menurow[^"]*" bindtap="{{\2\.(\w+)}}"/)
 A.ok(m,'compiled tap map missing');const bound=render({},[])[m[1]];A.equal(bound.length,2)
 for(let i=0;i<bound.length;i++){
  const id=work.rows.value[i].boarding_id;await bound[i][m[3]]({type:'tap'});A.equal(work.error.value,'');A.equal(work.row.value?.boarding_id,id);A.equal(work.order.value?.boarding_ids.length,2)
  A.ok(Object.values(render({},[])).some(v=>v==='寄养详情'));await work.browse('in_store')
 }
 A.ok(calls.filter(t=>t[0]==='GET'&&/\/staff\/boardings\/\d+$/.test(t[1])&&t[2]===200).length>=4)
 console.log('PASS compiled WXML list handlers open both real siblings + returned original order with a host event-registry adapter, not an IDE or phone receipt.')
}
run().catch(e=>{console.error(e);process.exitCode=1})
