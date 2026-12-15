// “Enabled” is a separate local test-run opt-in. Never construct this from application startup.
import {createServer} from 'node:http';
import {randomBytes} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {performance} from 'node:perf_hooks';
import subset from './reviewed-v01/contract-subset.json';
import {FixtureWorld,Fault} from './reviewed-v01/local-world.mjs';

const operations=Object.entries(subset.ops).map(([name,o])=>({...o,name,re:new RegExp('^'+o.path.replace(/\{[^}]+\}/g,'([1-9]\\d{0,19})')+'$')}));
const safeModes=new Set(['OK','UNAVAILABLE','TIMEOUT','MALFORMED','WRONG_SOURCE']);
const allowedMode=(kind,mode)=>safeModes.has(mode)||(kind==='report'&&['NOT_ACCEPTED','FOREIGN_REJECTION'].includes(mode));
const knownProblems=new Set(['INVALID_REQUEST','AUTH_REQUIRED','SESSION_REVOKED','ACTION_FORBIDDEN','NOT_FOUND','IDEMPOTENCY_CONFLICT','STATE_CONFLICT','CHECK_REQUIRED','CAPABILITY_UNAVAILABLE']);
const problems={
 INVALID_REQUEST:'请求未通过冻结校验。',AUTH_REQUIRED:'需要本地合成会话。',SESSION_REVOKED:'当前会话已失效。',
 ACTION_FORBIDDEN:'原单资格或当前操作权限不满足。',NOT_FOUND:'原记录不可见或不存在。',
 IDEMPOTENCY_CONFLICT:'请核对原单后再继续。',STATE_CONFLICT:'原单已变更，请查看原记录。',
 CHECK_REQUIRED:'请先核对本原表单的提示。',CAPABILITY_UNAVAILABLE:'没有收到可核实的业务结果，请回原记录重试。'
};
const fault=(s,c)=>new Fault(s,c,problems[c]);
const allowedRoles=['clerk','owner','outsider','customer','otherCustomer'];
function options(kind,o={}){
 if(!o||!(o.mode===undefined||allowedMode(kind,o.mode)))throw Error('invalid test plan');
 const n=(v,f)=>{if(v===undefined)return f;if(Number.isInteger(v)&&v>=0&&v<=2500)return v;throw Error('invalid test wait');};
 return {mode:o.mode||'OK',delivery:n(o.delivery,25),deadline:n(o.deadline,350),late:o.late===true};
}
function controller(){
 let world=new FixtureWorld(),events=[],traces=[],active=new Map(),stockStarted=new Set(),timers=new Set();
 let plans={stock:[],report:[]};
 const clear=()=>{for(const t of timers)clearTimeout(t);timers.clear();};
 const set=(ms,fn)=>{const timer=setTimeout(()=>{timers.delete(timer);fn();},ms);timers.add(timer);return timer;};
 const stop=t=>{if(t){clearTimeout(t);timers.delete(t);}};
 const enqueue=(kind,plan)=>{if(!plans[kind])throw Error('invalid plan type');plans[kind].push(options(kind,plan));};
 const latest=(kind,id)=>[...active.values()].filter(x=>x.kind===kind&&x.binding===id).at(-1)?.ticket??null;
 const snapshot=()=>({events:JSON.parse(JSON.stringify(events)),traces:JSON.parse(JSON.stringify(traces)),business:{...world.events}});
 function attach(kind,ticket,binding){
  if(!ticket||active.has(ticket))return;
  const plan=plans[kind].shift()||options(kind),e={kind,ticket,binding,started:performance.now(),done:false,event:'running',time:null};
  active.set(ticket,e);
  const deliver=mode=>kind==='stock'?world.deliverStock(ticket,mode).phase:world.deliverReport(ticket,mode);
  const record=(phase,source)=>{events.push({kind,ticket,binding,source,phase,elapsedMs:Math.round(performance.now()-e.started)});};
  // Some tests need the provider to start after a particular local action, not after a guessed delay.
  function startTimers(){
   e.time=set(plan.deadline,()=>{
    const outcome=deliver('TIMEOUT');
    e.done=true;e.event=outcome;record(outcome,'deadline');
    if(!plan.late)stop(e.delivery);
   });
   e.delivery=set(plan.delivery,()=>{
    if(e.done){record(deliver(plan.mode),'late-callback');return;}
    stop(e.time);
    const outcome=deliver(plan.mode);
    e.done=true;e.event=outcome;record(outcome,'callback');
   });
  }
  if(plan.held){plan.entry=e;plan.start=startTimers;}
  else startTimers();
 }
 const schedule=(name,result,role)=>{
  if(name==='startStockIntake'&&result.stock_intake_method==='ai_photo'){
   const id=result.stock_intake_id;
   if(stockStarted.has(id))return; // POST Idempotency-Key replay is never a new provider request
   stockStarted.add(id);
   const t=world.scheduleStock(role,id);
   attach('stock',t.id,id);
  }else if(name==='startOwnWashAiReport'){
   const order=result.order_id, ticket=world.pendingReport(order);
   if(world.reportJobs.get(ticket)?.state==='pending')attach('report',ticket,order);
  }
 };
 return {
   get world(){return world;},schedule,enqueue,latest,snapshot,
   close(){clear();active.clear();},
   holdNextReport(){ // Only this Node driver can release the lease, never a route or browser.
    const plan={...options('report'),held:true};
    plans.report.push(plan);
    return ticket=>{
     if(!plan.start||active.get(ticket)!==plan.entry||plan.entry.done)throw Error('not a held report');
     const start=plan.start;
     plan.start=null;
     start();
    };
   },
   note(op,status){traces.push({op,status});},
   reset(){clear();world=new FixtureWorld();traces=[];events=[];active=new Map();stockStarted=new Set();plans={stock:[],report:[]};},
   internalRetryStock(role,id){ // for checking callback leases in tests; not reachable from HTTP or the browser.
    const t=world.scheduleStock(role,id);attach('stock',t.id,id);return t.id;
   },
   replayCallback(kind,ticket,mode='OK'){
    const x=active.get(ticket);
    if(!x||x.kind!==kind||!allowedMode(kind,mode))throw Error('not a planned synthetic callback');
    const r=kind==='stock'?world.deliverStock(ticket,mode).phase:world.deliverReport(ticket,mode);
    events.push({kind,ticket,binding:x.binding,source:'duplicate-delivery',phase:r,elapsedMs:Math.round(performance.now()-x.started)});
    return r;
   },
   stock(id='2101'){const row=world.products.get(id)?.data;return row&&JSON.parse(JSON.stringify(row));},
   loseStockReceipt(){world.errors.loseStockPostOnce=true;},
   recordState(id,kind){const r=world.records.get(id);if(!r)throw Error('unknown fixture record');r.version=String(+r.version+1);if(kind==='interrupted'){r.status='interrupted';r.version=null;r.summary=null;}},
   getHistory(id){return JSON.parse(JSON.stringify(world.drafts.get(id)?.history||[]));}
 };
}
function body(req){
 return new Promise((ok,no)=>{
  const chunks=[];let length=0,failed=false;
  req.on('data',v=>{
   if(failed)return;length+=v.length;
   if(length>65536){failed=true;no(fault(400,'INVALID_REQUEST'));return;}
   chunks.push(v);
  });
  req.on('end',()=>{
   if(failed)return;
   if(length===0)return ok(undefined);
   try{if(!(req.headers['content-type']||'').startsWith('application/json'))throw Error();
    ok(JSON.parse(Buffer.concat(chunks,length).toString('utf8')));
   }catch{no(fault(400,'INVALID_REQUEST'));}
  });
  req.on('error',()=>no(fault(400,'INVALID_REQUEST')));
 });
}
export async function boot({enabled=false,home}={}){
 if(enabled!==true)throw Error('Test-only loopback disabled; use the package tester with --local-fixture');
 if(!home||!path.isAbsolute(home))throw Error('explicit local fixture directory required');
 const fixture=controller(),byToken=new Map(),secrets=new Map();
 for(const r of allowedRoles){
  const token='fixture-'+randomBytes(16).toString('hex');secrets.set(r,token);byToken.set(token,r);
 }
 const tokens=Object.fromEntries(secrets);
 let host,origin,count=0;
 const server=createServer(async (req,res)=>{
  const id='ai-fixture-'+(++count);
  const headers={'X-Request-Id':id,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
   'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'",'Referrer-Policy':'no-referrer'};
  const finish=(status,content,mime)=>{res.writeHead(status,{...headers,'Content-Type':mime});res.end(content);};
  let name='not-routed';
  try{
   if(req.socket.remoteAddress!=='127.0.0.1'||req.headers.host!==host)throw fault(404,'NOT_FOUND');
   if(req.headers.origin&&req.headers.origin!==origin)throw fault(403,'ACTION_FORBIDDEN');
   const u=new URL(req.url,origin),m=req.method;
   if(u.origin!==origin)throw fault(404,'NOT_FOUND');
   if(m==='GET'&&['/','/app.js'].includes(u.pathname)){
    const f=u.pathname==='/'?'index.html':'app.js';
    return finish(200,fs.readFileSync(path.join(home,'preview',f)),f==='app.js'?'application/javascript; charset=utf-8':'text/html; charset=utf-8');
   }
   if(!u.pathname.startsWith('/api/v1/'))throw fault(404,'NOT_FOUND');
   const route=u.pathname.slice(7);
   const o=operations.find(x=>x.method===m&&x.re.test(route));
   if(!o)throw fault(404,'NOT_FOUND');
   name=o.name;
   const role=byToken.get((req.headers.authorization||'').replace(/^Bearer /,''));
   if(!role||!/^Bearer fixture-[a-f0-9]{32}$/.test(req.headers.authorization||''))throw fault(401,'AUTH_REQUIRED');
   const input=await body(req);
   const response=fixture.world.call(role,route+u.search,m,input,req.headers['idempotency-key']);
   fixture.schedule(name,response,role);
   fixture.note(name,o.status);
   return finish(o.status,JSON.stringify({data:response,request_id:id}),'application/json; charset=utf-8');
  }catch(e){
   const code=knownProblems.has(e?.code)?e.code:'CAPABILITY_UNAVAILABLE',status=knownProblems.has(e?.code)&&e?.status?e.status:503;
   fixture.note(name,status);
   return finish(status,JSON.stringify({type:'about:blank',title:problems[code],status,code,request_id:id}),'application/problem+json; charset=utf-8');
  }
 });
 server.requestTimeout=5000;
 await new Promise((ok,no)=>{server.once('error',no);server.listen(0,'127.0.0.1',ok);});
 host='127.0.0.1:'+server.address().port;origin='http://'+host;
 const close=async()=>{fixture.close();await new Promise((ok,no)=>{server.close(e=>e?no(e):ok());server.closeAllConnections();})};
 return {origin,bind:server.address().address,dr:fixture,tokens,close};
}
