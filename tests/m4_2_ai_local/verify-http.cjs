'use strict';
const A=require('node:assert/strict'),{boot}=require('./test-bin/loopback.cjs');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const report=order=>'/customer/stores/41/orders/'+order+'/wash-ai-report';
function tools(run){
 const request=async (name,{method='GET',role='clerk',body,key}={})=>{
  const url=new URL('/api/v1'+name,run.origin);
  A.equal(url.origin,run.origin);
  const out=await fetch(url,{method,redirect:'error',cache:'no-store',headers:{
   ...(role?{Authorization:'Bearer '+run.tokens[role]}:{}),...(body!==undefined?{'Content-Type':'application/json'}:{}),...(key?{'Idempotency-Key':key}:{})
  },...(body!==undefined?{body:JSON.stringify(body)}:{})});
  const json=await out.json();A.equal(out.headers.get('cache-control'),'no-store');A.equal(out.headers.get('x-request-id'),json.request_id);
  if(!out.ok){A.equal(out.status,json.status);A.match(out.headers.get('content-type'),/^application\/problem\+json/);A.equal(json.type,'about:blank');}
  else {A.deepEqual(Object.keys(json).sort(),['data','request_id']);A.match(out.headers.get('content-type'),/^application\/json/);}
  return {code:out.status,d:json.data,err:json.code};
 };
 const create=(ids=['1101'],key='intake',role='clerk')=>request('/staff/stock-intakes',{method:'POST',body:{stock_intake_method:'ai_photo',purchase_document_image_refs:ids},key,role});
 const open=(id,role='clerk')=>request('/staff/stock-intakes/'+id,{role});
 const post=(id,qty=2,key='human-confirm',role='clerk',version='1')=>request('/staff/stock-intakes/'+id+'/post',{method:'POST',role,key,body:{stock_intake_row_version:version,items:[{sku_id:'2101',stock_intake_quantity:qty}]}});
 const beginReport=(order='701',grant='631',key='explicit-user-start',role='customer')=>request(report(order),{role,method:'POST',body:{ad_grant_id:grant},key});
 const showReport=(order='701',role='customer')=>request(report(order),{role});
 const service=(rec='901')=>request('/customer/stores/41/service-records/'+rec,{role:'customer'});
 const event=async fn=>{
  for(let tries=0;tries<90;tries++){
   const e=run.dr.snapshot().events.find(fn);
   if(e)return e;
   await wait(15);
  }
  throw Error('test-only callback did not reach expected state');
 };
 return {request,create,open,post,beginReport,showReport,service,event};
}
async function http(run){
 const d=run.dr,x=tools(run);let n=0;
 const t=async(name,test)=>{d.reset();await test();n++;console.log('PASS '+name);};
 await t('H01 未启用时不开监听；启用后仅 127.0.0.1，业务走冻结路径和响应信封',async()=>{
  await A.rejects(boot({home:__dirname}),/default|disabled/);
  A.equal(run.bind,'127.0.0.1');
  const r=await x.service();A.equal(r.code,200);A.equal(r.d.service_record_id,'901');
  A.equal((await x.request('/staff/stock-intakes',{role:null})).code,401);
  A.equal((await x.request('/staff/stock-intakes/4001/recognize',{method:'POST',body:{},key:'bad'})).code,404);
 });
 await t('H02 多张合成票据同一原单；GET 查询不发新请求、不自动入库',async()=>{
  d.enqueue('stock',{mode:'OK'});const i=await x.create(['1101','1102']);A.equal(i.code,201);
  const id=i.d.stock_intake_id,after=await x.create(['1101','1102']);A.deepEqual(after,i);
  const lease=d.latest('stock',id);
  await x.event(e=>e.ticket===lease&&e.phase==='ready');const z=await x.open(id);
  A.deepEqual(z.d.recognized_items.map(r=>r.stock_intake_quantity),[2,3]);A.equal(z.d.recognized_items[0].purchase_unit_price,null);
  A.equal(z.d.stock_intake_status,'editing');A.equal(d.stock().on_hand_inventory_qty,10);A.equal(d.snapshot().business.stockProviderCalls,1);
  A.equal(d.replayCallback('stock',lease),'stale');
  A.equal((await x.open(id,'outsider')).code,404);
 });
 await t('H03 识别实际计时超时＋过账后的晚到回执：原拍照单手填一笔，晚到不改账',async()=>{
  d.enqueue('stock',{mode:'OK',deadline:45,delivery:245,late:true});
  const v=await x.create(),id=v.d.stock_intake_id,job=d.latest('stock',id);
  const fail=await x.event(e=>e.ticket===job&&e.source==='deadline');A.equal(fail.phase,'failed');A.ok(fail.elapsedMs>=35);
  const empty=(await x.open(id)).d;A.deepEqual(empty.recognized_items,[]);A.ok(!Object.hasOwn(empty,'ai_recognition_status'));
  A.equal(d.stock().on_hand_inventory_qty,10);A.equal(d.snapshot().business.stockProviderCalls,1);
  const p=await x.post(id,4);A.equal(p.d.stock_intake_id,id);A.equal(p.d.stock_intake_method,'ai_photo');
  A.equal(p.d.stock_intake_status,'posted');A.equal(d.stock().on_hand_inventory_qty,14);A.equal(d.stock().reserved_inventory_qty,3);
  const late=await x.event(e=>e.ticket===job&&e.source==='late-callback');A.equal(late.phase,'stale');A.equal(d.snapshot().business.stockMoves,1);
 });
 for(const mode of ['UNAVAILABLE','MALFORMED','WRONG_SOURCE'])await t('H04 '+mode+' 识别回执不伪造写入或识别状态，原单仍可手填',async()=>{
  d.enqueue('stock',{mode});const v=await x.create(),id=v.d.stock_intake_id,job=d.latest('stock',id);
  await x.event(e=>e.ticket===job&&e.phase==='failed');A.deepEqual((await x.open(id)).d.recognized_items,[]);
  A.equal(d.stock().on_hand_inventory_qty,10);A.equal((await x.post(id,1)).code,200);A.equal(d.stock().on_hand_inventory_qty,11);
 });
 await t('H05 测试进程模拟内部尝试续接，已过期的旧识别回执不覆盖；GET 不是重试命令',async()=>{
  d.enqueue('stock',{mode:'OK',deadline:40,delivery:260,late:true});
  const id=(await x.create()).d.stock_intake_id,old=d.latest('stock',id);
  await x.event(e=>e.ticket===old&&e.phase==='failed');
  await x.open(id);await x.open(id);
  A.equal(d.snapshot().business.stockProviderCalls,1);
  d.enqueue('stock',{mode:'OK'});const fresh=d.internalRetryStock('clerk',id);
  await x.event(e=>e.ticket===fresh&&e.phase==='ready');
  const now=(await x.open(id)).d;A.equal(now.recognized_items.length,1);A.equal(now.stock_intake_status,'editing');
  await x.event(z=>z.ticket===old&&z.phase==='stale');
  A.deepEqual((await x.open(id)).d,now);A.equal(d.snapshot().business.stockMoves,0);
 });
 await t('H06 本机真实 503 回执丢失，同键确认与重复 HTTP 只过账一次',async()=>{
  const id=(await x.create()).d.stock_intake_id;
  d.loseStockReceipt();
  A.equal((await x.post(id,3)).code,503);A.equal(d.stock().on_hand_inventory_qty,13);
  const [y,z]=await Promise.all([x.post(id,3),x.post(id,3)]);
  A.equal(y.code,200);A.deepEqual(y,z);A.equal(d.snapshot().business.stockMoves,1);
  A.equal((await x.post(id,4)).err,'IDEMPOTENCY_CONFLICT');
  A.equal((await x.open(id)).d.stock_intake_status,'posted');
 });
 await t('H07 一般手工入库不触发替身，库存原单照常提交',async()=>{
  const r=await x.request('/staff/stock-intakes',{method:'POST',key:'manual-start',body:{stock_intake_method:'manual'}});
  A.equal(r.code,201);A.equal(d.snapshot().business.stockProviderCalls,0);
  const post=await x.post(r.d.stock_intake_id,2);A.equal(post.d.stock_intake_method,'manual');A.equal(d.stock().on_hand_inventory_qty,12);
 });
 await t('H08 普通服务、报告只读零触发；缺/错资格或其他顾客不能发起',async()=>{
  A.equal((await x.service()).d.order_id,'701');A.deepEqual((await x.showReport()).d,{order_id:'701',ai_report_status:'not_requested',ai_report_content:null});
  A.equal((await x.beginReport('702','631')).code,403);A.equal((await x.beginReport('701','631','x','otherCustomer')).code,404);
  A.equal((await x.beginReport('703','633')).code,409);
  A.equal((await x.beginReport('704','634')).code,409);
  A.equal((await x.request(report('701'),{method:'POST',role:'customer',body:{ad_grant_id:'631',service_id:'901'},key:'extra'})).code,400);
  A.equal(d.snapshot().business.reportProviderCalls,0);A.equal(d.snapshot().business.adConsumes,0);
 });
 const held={order_id:'701',ai_report_status:'generating',ai_report_content:null};
 const assertHeld=async(ticket)=>{
  A.deepEqual((await x.showReport()).d,held);
  const results=await Promise.all([x.beginReport(),x.beginReport('701','631','another-explicit-key')]);
  for(const r of results){A.equal(r.code,202);A.deepEqual(r.d,held);}
  A.ok((await x.service('901')).d.service_summary);A.equal((await x.service('902')).d.order_id,'701');
  A.equal((await x.showReport('701','otherCustomer')).code,404);
  A.equal(d.latest('report','701'),ticket);A.equal(d.snapshot().business.reportProviderCalls,1);
  A.equal(d.snapshot().business.adConsumes,0);A.equal(d.snapshot().business.reportSuccess,0);
 };
 await t('H09 本地超时不是失败：同键、新键、两宠及迟到回执不触发重发或扣次',async()=>{
  d.enqueue('report',{mode:'OK',deadline:55,delivery:275,late:true});
  const accepted=await x.beginReport();A.equal(accepted.code,202);A.deepEqual(accepted.d,held);
  const old=d.latest('report','701'),expired=await x.event(e=>e.ticket===old&&e.source==='deadline');
  A.equal(expired.phase,'needs_review');await assertHeld(old);
  await x.event(e=>e.ticket===old&&e.source==='late-callback'&&e.phase==='stale');
  A.equal(d.replayCallback('report',old,'NOT_ACCEPTED'),'stale');await assertHeld(old);
 });
 await t('H09b 只有同一原尝试的确定未受理回执才允许顾客主动用原资格重试',async()=>{
  d.enqueue('report',{mode:'NOT_ACCEPTED'});await x.beginReport();
  const old=d.latest('report','701');await x.event(e=>e.ticket===old&&e.phase==='failed');
  A.deepEqual((await x.showReport()).d,{...held,ai_report_status:'failed'});
  A.equal(d.snapshot().business.adConsumes,0);
  A.equal((await x.beginReport()).code,202);A.equal(d.snapshot().business.reportProviderCalls,1);
  d.enqueue('report',{mode:'OK'});A.equal((await x.beginReport('701','631','explicit-after-proven-refusal')).code,202);
  const fresh=d.latest('report','701');A.notEqual(fresh,old);await x.event(e=>e.ticket===fresh&&e.phase==='ready');
  const ready=await x.showReport();A.match(ready.d.ai_report_content,/不是医疗诊断/);
  A.equal(d.replayCallback('report',old),'stale');A.equal(d.replayCallback('report',fresh),'stale');
  A.deepEqual(await x.showReport(),ready);A.equal(d.snapshot().business.reportProviderCalls,2);
  A.equal(d.snapshot().business.reportSuccess,1);A.equal(d.snapshot().business.adConsumes,1);
 });
 for(const mode of ['UNAVAILABLE','MALFORMED','WRONG_SOURCE','FOREIGN_REJECTION'])await t('H10 '+mode+' 无法归属的结果不暴露内部待核态，不重发',async()=>{
  d.enqueue('report',{mode});await x.beginReport();const j=d.latest('report','701');
  await x.event(e=>e.ticket===j&&e.phase==='needs_review');await assertHeld(j);
 });
 await t('H11 同单两宠、不同键的同单请求只生成一次；普通结果修改不覆盖成功报告',async()=>{
  const release=d.holdNextReport();
  A.throws(()=>release('not-started'),/not a held report/);
  const a=(await x.service('901')).d,b=(await x.service('902')).d;A.equal(a.order_id,b.order_id);
  const [m,n]=await Promise.all([x.beginReport('701','631','one'),x.beginReport('701','631','two')]);A.equal(m.code,202);A.equal(n.code,202);
  A.equal(d.snapshot().business.reportProviderCalls,1);const t=d.latest('report','701');
  A.throws(()=>release('other-ticket'),/not a held report/);
  A.equal((await x.showReport()).d.ai_report_status,'generating');
  release(t);A.throws(()=>release(t),/not a held report/);
  await x.event(e=>e.ticket===t&&e.phase==='ready');const current=await x.showReport();
  d.recordState('901','edit');A.deepEqual(await x.showReport(),current);
  A.equal(d.snapshot().business.reportProviderCalls,1);A.equal(d.snapshot().business.reportSuccess,1);
 });
 await t('H12 未成功前原服务快照已经变动，旧快照回执不发布',async()=>{
  const beforeReset=d.holdNextReport();await x.beginReport();
  d.reset();const release=d.holdNextReport();
  await x.beginReport();const j=d.latest('report','701');d.recordState('901','interrupted');
  A.throws(()=>beforeReset(j),/not a held report/);
  release(j);
  await x.event(e=>e.ticket===j&&e.phase==='needs_review');A.deepEqual((await x.showReport()).d,held);
  A.equal(d.snapshot().business.adConsumes,0);
 });
 for(const change of ['revoked','other-store'])await t('H13 '+change+' 发布前重验本店资格，旧键、新键都不返回受保护回执',async()=>{
  const release=d.holdNextReport();await x.beginReport();
  const ticket=d.latest('report','701'),grant=d.world.grants.get('631');
  if(change==='revoked')grant.active=false;else grant.store='42';
  release(ticket);
  await x.event(e=>e.ticket===ticket&&e.phase==='needs_review');
  for(const key of ['explicit-user-start','different'])A.equal((await x.beginReport('701','631',key)).code,403);
  A.deepEqual((await x.showReport()).d,held);A.equal(d.snapshot().business.reportProviderCalls,1);
  A.equal(d.snapshot().business.adConsumes,0);A.equal(d.replayCallback('report',ticket),'stale');
 });
 await t('H14 已缓存的成功 POST 也要重验资格，不能靠同键重放已撤权正文',async()=>{
  d.enqueue('report',{mode:'OK'});await x.beginReport();const ticket=d.latest('report','701');
  await x.event(e=>e.ticket===ticket&&e.phase==='ready');
  const key='receipt-after-ready',ready=await x.beginReport('701','631',key);A.equal(ready.d.ai_report_status,'ready');
  d.world.grants.get('631').active=false;
  const replay=await x.beginReport('701','631',key);A.equal(replay.code,403);A.equal(replay.d,undefined);
  A.equal(d.snapshot().business.adConsumes,1);A.equal(d.snapshot().business.reportProviderCalls,1);
 });
 console.log('TOTAL '+n+'/'+n+' loopback contract cases; stored outcomes are synthetic; timeout/late ordering used real local timers.');
}
module.exports={tools,http,wait};
