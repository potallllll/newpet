import {ref,watch} from 'vue';
import {stockWork} from 'reviewed-stock';
import {blankLine} from 'reviewed-stock-form';
import {ApiError,actionKey} from 'reviewed-k2';

const id=v=>typeof v==='string'&&/^[1-9]\d{0,19}$/.test(v);
const qty=v=>Number.isInteger(v)&&v>=1&&v<=2147483647;
const cost=v=>typeof v==='string'&&/^(0|[1-9]\d{0,16})\.\d{2}$/.test(v);
const reportStatuses=['not_requested','generating','failed','ready'];
const fail=()=>new ApiError(503,'CAPABILITY_UNAVAILABLE','没有收到可核实的回执，保留原记录。');
const invocation=Symbol('explicit-stock-confirm');
export function makeClient(conf){
 if(!conf||location.protocol!=='http:'||location.hostname!=='127.0.0.1'||conf.origin!==location.origin)throw Error('local test-only backend not enabled');
 const memory=new Map(),ctx=ref(conf.staff.context);
 globalThis.uni={getStorageSync:k=>memory.get(k),setStorageSync:(k,v)=>memory.set(k,v),removeStorageSync:k=>memory.delete(k)};
 const plain=(x)=>!!x&&!Array.isArray(x)&&typeof x==='object';
 async function transport(path,m='GET',data,key,who='staff'){
  const u=new URL('/api/v1'+path,location.origin);
  if(!path.startsWith('/')||u.origin!==location.origin||!conf[who]?.token?.startsWith('fixture-'))throw fail();
  const resp=await fetch(u,{method:m,redirect:'error',cache:'no-store',
   headers:{Authorization:'Bearer '+conf[who].token,...(data!==undefined?{'Content-Type':'application/json'}:{}),...(key?{'Idempotency-Key':key}:{})},
   ...(data!==undefined?{body:JSON.stringify(data)}:{})});
  const result=await resp.json().catch(()=>null);
  const rid=resp.headers.get('x-request-id');
  if(!plain(result)||!rid||result.request_id!==rid||resp.headers.get('cache-control')!=='no-store')throw fail();
  if(!resp.ok){
   if(!resp.headers.get('content-type')?.startsWith('application/problem+json')||result.status!==resp.status||typeof result.code!=='string')throw fail();
   throw new ApiError(resp.status,result.code,undefined,undefined,true);
  }
  if(Object.keys(result).sort().join(',')!=='data,request_id'||!plain(result.data))throw fail();
  return result.data;
 }
 let opening=null,confirming=null,editRev=0,applying=false,epoch=0,expected=null;
 const ui={stockMsg:'未打开入库原表单。',firstProduct:null};
 const api={context:ctx,call(path,m='GET',body,key){
  if(m==='POST'&&path==='/staff/stock-intakes'&&opening){
   body=opening.method==='ai_photo'?{stock_intake_method:'ai_photo',purchase_document_image_refs:[...opening.photos]}:{stock_intake_method:'manual'};
  }
  if(m==='POST'&&/^\/staff\/stock-intakes\/\d+\/post$/.test(path)){
   const current=stock.draft.value;
   if(confirming?.secret!==invocation||!current||path!=='/staff/stock-intakes/'+current.stock_intake_id+'/post'||confirming.id!==current.stock_intake_id)throw fail();
   if(current.duplicate_intake_ids.length){
    if(!confirming.visibleWarning)throw fail();
    body={...body,duplicate_warning_acknowledged:true};
   }
  }
  return transport(path,m,body,key);
 }};
 const stock=stockWork(api);
 watch(stock.lines,()=>{if(!applying)editRev++;},{deep:true,flush:'sync'});
 async function refreshInventory(){
  try{const f=await transport('/staff/products?limit=50');
   ui.firstProduct=f.items.find(x=>x.sku_id==='2101')||null;
  }catch{ui.firstProduct=null;}
 }
 async function openStock(method,photos=[]){
  if(method==='ai_photo'&&!photos.length){ui.stockMsg='未选择票据：没有上传、识别或入库。';return;}
  if(stock.draft.value&&stock.draft.value.stock_intake_method!==method){ui.stockMsg='当前草稿不能静默换入库方式。';return;}
  if(expected&&stock.draft.value?.stock_intake_id===expected.id&&JSON.stringify(expected.photos)!==JSON.stringify(photos)){
   ui.stockMsg='仍是原票据和原草稿，不静默更换。';return;
  }
  const now=++epoch;opening={method,photos};
  try{await stock.start();}finally{if(now===epoch)opening=null;}
  const d=stock.draft.value;
  if(!d||now!==epoch||d.stock_intake_method!==method){ui.stockMsg=stock.error.value||'原入库表单暂不可用。';return;}
  expected={id:d.stock_intake_id,version:d.stock_intake_row_version,epoch:now,edited:editRev,photos:[...photos]};
  ui.stockMsg=method==='ai_photo'?'原表单已打开；可查询回填，也可手填。尚未入库。':'手工原表单就绪，等待填写。';
  await refreshInventory();
 }
 const visibleWarnings=()=>stock.draft.value?.duplicate_intake_ids||[];
 async function readRecognition(){
  const b=expected,d=stock.draft.value;
  if(!b||!d||d.stock_intake_method!=='ai_photo'||d.stock_intake_id!==b.id){ui.stockMsg='请先打开自己的原拍照入库单。';return;}
  try{
   const raw=await transport('/staff/stock-intakes/'+b.id);
   if(raw.stock_intake_id!==b.id||raw.stock_intake_row_version!==b.version||raw.stock_intake_status!=='editing'||raw.stock_intake_method!=='ai_photo'||b.epoch!==epoch||stock.draft.value?.stock_intake_id!==b.id){
    ui.stockMsg='原单已变更，不使用这次回填。';return;
   }
   if(!Array.isArray(raw.recognized_items))throw fail();
   if(!raw.recognized_items.length){ui.stockMsg='尚未取得可用识别内容；可继续查原单，或在当前表单手填。';return;}
   if(editRev!==b.edited||stock.lines.value.length){ui.stockMsg='已有草稿或人工修改，不覆盖当前表单。';return;}
   if(!raw.recognized_items.every(row=>plain(row)&&id(row.stock_intake_item_id)&&(row.sku_id===null||id(row.sku_id))&&
     (row.stock_intake_quantity===null||qty(row.stock_intake_quantity))&&(row.purchase_unit_price===null||cost(row.purchase_unit_price))))throw fail();
   const lines=raw.recognized_items.map(row=>{
    const r=blankLine('existing');r.key=row.stock_intake_item_id;r.sku=row.sku_id??'';r.title=row.product_name??'待选商品';
    r.qty=row.stock_intake_quantity===null?'':String(row.stock_intake_quantity);r.cost=row.purchase_unit_price??'';return r;
   });
   applying=true;try{stock.lines.value=lines;}finally{applying=false;}
   ui.stockMsg=lines.some(x=>!x.sku||!x.qty)?'需补齐 SKU 或数量；进货价可空。':'识别只回填原表单；未入库，等待人工确认。';
  }catch{ui.stockMsg='识别回执未核实；原草稿保留，可以手填。';}
 }
 function addManual(){
  if(!stock.draft.value)return;
  const p=stock.choices.value.find(x=>x.sku_id==='2101');
  if(p)stock.addExisting(p);
  ui.stockMsg='手填原表单；填齐后才能一键入库。';
 }
 async function confirmStock(){
  const d=stock.draft.value;if(!d||stock.busy.value)return false;
  const c={secret:invocation,id:d.stock_intake_id,visibleWarning:visibleWarnings().length>0};confirming=c;
  try{await stock.post();}finally{if(confirming===c)confirming=null;}
  const verified=stock.detail.value?.stock_intake_id===c.id&&stock.detail.value.stock_intake_status==='posted';
  ui.stockMsg=verified?'已在原入库单确认过账。':(stock.error.value||'尚未核实原单是否过账，请原单复核。');
  if(verified)expected=null;
  await refreshInventory();return verified;
 }

 const r={detail:null,body:null,state:'closed',error:'',epoch:0,working:false};
 const reportKey=actionKey(),store=conf.customer.store;
 const reportRoute=v=>'/customer/stores/'+store+'/orders/'+v.order_id+'/wash-ai-report';
 const allowed=v=>v?.service_customer_status==='completed'&&['wash','groom'].includes(v.service_type);
 const context=()=>{const e=r.epoch,d=r.detail;return {d,current:()=>e===r.epoch&&d===r.detail};};
 const customer=(u,m='GET',b,k)=>transport(u,m,b,k,'customer');
 async function viewReport(c){
  if(!c.current()||!allowed(c.d))return;
  const result=await customer(reportRoute(c.d));
  if(!c.current())return;
  showReport(c,result);
 }
 function showReport(c,out){
  if(out.order_id!==c.d.order_id||!reportStatuses.includes(out.ai_report_status)||
    (out.ai_report_status==='ready'?typeof out.ai_report_content!=='string'||!out.ai_report_content.trim():out.ai_report_content!==null))throw fail();
  r.body=out;r.state=out.ai_report_status;r.error='';
 }
 async function openService(service){
  const run=++r.epoch;
  r.detail=null;r.body=null;r.error='';r.state='closed';r.working=false;
  try{
   const detail=await customer('/customer/stores/'+store+'/service-records/'+service);
   if(run!==r.epoch)return;
   if(detail.service_record_id!==service||!id(detail.order_id))throw fail();
   r.detail=detail;
   if(!allowed(detail)){r.state='not-eligible';return;}
   await viewReport(context());
  }catch{if(run===r.epoch){r.state='unavailable';r.error='原报告暂不可核实；普通结果可继续查看。';}}
 }
 async function requestReport(){
  if(r.working||!allowed(r.detail))return;
  const c=context();r.working=true;r.error='';
  try{
   // A lost GET/POST response is not proof that a new attempt is safe.
   if(!['not_requested','failed'].includes(r.state)){await viewReport(c);return;}
   const physical=await customer('/customer/stores/'+store+'/service-records/'+c.d.service_record_id);
   if(!c.current())return;
   if(!allowed(physical)||physical.order_id!==c.d.order_id||physical.service_record_id!==c.d.service_record_id)throw fail();
   // This mapping belongs to the synthetic injected test actor; it does not issue an ad grant.
   const grant=conf.customer.fixtureGrantIds[c.d.order_id];
   if(!id(grant))throw fail();
   const body={ad_grant_id:grant};
   const key=reportKey([c.d.order_id,body],r.state==='failed');
   const result=await customer(reportRoute(c.d),'POST',body,key);
   if(c.current())showReport(c,result);
  }catch{if(c.current()){
   r.state='unavailable';r.body=null;r.error='此订单的原资格或任务回执未核实，普通服务结果仍可看。';
  }}
  finally{if(c.current())r.working=false;}
 }
 async function refreshReport(){
  const c=context();
  try{await viewReport(c);}catch{if(c.current()){r.state='unavailable';r.body=null;r.error='暂未核实报告，保留本次普通结果。';}}
 }
 return {stock,ui,openStock,readRecognition,addManual,confirmStock,refreshInventory,visibleWarnings,transport,r,openService,requestReport,refreshReport,allowed};
}
