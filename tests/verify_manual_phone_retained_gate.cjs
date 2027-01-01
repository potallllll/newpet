'use strict'
// Drive the shipped component's WXML input/tap bindings in a retained Vue
// instance against the real customer page and a loopback Spring fixture.
// This is a native-output contract harness, not a WeChat device/IDE.
const A=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'),vm=require('node:vm')
const {createRenderer,h,nextTick,ref,watch,proxyRefs}=require('vue')
const {mount,calls}=require('./verify_k2_clients.cjs')
const out=path.resolve(process.argv[3]),old=process.argv[4]==='baseline'
const wxml=fs.readFileSync(path.join(out,'components/K2Login.wxml'),'utf8')
const parent=fs.readFileSync(path.join(out,'pages/index/index.wxml'),'utf8')
A.match(parent,/<k2-login\b[^>]*\bbindenterPhone=/)
const input=wxml.match(/<input\b[^>]*aria-label="顾客手机号"[^>]*>/)[0],button=wxml.match(/<button\b[^>]*>录入并绑定<\/button>/)[0]
const field=(tag,name)=>tag.match(new RegExp(' '+name+'="{{([a-zA-Z0-9_]+)}}"'))?.[1]
let sfc,renderGate,submitted,setupCount=0,renderData
const shell=createRenderer({createElement:()=>({}),createText:()=>({}),createComment:()=>({}),insert(){},remove(){},patchProp(){},setText(){},setElementText(){},parentNode(){return null},nextSibling(){return null}})
const vendor={defineComponent:s=>s,ref,watch,t:String,e:(...args)=>Object.assign({},...args),o:fn=>fn,
 _export_sfc:(s,pairs)=>{renderGate=new Map(pairs).get('render');return s}}
vm.runInNewContext(fs.readFileSync(path.join(out,'components/K2Login.js'),'utf8'),{require:p=>{if(p==='../common/vendor.js')return vendor;A.match(p,/k2.css/);return {}},wx:{createComponent:s=>sfc=s}})
function makeEvent(tag,data,value){const key=field(tag,'data-prompt');const gen=key?data[key]:undefined
 return {currentTarget:{dataset:gen===undefined?{}:{prompt:gen}},detail:{value}}}
function inputValue(v,event){const data=renderData;data[field(input,'bindinput')](event??makeEvent(input,data,v))}
async function click(event){const data=renderData;submitted=undefined;data[field(button,'bindtap')](event??makeEvent(button,data));await submitted;await nextTick()}
async function main(){
 const pageMount=await mount('customer'),page=pageMount.page
 const original=global.uni.login;global.uni.login=async()=>({code:'local-join'})
 let lastEmit
 const component={...sfc,setup(props,ctx){setupCount++
   const bindings=proxyRefs(sfc.setup(props,ctx))
   return ()=>{renderData=renderGate({$emit:ctx.emit},[],props,bindings,{},{});return h('view')}
 }}
 const app=shell.createApp({render:()=>h(component,{phase:page.api.phase.value,message:page.api.message.value,busy:page.api.authBusy.value,prompt:page.api.authPrompt.value,cancelPending:false,compact:false,
   onEnterPhone:(mobile,gen)=>{lastEmit=gen;submitted=page.enterPhone(mobile,gen)}})})
 app.mount({})
 const count=()=>calls.filter(x=>x[0]==='POST'&&x[1].endsWith('/auth/wechat/enter-phone')).length
 try{
  const start=page.api.authPrompt.value
  await page.login();await nextTick();A.equal(page.api.phase.value,'phone');A.notEqual(page.api.authPrompt.value,start)
  A.equal(setupCount,1)
  if(old){
   inputValue('19900000004');await nextTick();await click()
   A.equal(lastEmit,start);A.notEqual(lastEmit,page.api.authPrompt.value);A.equal(count(),0)
   console.log('REPRO retained R66 native output: real rendered tap emitted mount generation; current page rejected it; zero POST.')
   return
  }
  const oldTap=makeEvent(button,renderData),oldInput=makeEvent(input,renderData,'19900000004')
  inputValue('19900000004');await nextTick();A.equal(renderData[field(input,'value')],'19900000004')
  await page.signOut();await page.login();await nextTick();A.equal(page.api.phase.value,'phone');A.equal(setupCount,1)
  A.equal(renderData[field(input,'value')],'')
  inputValue('',oldInput);await nextTick();A.equal(renderData[field(input,'value')],'')
  await click(oldTap);A.equal(lastEmit,undefined);A.equal(count(),0)
  inputValue('123');await nextTick();await click();A.match(page.api.message.value,/11位/);A.equal(count(),0)
  inputValue('19900000001');await nextTick();await click();A.equal(count(),1);A.match(page.api.message.value,/此号码不可/)
  inputValue('19900000004');await nextTick();await click();A.equal(count(),2)
  A.equal(lastEmit!==start,true);A.equal(page.api.context.value.phone_status,'self_reported');A.equal(page.api.context.value.staff_context,null)
  const id=page.api.context.value.platform_user_id
  await page.signOut();await page.login();A.equal(page.api.context.value.platform_user_id,id);A.equal(count(),2)
  console.log('PASS retained native output: stale field/tap ignored; draft cleared on session rotation; fresh invalid input zero POST; duplicate refused, success, same-ID re-login.')
 } finally {global.uni.login=original;app.unmount();pageMount.unmount()}
}
main().catch(e=>{console.error(e.stack||e.message);process.exitCode=1})
