// Native-like Vue DOM for visual comparison. It is not a WeChat IDE / phone receipt.
// Never connects to the cloud server: API, browser, debugging and proxy all bind loopback.
'use strict'
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),http=require('node:http'),cp=require('node:child_process'),crypto=require('node:crypto')
const A=require('node:assert/strict'),{parse,compileScript,compileStyle}=require('@vue/compiler-sfc'),{build}=require('esbuild')
const root=path.resolve(__dirname,'..'), base=new URL(process.argv[2]), nap=ms=>new Promise(r=>setTimeout(r,ms)), traffic=[],shots=[]
A.equal(base.protocol,'http:');A.equal(base.hostname,'127.0.0.1');A.equal(base.pathname,'/api/v1')
const read=p=>fs.readFileSync(path.resolve(root,p),'utf8'), text=s=>JSON.stringify(s)
const parts=['apps/shared/newpet-theme.css','apps/shared/k2.css','apps/shared/newpet-ui.css','apps/shared/newpet-fidelity.css'].map(read)
const output=process.env.UI_SCREENSHOT_DIR?path.resolve(process.env.UI_SCREENSHOT_DIR):null
if(output)fs.mkdirSync(output,{recursive:true})
// No control values, usernames, invite codes, headers or query strings in the trace.
const actions=[],domEvents=[],controlRegistry=new Map(),touchedSources=new Map(),presentedSources=new Map(),layouts=[]
let scenarioPassed=false
let srv,chrome,cdp,profile
async function run(){
 const entry=`import {createApp} from 'vue';
 import Customer from './apps/miniapp/src/pages/index/index.vue';import Entry from './apps/miniapp/src/workbench/pages/entry/index.vue';import Staff from './apps/miniapp/src/workbench/pages/index/index.vue';
 const path=location.pathname,query=Object.fromEntries(new URLSearchParams(location.search));window.failures=[];
 window.uni={getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),getStorageSync:k=>JSON.parse(localStorage.getItem(k)||'null'),setStorageSync:(k,v)=>localStorage.setItem(k,JSON.stringify(v)),removeStorageSync:k=>localStorage.removeItem(k),login:async()=>({code:sessionStorage.actor||'local-new'}),showToast:()=>{},reLaunch:async({url})=>location.assign(url),
 async request({url,method,header,data}){const u=new URL(url);if(u.hostname!=='127.0.0.1')throw Error('network isolation');
 if(sessionStorage.offline==='on')throw Error('test offline');const pause=sessionStorage.lag;if(pause&&u.pathname.endsWith(pause)){sessionStorage.removeItem('lag');await new Promise(ok=>setTimeout(ok,1800))}const r=await fetch(u.pathname+u.search,{method,headers:{...header,'Content-Type':'application/json'},body:method==='GET'?undefined:JSON.stringify(data)});if(window.holdReceipt&&u.pathname.endsWith(window.holdReceipt)){window.waitingReceipt=true;for(let n=0;window.holdReceipt&&n<160;n++)await new Promise(resolve=>setTimeout(resolve,100));window.waitingReceipt=false}if(sessionStorage.losePetList==='on'&&u.pathname.endsWith('/customer/pets')&&method==='GET'&&r.status===200){sessionStorage.removeItem('losePetList');throw Error('deliberately lost live pet list receipt')}if(sessionStorage.loseCancel==='on'&&u.pathname.endsWith('/rebind/cancel')&&r.status===204){sessionStorage.removeItem('loseCancel');throw Error('intentional loss after real 204')}return {statusCode:r.status,header:Object.fromEntries(r.headers),data:r.status===204?undefined:await r.json()}}};
 if(sessionStorage.r66GpsMode){window.wx={getSetting:o=>o.success({authSetting:{'scope.userLocation':true}}),getPrivacySetting:o=>o.success({needAuthorization:false}),getLocation:o=>{window.geoCalls=(window.geoCalls||0)+1;o.success({latitude:sessionStorage.r66GpsMode==='far'?39:30,longitude:104,accuracy:6})}}}
 const app=createApp(path.includes('/entry/')?Entry:path.includes('/workbench/')?Staff:Customer);app.config.errorHandler=e=>window.failures.push(e.name);app.mount('#app');window.onUiLoad?.(query);window.onUiShow?.();`
 const refundFixture=process.env.UI_DESIGN_SCENARIO==='refund-local-real'
 const localFeatureEnv=refundFixture?{VITE_NEWPET_LOCAL_REFUND_READING:'true',VITE_NEWPET_LOCAL_REFUND_POSTING:'true'}:{}
 const bundle=await build({stdin:{contents:entry,resolveDir:root,sourcefile:'ui-entry.ts'},bundle:true,write:false,platform:'browser',format:'iife',loader:{'.ts':'ts'},define:{'import.meta.env.VITE_NEWPET_API_BASE':text(base.href),'import.meta.env':JSON.stringify(localFeatureEnv),'process.env.NODE_ENV':'"production"','__VUE_OPTIONS_API__':'true','__VUE_PROD_DEVTOOLS__':'false','__VUE_PROD_HYDRATION_MISMATCH_DETAILS__':'false'},plugins:[{name:'ui-bridge',setup(b){
 b.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'lifecycles',namespace:'local'}))
 b.onLoad({filter:/.*/,namespace:'local'},()=>({contents:'export const onLoad=f=>window.onUiLoad=f,onShow=f=>window.onUiShow=f,onHide=()=>{},onUnload=()=>{},onShareAppMessage=()=>{};'}))
 b.onLoad({filter:/\.vue$/},arg=>{
  const file=arg.path,id=crypto.createHash('sha256').update(path.relative(root,file)).digest('hex').slice(0,8),dir=path.dirname(file)
  const annot=(name,doc)=>output?require('./fidelity-control-source.cjs').instrument(path.relative(root,name).replaceAll('\\','/'),doc,controlRegistry):doc
  const document=fs.readFileSync(file,'utf8')
  const raw=annot(file,document).replace(/<template src="([^"]+)"><\/template>/g,(_,s)=>{const name=path.resolve(dir,s);return '<template>'+annot(name,fs.readFileSync(name,'utf8'))+'</template>'})
  const {descriptor:d,errors}=parse(raw,{filename:file});A.deepEqual(errors,[])
  const scoped=d.styles.some(s=>s.scoped)
  for(const s of d.styles){if(s.src)continue;const source=s.content.replace(/@import\s+["'][^"']+["'];/g,'');const style=compileStyle({source,filename:file,id:'data-v-'+id,scoped:!!s.scoped});A.deepEqual(style.errors,[]);parts.push(style.code)}
  const script=compileScript(d,{id,inlineTemplate:true,templateOptions:{scoped,compilerOptions:{isCustomElement:t=>['view','text','picker','image','scroll-view','slider','switch','radio','radio-group','checkbox','checkbox-group','block'].includes(t)}}})
  return {contents:script.content.replace('export default','const UiComponent=')+(scoped?'\nUiComponent.__scopeId="data-v-'+id+'";':'')+'\nexport default UiComponent;',loader:'ts',resolveDir:dir}
 })
 }}]})
 const nativeCSS=parts.join('\n').replace(/(^|[\n}])\s*page\s*\{/g,'$1html {').replace(/(\d*\.?\d+)rpx\b/g,'calc($1 * 100vw / 750)')
 const html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>body{margin:0}view,picker,scroll-view,block{display:block}button,input,textarea{font-family:inherit}text{display:inline}'+nativeCSS+'</style><div id="app"></div><script src="/miniapp.js"></script></html>'
 srv=http.createServer(async(req,res)=>{try{
  if(req.url.startsWith('/api/v1/')){const a=[];for await(const c of req)a.push(c);const body=Buffer.concat(a),h={'Content-Type':'application/json'};for(const k of ['authorization','x-miniapp-client','idempotency-key','if-match','x-http-method-override'])if(req.headers[k])h[k]=req.headers[k];
   const r=await fetch(base.origin+req.url,{method:req.method,headers:h,body:body.length?body:undefined});traffic.push([req.method,new URL(req.url,base).pathname,r.status]);for(const k of ['content-type','x-request-id','cache-control','link'])if(r.headers.has(k))res.setHeader(k,r.headers.get(k));res.statusCode=r.status;res.end(Buffer.from(await r.arrayBuffer()))}
  else if(req.url==='/miniapp.js')res.writeHead(200,{'Content-Type':'text/javascript'}).end(bundle.outputFiles[0].contents)
  else res.writeHead(200,{'Content-Type':'text/html;charset=utf-8','Content-Security-Policy':"default-src 'self';style-src 'unsafe-inline';img-src 'self' data:;connect-src 'self'"}).end(html)
 }catch{res.writeHead(502).end()}})
 await new Promise((ok,no)=>srv.once('error',no).listen(0,'127.0.0.1',ok))
 const origin='http://127.0.0.1:'+srv.address().port
 profile=fs.mkdtempSync(path.join(os.tmpdir(),'newpet-ui-layout-'))
 const exe=process.env.UI_CHROME_BIN||(process.platform==='win32'?'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe':'chromium')
 chrome=cp.spawn(exe,['--headless=new','--disable-component-update','--disable-background-networking','--disable-extensions','--disable-sync','--no-first-run','--disable-default-apps','--disable-gpu','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','pipe'],windowsHide:true})
 let startupLog='',startupError='',probeState='no port file'
 chrome.stderr.on('data',chunk=>{if(!targets&&startupLog.length<4000)startupLog=(startupLog+chunk.toString()).slice(0,4000)})
 chrome.on('error',e=>{startupError=e.code||e.name})
 const port=path.join(profile,'DevToolsActivePort');let targets
 const deadline=Date.now()+12000
 while(!targets&&Date.now()<deadline){
  if(chrome.exitCode!==null||chrome.signalCode||startupError)break
  if(fs.existsSync(port)){probeState='invalid port';const p=fs.readFileSync(port,'utf8').split('\n')[0];if(/^\d{1,5}$/.test(p)&&Number(p)>0&&Number(p)<=65535){try{const r=await fetch('http://127.0.0.1:'+p+'/json/list',{signal:AbortSignal.timeout(Math.max(1,Math.min(500,deadline-Date.now())))});probeState='http '+r.status;if(r.ok){const list=await r.json();probeState='no page';if(Array.isArray(list)&&list.some(x=>x.type==='page'&&x.webSocketDebuggerUrl))targets=list}}catch(e){probeState=e.name}}}}
  if(!targets)await nap(75)
 }
 if(!targets){const detail=startupLog.split('\n').filter(x=>/sandbox|zygote|namespace|fatal|permission|error:/i.test(x)).slice(0,8).join('\n').replaceAll(profile,'<disposable-profile>').replace(/(?:https?|wss?):\/\/[^\s]+/g,'<url>').slice(0,1800);console.error('Chrome startup evidence',JSON.stringify({exe:path.basename(exe),exit:chrome.exitCode,signal:chrome.signalCode,spawnError:startupError,probeState,detail}))}
 A.ok(targets,'Chrome DevTools did not become ready')
 cdp=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);await new Promise((ok,no)=>{cdp.onopen=ok;cdp.onerror=no})
 let seq=0;const queue=new Map()
 cdp.onmessage=e=>{const v=JSON.parse(e.data);if(v.id&&queue.has(v.id)){queue.get(v.id)(v);queue.delete(v.id)}
  if(v.method==='Runtime.bindingCalled'&&v.params?.name==='newpetEvidenceEvent'){
   try{const m=JSON.parse(v.params.payload);if(domEvents.length<12000&&/^(click|input|change|getphonenumber|confirm|submit|error)$/.test(m.event)&&/^[a-z0-9./:-]{1,220}$/.test(m.path)&&/^\/[a-zA-Z0-9/-]{1,80}$/.test(m.route))
     {const candidate=typeof m.source==='string'?controlRegistry.get(m.source):undefined;const source=m.targetVisible===true&&m.enabled===true&&candidate?.eligibleEvents.includes(m.event)?candidate:undefined;if(source)touchedSources.set(source.ref,source)
      domEvents.push({step:domEvents.length+1,event:m.event,path:m.path,route:m.route,targetVisible:m.targetVisible===true,enabled:m.enabled===true,hostEventTrusted:m.trusted===true,afterHttp:traffic.length,...(source?{source:source.ref}:{})})}}catch{}
  }}
 const send=(method,params={})=>new Promise(ok=>{const id=++seq;queue.set(id,ok);cdp.send(JSON.stringify({id,method,params}))})
 const ev=async x=>{const r=await send('Runtime.evaluate',{expression:x,returnByValue:true,awaitPromise:true});if(r.result?.exceptionDetails)throw Error('browser expression failed: '+r.result.exceptionDetails.text);return r.result.result.value}
 const visit=async rel=>{await send('Page.navigate',{url:origin+rel});await nap(550)}
 const present=s=>'Array.from(document.querySelectorAll("button")).find(b=>b.getClientRects().length&&!b.disabled&&(b.textContent.trim()==='+text(s)+'||b.getAttribute("aria-label")==='+text(s)+'||b.querySelector(".fd-menu-name")?.textContent.trim()==='+text(s)+'))'
 const wait=async expr=>{for(let i=0;i<100;i++){try{if(await ev('Boolean('+expr+')'))return}catch{}await nap(75)}throw Error('Expected '+expr+'; visible: '+(await ev('document.body.innerText')).slice(0,800))}
 const pointerMode=process.env.UI_POINTER_INPUT==='1'
 const click=async (s,target,verifyTarget=false)=>{const r=target||present(s);await wait(r);const from=traffic.length,fromEvents=domEvents.length
  // If a live reflow was observed, wait for the *same* real control to settle before issuing one pointer pair.
  // Never repeat the action after dispatch, including on verification failure.
  let expectedRef=''
  if(verifyTarget&&pointerMode){
   await ev(r+'.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"})')
   let last='',stable=0
   for(let i=0;i<45&&stable<3;i++){const frame=await ev('(()=>{const e='+r+';if(!e||e.disabled)return null;const b=e.getBoundingClientRect();return [Math.round(b.x),Math.round(b.y),Math.round(b.width),Math.round(b.height),e.getAttribute("data-newpet-qa")||""]})()')
    const key=JSON.stringify(frame);stable=frame&&key===last?stable+1:0;last=key;if(stable>=3){expectedRef=frame[4];break}await nap(75)}
   A.equal(stable,3,'actual actionable control did not settle: '+s)
   // Capture before the application's handler can synchronously navigate or unmount the target.
   await ev('(()=>{const e='+r+';window.__newpetStrictClickSeen=false;e.addEventListener("click",x=>{if(x.isTrusted)window.__newpetStrictClickSeen=true},{once:true,capture:true})})()')
  }
  if(!expectedRef&&output)expectedRef=await ev('('+r+')?.getAttribute("data-newpet-qa")||""')
  if(pointerMode){
   await ev(r+'.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"})');await nap(55)
   const point=await ev('(()=>{const e='+r+';if(!e||e.disabled)return null;const b=e.getBoundingClientRect(),l=Math.max(0,b.left),t=Math.max(0,b.top),w=Math.min(innerWidth,b.right)-l,h=Math.min(innerHeight,b.bottom)-t;if(w<1||h<1)return null;for(const fy of [.5,.25,.75,.1,.9])for(const fx of [.5,.25,.75]){const x=l+w*fx,y=t+h*fy,n=document.elementFromPoint(x,y);if(n&&e.contains(n))return {x,y}}return null})()')
   A.ok(point,'enabled control has no unobstructed viewport hit point: '+s)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',...point,button:'left',buttons:1,clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',...point,button:'left',buttons:0,clickCount:1})
  }else await ev(r+'.click()')
  await nap(260)
  if(verifyTarget&&pointerMode){
   A.equal(await ev('window.__newpetStrictClickSeen'),true,'dispatched pointer did not click the intended control: '+s)
   if(output){A.ok(expectedRef&&controlRegistry.has(expectedRef),'missing signed expected source');A.ok(domEvents.slice(fromEvents).some(e=>e.event==='click'&&e.source===expectedRef&&e.hostEventTrusted),'no trusted click from exact control: '+s)}
  }
  // With evidence enabled, a dispatched pointer is not itself a receipt. No values or typed content are recorded.
  const delivered=output?domEvents.slice(fromEvents).some(e=>e.event==='click'&&(!pointerMode||e.hostEventTrusted)&&(!expectedRef||e.source===expectedRef)):false
  actions.push({step:actions.length+1,label:s,firstHttpIndex:from,throughHttpIndex:traffic.length,eventDelivered:delivered,inputMode:pointerMode?'chromium-pointer':'source-dom-click'})
 }
 const viewHeights={320:568,375:812,430:932};const viewport=async width=>{await send('Emulation.setDeviceMetricsOverride',{width,height:viewHeights[width]||844,deviceScaleFactor:1,mobile:true});await nap(75)}
 async function snap(name,width=375,scrollSelector){
  await viewport(width);await wait('document.querySelector(".np-shell")');if(scrollSelector){const q='document.querySelector('+JSON.stringify(scrollSelector)+')';await wait(q);await ev(q+'.scrollIntoView({block:"center"})')}else await ev('scrollTo(0,0)');await nap(130)
  const r=await ev(`(()=>({vw:innerWidth,screen:document.documentElement.scrollWidth,roleErrors:window.failures,background:getComputedStyle(document.documentElement).backgroundColor,visibleControls:[...document.querySelectorAll("button,input,picker,textarea")].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().width>0).map(e=>[e.tagName,e.getBoundingClientRect().width,e.getBoundingClientRect().height]),focused:document.activeElement?.tagName}))()`)
  A.deepEqual(r.roleErrors,[],name);A.equal(r.background,'rgb(247, 243, 237)',name);A.ok(r.screen<=width+1,name+' overflow: '+r.screen+'/'+width)
  const bad=r.visibleControls.filter(x=>x[1]<43.95||x[2]<43.95);A.deepEqual(bad,[],name+' 44px hit area')
  shots.push({name,width,height:viewHeights[width]||844,controls:r.visibleControls.length,overflow:r.screen-width,background:r.background})
  if(output){
   // Only source IDs and aggregate layout flags: never save form text, values, user IDs, cookies or query strings.
   const layout=await ev(`(()=>{const r=new Map();for(const e of document.querySelectorAll('[data-newpet-qa]')){
     const b=e.getBoundingClientRect();if(!e.getClientRects().length||b.width<=0||b.height<=0||getComputedStyle(e).visibility==='hidden')continue
     const ref=e.getAttribute('data-newpet-qa'),v=r.get(ref)||{ref,enabled:false,visibleHit:false};const attr=e.getAttribute('disabled'),on=!e.disabled&&(attr===null||attr==='false')&&e.getAttribute('aria-disabled')!=='true';v.enabled||=on
     const l=Math.max(b.left,0),t=Math.max(b.top,0),w=Math.min(b.right,innerWidth)-l,h=Math.min(b.bottom,innerHeight)-t
     if(on&&w>1&&h>1&&!v.visibleHit){for(const f of [.5,.2,.8]){const item=document.elementFromPoint(l+w*.5,t+h*f);if(item&&e.contains(item)){v.visibleHit=true;break}}}
     r.set(ref,v)
   }return [...r.values()]})()`);for(const rec of layout){const src=controlRegistry.get(rec.ref);A.ok(src,'layout source permitted');presentedSources.set(src.ref,src)}
   layouts.push({name,width,items:layout});const shot=await send('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(output,name+'-'+width+'.png'),Buffer.from(shot.result.data,'base64'))}
  console.log('PASS VIEW',name,width,r.visibleControls.length,'controls')
 }
 await send('Page.enable');await send('Runtime.enable')
 if(output){
  await send('Runtime.addBinding',{name:'newpetEvidenceEvent'})
  await send('Page.addScriptToEvaluateOnNewDocument',{source:`for(const event of ['click','input','change','getphonenumber','confirm','submit','error'])document.addEventListener(event,e=>{
    let n=e.target?.closest?.('button,input,textarea,picker,slider,checkbox,checkbox-group,radio,radio-group,switch,label,[role=button],[data-newpet-qa]')
    if(!n)return;const source=n.getAttribute('data-newpet-qa'),rect=n.getBoundingClientRect(),targetVisible=!!n.getClientRects().length&&rect.width>0&&rect.height>0&&getComputedStyle(n).visibility!=='hidden',enabled=!n.disabled&&(!n.hasAttribute('disabled')||n.getAttribute('disabled')==='false')&&n.getAttribute('aria-disabled')!=='true';const parts=[];for(let i=0;n&&n!==document.body&&i<14;i++,n=n.parentElement){let pos=1;for(let p=n.previousElementSibling;p;p=p.previousElementSibling)if(p.tagName===n.tagName)pos++;parts.push(n.tagName.toLowerCase()+':'+pos)}
    window.newpetEvidenceEvent(JSON.stringify({event,path:parts.reverse().join('/'),route:location.pathname,source,targetVisible,enabled,trusted:e.isTrusted}))
   },true)`})
 }
 await viewport(375);await visit('/pages/index/index');await wait(present('微信一键登录'))
 if(process.env.UI_DESIGN_SCENARIO==='booking-no-store'){
  await click('预约');await ev("sessionStorage.actor='local-customer'");await click('微信一键登录')
  await wait('document.body.innerText.includes("请先在页面顶部选择门店")')
  A.equal(await ev('Boolean('+present('提交给门店确认')+')'),false);A.equal(await ev('Boolean('+present('添加宠物后继续预约')+')'),false)
  A.equal(traffic.filter(x=>x[0]==='POST'&&x[1].endsWith('/appointments')).length,0);await snap('booking-no-active-store',320)
  if(output)fs.writeFileSync(path.join(output,'booking-no-store.json'),JSON.stringify({native_wechat:false,shots,traffic},null,2))
  console.log('PASS no active store: authenticated customer gets store-specific guidance, no appointment submit, no pet CTA, no writes.');return
 }
 // R66 cold start without a stored choice: a loaded public directory is not a selected shop.
 await wait(present('手动选择门店'))
 if(process.env.UI_DESIGN_SCENARIO==='nearby-store'){await require('./verify_nearby_ui.cjs')({ev,wait,click,present,snap,traffic,visit,viewport});return}
 // Business scenarios below begin at the seeded shop, not an implicit default. Use its real chooser.
 await click('切换门店');await click('选择门店：NewPet K1 测试门店')
 await wait('document.querySelector(".np-store-name")?.textContent==="NewPet K1 测试门店"')
 if(process.env.UI_DESIGN_SCENARIO==='manual-phone'){await require('./verify_manual_phone_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='shop-estimates'){await require('./verify_faithful_shop_estimates_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='existing-snack-paths'){await require('./verify_faithful_boarding_snack_paths_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='existing-customer-hub-paths'){await require('./verify_faithful_customer_hub_paths_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='hours-local-service'){await require('./verify_faithful_hours_temp_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='booking-paths'){await require('./verify_faithful_booking_paths_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='owner-filters'){await require('./verify_faithful_owner_filters_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='identity-inbox-paths'){await require('./verify_faithful_identity_inbox_paths_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='stock-paths'){await require('./verify_faithful_stock_paths_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap,viewport});return}
 if(process.env.UI_DESIGN_SCENARIO==='commerce-paths'){await require('./verify_faithful_commerce_paths_ui.cjs')({ev,wait,click,present,snap,traffic,send,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='admit-real'){await require('./verify_faithful_admission_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='interruption-actual'){await require('./verify_faithful_interrupt_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='walkin-two-pets'){await require('./verify_faithful_walkin_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='workbench-hub'){await require('./verify_faithful_workbench_hub_ui.cjs')({ev,wait,click,present,snap,traffic,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='store-change'){await require('./verify_faithful_store_switch_ui.cjs')({ev,wait,click,present,snap,traffic,visit,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='booking-identity'){await require('./verify_faithful_booking_entry_ui.cjs')({ev,wait,click,present,snap,traffic,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='per-pet-history'){await require('./verify_faithful_pet_history_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(['current-all','current-mixed','current-result','current-history'].includes(process.env.UI_DESIGN_SCENARIO)){await require('./verify_faithful_current_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(refundFixture||process.env.UI_DESIGN_SCENARIO==='refund-closed-real'){await require('./verify_faithful_refund_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='asset-history'){await require('./verify_faithful_asset_history_ui.cjs')({ev,wait,click,present,snap,traffic,send});return}
 if(process.env.UI_DESIGN_SCENARIO==='member-assets'){await require('./verify_faithful_member_assets_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='directory-real'){await require('./verify_faithful_directory_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='customer-stay'){await require('./verify_faithful_customer_stay_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='coupon-real'){await require('./verify_faithful_coupon_ui.cjs')({ev,wait,click,present,snap,traffic});return}
 if(process.env.UI_DESIGN_SCENARIO==='report-real'){await require('./verify_faithful_report_ui.cjs')({ev,wait,click,present,snap,traffic,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='switch-real'){await require('./verify_faithful_switch_ui.cjs')({ev,wait,click,present,snap,traffic,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='stock-real'){await require('./verify_faithful_stock_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='cash-original'){await require('./verify_faithful_cash_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='owner-fidelity'){await require('./verify_faithful_owner_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='faithful-service'){await require('./verify_faithful_service_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='verified-arrival'){await require('./verify_faithful_arrival_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='appointment-two-roles'){await require('./verify_faithful_appointment_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='wallet-inbox-real'){await require('./verify_faithful_wallet_inbox_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='onboarding-real'){await require('./verify_faithful_onboarding_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='pet-safety'){await require('./verify_faithful_pet_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='boarding-journey'){await require('./verify_faithful_boarding_ui.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='catalog-checkout'){await require('./verify_faithful_shop.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='faithful'){await require('./verify_faithful_visual.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap,visit});return}
 if(process.env.UI_DESIGN_SCENARIO==='booking-pets'){await require('./verify_booking_pet_flow.cjs')({ev,wait,click,present,snap,traffic,shots,output,nap});return}
 if(process.env.UI_DESIGN_SCENARIO==='modules'){
  await ev("sessionStorage.actor='local-owner'");await click('微信一键登录');await click('查看本店商品');await click('商品详情');await wait(present('加入购物车'));await snap('modules-product-detail',320)
  await click('返回上一层');await click('返回门店');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'));await click('寄养：在住、待结、历史');await wait('document.querySelector("#staff-boarding")');await snap('modules-boarding',320);await click('返回寄养上一级');await wait(present('业务'))
  await click('业务');await click('商品处理');await click('商品管理 · 分类、入库与库存纠错');await wait(present('商品分类'));await snap('modules-stock',320);await click('商品分类');await wait(present('新增分类'));await snap('modules-categories',375);await click('返回业务')
  await click('商品需求 · 待处理与待付款');await wait(present('柜台开单'));await snap('modules-product-orders',320);await click('柜台开单');await snap('modules-counter',375);await click('返回商品上一级');await click('返回业务')
  await click('订单与收银 · 充值记录');await wait(present('返回'));await snap('modules-wallet-register',320);await click('返回')
  await click('快捷入口');await click('临时开单');await snap('modules-quick-service',320);await click('返回快捷入口');await click('我的')
  await click('我的业绩');await wait(present('查询'));await snap('modules-personal-results',375);await click('返回工作台我的');await click('老板管理');await click('经营统计');await snap('modules-business-results',320);await click('返回老板管理上一级');await click('优惠券管理');await wait('document.body.innerText.includes("调整模板只影响以后发出的券")');await snap('modules-owner-coupons',375)
  if(output)fs.writeFileSync(path.join(output,'modules-receipt.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,shots,traffic},null,2))
  console.log('PASS '+shots.length+' additional module layouts / '+traffic.length+' real HTTP receipts; actual stock, commerce, care and role-owned controls.');return
 }
 if(process.env.UI_DESIGN_SCENARIO==='identity'){
  const phone=async(code,errMsg)=>{await ev("document.querySelector('button[open-type=getPhoneNumber]').dispatchEvent(new CustomEvent('getphonenumber',{detail:"+JSON.stringify({code,errMsg})+"}))");await nap(200)}
  await ev("sessionStorage.actor='local-conflict';sessionStorage.lag='/auth/wechat/exchange'")
  await click('微信一键登录');await wait('document.body.innerText.includes("正在核对微信授权")');await snap('id-login-pending',375)
  await wait('document.body.innerText.includes("手机号未绑定")');await click('我的');await wait(present('绑定手机号'));await phone(undefined,'getPhoneNumber:fail user deny');await wait('document.body.innerText.includes("未完成手机号授权")');await snap('id-native-denied',320)
  await phone('local-conflict-phone','getPhoneNumber:ok');await wait(present('确认换绑'));await snap('id-conflict',375)
  await ev("sessionStorage.loseCancel='on'");await click('取消换绑／选择其他手机号');await wait(present('重试取消换绑'));A.equal(await ev('Boolean('+present('确认换绑')+')'),false);await snap('id-cancel-uncertain',320)
  await click('重试取消换绑');await wait(present('绑定手机号'));await wait('document.body.innerText.includes("原账号绑定保持不变")');await snap('id-cancel-confirmed',375)
  A.ok(traffic.filter(x=>x[1].endsWith('/rebind/cancel')&&x[2]===204).length===2)
  await ev("sessionStorage.lag='/auth/session'");await visit('/pages/index/index');await wait('document.body.innerText.includes("正在核对登录状态") || document.body.innerText.includes("正在核验当前身份")');await snap('id-restoring',320)
  await wait('document.body.innerText.includes("手机号未绑定")');await click('我的');await phone('local-conflict-phone','getPhoneNumber:ok');await wait(present('确认换绑'));await click('确认换绑');await wait(present('加入或开设门店'));await snap('id-rebound',375)
  await click('加入或开设门店');await wait('location.pathname.includes("/workbench/pages/entry/")');await wait(present('查看邀请'));await snap('id-onboarding',320)
  await click('返回顾客端');await wait('!location.pathname.includes("workbench")');await wait(present('查看本店商品'));await visit('/pages/index/index?to=workbench');await wait('document.body.innerText.includes("没有有效门店任职")');await snap('id-no-membership',320)
  const status=await ev("(async()=>{const t=JSON.parse(localStorage.getItem('newpet:customer:token'));return (await fetch('/api/v1/auth/session',{method:'DELETE',headers:{'X-Miniapp-Client':'customer',Authorization:'Bearer '+t}})).status})()");A.equal(status,204)
  await visit('/pages/index/index');await wait(present('微信一键登录'));A.equal(await ev("localStorage.getItem('newpet:customer:token')"),null);await snap('id-explicitly-revoked',375)
  if(output)fs.writeFileSync(path.join(output,'identity-receipt.json'),JSON.stringify({native_wechat:false,actual_local_backend:true,shots,traffic},null,2))
  console.log('PASS '+shots.length+' additional identity states / '+traffic.length+' real HTTP receipts; original confirmation, cancelled/uncertain, permissions and revocation preserved.');return
 }
 for(const w of [320,375,430])await snap('guest',w)
 await click('查看本店商品');await wait('document.body.innerText.includes("体验用软毛梳")');await snap('public-catalog',320);await click('返回门店')
 await click('微信一键登录');await wait('document.body.innerText.includes("手机号未绑定")');await click('我的');await wait(present('绑定手机号'));await snap('phone-unbound',375)
 A.equal(await ev('Boolean('+present('进入门店工作台')+')'),false)
 await ev("document.querySelector('button[open-type=getPhoneNumber]').dispatchEvent(new CustomEvent('getphonenumber',{detail:{errMsg:'getPhoneNumber:fail no permission'}}))")
 await wait('document.body.innerText.includes("权限")');await snap('phone-permission-denied',320)
 await click('退出登录');await wait(present('微信一键登录'));await ev("sessionStorage.actor='local-customer'");await click('微信一键登录');await click('我的')
 await wait(present('加入或开设门店'));A.equal(await ev('Boolean('+present('进入门店工作台')+')'),false);await snap('customer-me',320)
 await click('我的钱包');await click('查看余额明细');await wait('document.body.innerText.includes("余额明细")');await snap('wallet',375);await click('返回上一级')
 await click('我的优惠券');await wait(present('可使用'));await snap('coupons',375);await click('返回上一级');await wait(present('查看余额明细'));await click('返回上一级');await wait(present('我的钱包'));await click('预约');await wait(present('提交给门店确认').replace('&&!b.disabled',''));await snap('booking',320)
 await click('我的');await click('退出登录');await wait(present('微信一键登录'));await ev("sessionStorage.actor='local-owner'");await click('微信一键登录');await click('我的');await wait(present('进入门店工作台'));await snap('owner-in-customer',375)
 await click('进入门店工作台');await wait('location.pathname.includes("/workbench/pages/index/index")');await wait(present('刷新门店待办'));await click('刷新门店待办');await snap('staff-desk',320)
 for(const t of ['业务','快捷入口','客户','我的']){await click(t);await snap('staff-'+({'业务':'business','快捷入口':'quick','客户':'customers','我的':'me'}[t]),320)}
 await click('老板管理');await click('员工管理');await wait(present('邀请员工'));await snap('owner-team',375);await click('返回老板管理上一级')
 await click('营业与预约设置');await wait('document.body.innerText.includes("营业时间")');await snap('owner-hours',375);await click('返回老板管理上一级')
 await click('返回工作台我的');await click('返回顾客端');await wait('!location.pathname.includes("workbench")');await wait(present('查看本店商品'));await snap('return-customer',375)
 await ev("sessionStorage.offline='on'");await click('刷新');await nap(180);const failed=await ev('Array.from(document.querySelectorAll(".np-feedback")).filter(e=>e.getClientRects().length).length');A.ok(failed>0);await snap('offline',320);await ev('delete sessionStorage.offline');await click('刷新')
 await click('我的');await click('退出登录');await wait(present('微信一键登录'));await ev("sessionStorage.actor='local-join'");await click('微信一键登录');await click('我的');await click('进入门店工作台');await wait(present('刷新门店待办'));await click('我的')
 A.equal(await ev('Boolean('+present('员工管理')+')'),false);A.equal(await ev('document.body.innerText.includes("老板管理")'),false);await snap('employee-no-owner-menu',320)
 await click('返回顾客端');await wait('!location.pathname.includes("workbench")')
 A.ok(traffic.some(x=>x[1].endsWith('/auth/session/switch')&&x[2]===200));A.ok(traffic.some(x=>x[1].includes('/wallet')&&x[2]===200));A.ok(traffic.some(x=>x[1].includes('/owner/')&&x[2]===200))
 const receipt={native_wechat:false,browser:'headless Chromium / actual Vue templates and code / synthetic native bridge',actual_local_backend:true,shots,traffic}
 if(output)fs.writeFileSync(path.join(output,'layout-receipt.json'),JSON.stringify(receipt,null,2))
 console.log('PASS '+shots.length+' visual snapshots, real requests '+traffic.length+'; no credentials persisted in report | not a WeChat device proof.')
}
run().then(()=>{scenarioPassed=true}).catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
 if(output){
  if(scenarioPassed&&actions.length&&!touchedSources.size){scenarioPassed=false;process.exitCode=1;console.error('No verified source-bound control events in successful interactive run')}
  const name=['UI_DESIGN_SCENARIO','UI_ENTRY_MODE','UI_APT_PHASE','UI_BOARDING_PHASE','UI_PET_PHASE','UI_INBOX_ROLE','UI_EVIDENCE_CASE'].map(k=>process.env[k]||'').filter(Boolean).join('-').replace(/[^a-z0-9-]/gi,'').slice(0,100)||'default'
  fs.writeFileSync(path.join(output,'control-trace-'+name+'.json'),JSON.stringify({evidence:'Isolated real Vue/HTTP in Chromium; event delivery alone is not proof of a persisted operation, a native test, or one-to-one AST coverage.',scenario:name,scenarioPassed,actions,domEvents,traffic,layouts,sourceBindings:[...new Map([...touchedSources,...presentedSources]).values()]},null,2))
 }
 cdp?.close();if(chrome&&!chrome.killed){const done=new Promise(r=>chrome.once('exit',r));chrome.kill();await Promise.race([done,nap(1500)])}srv?.closeAllConnections();srv?.close();if(profile&&path.dirname(profile)===os.tmpdir()&&path.basename(profile).startsWith('newpet-ui-layout-'))try{fs.rmSync(profile,{recursive:true,force:true,maxRetries:2})}catch{console.error('Disposable browser profile cleanup deferred')}})
