// Only synthetic fixture state. No server, upload, provider SDK or network calls.
import subset from './contract-subset.json';
const copy=x=>JSON.parse(JSON.stringify(x));
const id=x=>typeof x==='string'&&/^[1-9]\d{0,19}$/.test(x);
const money=x=>typeof x==='string'&&/^(0|[1-9]\d{0,16})\.\d{2}$/.test(x);
const quantity=x=>Number.isInteger(x)&&x>0&&x<=2147483647;
export class Fault extends Error{constructor(status,code,msg){super(msg||code);this.status=status;this.code=code;}}
const must=(ok,status=404,code='NOT_FOUND',msg)=>{if(!ok)throw new Fault(status,code,msg);};
function schema(v,s){
 if(!s)return true;
 if(s.$ref)return schema(v,subset.schemas[s.$ref.split('/').at(-1)]);
 if(s.anyOf&&!s.anyOf.some(t=>schema(v,t)))return false;
 if(s.oneOf&&s.oneOf.filter(t=>schema(v,t)).length!==1)return false;
 if(s.allOf&&!s.allOf.every(t=>schema(v,t)))return false;
 if(s.if&&schema(v,s.if)&&s.then&&!schema(v,s.then))return false;
 if(s.enum&&!s.enum.includes(v))return false;
 if(Object.hasOwn(s,'const')&&s.const!==v)return false;
 if(s.type==='null'&&v!==null)return false;
 if(s.type==='object'){
  if(!v||Array.isArray(v)||typeof v!=='object')return false;
 }
 if(v&&typeof v==='object'&&!Array.isArray(v)){
  if((s.required||[]).some(k=>!Object.hasOwn(v,k)))return false;
  if(s.additionalProperties===false&&Object.keys(v).some(k=>!Object.hasOwn(s.properties||{},k)))return false;
  if(Object.entries(s.properties||{}).some(([k,p])=>Object.hasOwn(v,k)&&!schema(v[k],p)))return false;
 }
 if(s.type==='array'&&(!Array.isArray(v)||v.length<(s.minItems||0)||v.length>(s.maxItems??Infinity)||v.some(x=>!schema(x,s.items))))return false;
 if(s.type==='string'&&(typeof v!=='string'||[...v].length<(s.minLength||0)||[...v].length>(s.maxLength??Infinity)||(s.pattern&&!new RegExp(s.pattern).test(v))))return false;
 if(s.type==='boolean'&&typeof v!=='boolean')return false;
 if(s.type==='integer'&&(!Number.isInteger(v)||v<(s.minimum??-Infinity)||v>(s.maximum??Infinity)))return false;
 return true;
}
const actors={
 clerk:{aud:'staff',store:'41',uid:'5201',staff:'6101',role:'store_staff'},
 owner:{aud:'staff',store:'41',uid:'5202',staff:'6102',role:'merchant_owner'},
 outsider:{aud:'staff',store:'42',uid:'5203',staff:'6201',role:'merchant_owner'},
 customer:{aud:'customer',store:'41',uid:'8001'},
 otherCustomer:{aud:'customer',store:'41',uid:'8002'}
};
const c=(cat,name,f=false)=>({product_category_id:cat,product_category_name:name,product_category_sort_order:0,product_category_is_fallback:f});
const p=(store,sku,name,code,qty,reserved,price,cat,spec=null)=>({store,code,data:{product_id:sku,sku_id:sku,product_category_id:cat,
 product_name:name,sku_spec_values:spec?{label:spec}:null,sale_price:price,inventory_status:qty>reserved?'available':'out_of_stock',
 product_image_refs:[],product_description:null,is_recommended:false,boarding_feed_enabled:false,on_hand_inventory_qty:qty,
 reserved_inventory_qty:reserved,available_inventory_qty:qty-reserved,row_version:'1',product_enabled:true}});
const initial=[
 p('41','2101','合成商品 A','EXACT-A',10,3,'12.00','3001','100克'),
 p('41','2102','合成商品 B','EXACT-B',4,1,'17.00','3001','200克'),
 p('42','2901','另一模拟店商品','EXACT-Z',100,2,'30.00','3002')
];
const rec=(order,pet,name,status='completed')=>({order,pet,type:name,status,version:status==='completed'?'1':null,summary:status==='completed'?'已记录本次原服务（合成）':null});
const DOCS={
 '1101':{store:'41',identity:'synthetic-receipt-A',rows:[{item_code:'EXACT-A',label:'票据 A 行',qty:2,price:null}]},
 '1102':{store:'41',identity:'synthetic-receipt-B',rows:[{item_code:'EXACT-B',label:'票据 B 行',qty:3,price:'4.25'}]},
 '1103':{store:'41',identity:'synthetic-receipt-incomplete',rows:[{item_code:null,label:'商品待确认',qty:null,price:null}]},
 '1201':{store:'42',identity:'another-synthetic-receipt',rows:[{item_code:'EXACT-Z',label:'另一模拟店单据',qty:1,price:null}]}
};
const recognized=(x,a)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(',')===a.slice().sort().join(',');
const messages={
 stockFailed:'识别失败；可重试，或在原表单补齐内容后手工提交。',
 malformed:'结果无法核实，未回填或写入，请手工核对。',
 scope:'原单、门店或表单已变动，已保留当前内容。'
};
const operations=Object.entries(subset.ops).map(([name,x])=>[name,x,new RegExp('^'+x.path.replace(/\{[^}]+\}/g,'([1-9]\\d{0,19})')+'$')]);
export class FixtureWorld{
 constructor(){
  this.actors=new Map(Object.entries(actors).map(([k,a])=>[k,{...a,active:true}]));
  this.cats=new Map([['41',[c('3001','其他',true)]],['42',[c('3002','其他',true)]]]);
  this.products=new Map(copy(initial).map(x=>[x.data.sku_id,x]));
  this.orders=new Map(Object.entries({701:{store:'41',owner:'8001',notice:1,ledger:1},702:{store:'41',owner:'8001',notice:1,ledger:1},703:{store:'41',owner:'8001',notice:0,ledger:0},704:{store:'41',owner:'8001',notice:1,ledger:0},705:{store:'41',owner:'8002',notice:1,ledger:1}}));
  this.records=new Map(Object.entries({901:rec('701','31','wash'),902:rec('701','32','groom'),903:rec('702','31','groom'),904:rec('703','31','wash','interrupted'),905:rec('704','31','other'),906:rec('705','35','wash')}));
  this.grants=new Map(Object.entries({631:{order:'701',store:'41',owner:'8001',active:true,successes:0},632:{order:'702',store:'41',owner:'8001',active:false,successes:0},633:{order:'703',store:'41',owner:'8001',active:true,successes:0},634:{order:'704',store:'41',owner:'8001',active:true,successes:0}}));
  this.drafts=new Map();this.reports=new Map();this.replays=new Map();this.traces=[];
  this.stockJobs=new Map();this.reportJobs=new Map();this.serial=4000;
  this.events={stockMoves:0,stockProviderCalls:0,reportProviderCalls:0,reportSuccess:0,stockAcksLost:0,adConsumes:0};
  this.errors={loseStockPostOnce:false};
 }
 next(){return String(++this.serial);}
 actor(role,aud){
  const a=this.actors.get(role);must(a?.active,401,'SESSION_REVOKED','当前会话已失效。');must(a.aud===aud,403,'ACTION_FORBIDDEN','当前角色不能执行此操作。');return a;
 }
 sheet(a,i){const d=this.drafts.get(i);must(d&&d.store===a.store);return d;}
 duplicate(d){
  return [...this.drafts.values()].filter(x=>x!==d&&x.store===d.store&&x.status==='posted'&&
   x.photos.some(y=>d.photos.some(z=>DOCS[y].identity===DOCS[z].identity))).map(x=>x.id);
 }
 draft(d){return {stock_intake_id:d.id,stock_intake_row_version:d.version,stock_intake_method:d.method,stock_intake_status:d.status,items:copy(d.items),duplicate_intake_ids:this.duplicate(d),stock_intake_posted_at:d.at,recognized_items:copy(d.suggestions)};}
 withKey(scope,key,body,apply){
  must(typeof key==='string'&&key.length>0,400,'INVALID_REQUEST');
  const name=scope+'|'+key, sig=JSON.stringify(body), earlier=this.replays.get(name);
  if(earlier){must(earlier.sig===sig,409,'IDEMPOTENCY_CONFLICT','请核对原单后再继续。');return copy(earlier.result);}
  const result=apply();this.replays.set(name,{sig,result:copy(result)});return copy(result);
 }
 openSheet(a,data){
  const photos=data.purchase_document_image_refs||[];
  must(data.stock_intake_method!=='ai_photo'||(photos.length>0&&new Set(photos).size===photos.length&&photos.every(x=>DOCS[x]?.store===a.store)),404,'NOT_FOUND','照片资料不可用。');
  // Empty image input for the existing manual route is allowed.
  must(photos.every(x=>DOCS[x]?.store===a.store),404);
  const d={id:this.next(),store:a.store,method:data.stock_intake_method,version:'1',status:'editing',photos:[...photos],items:[],suggestions:[],at:null,history:[],latest:null};
  this.drafts.set(d.id,d);return this.draft(d);
 }
 postSheet(a,d,body){
  must(d.status==='editing'&&d.version===body.stock_intake_row_version,409,'STATE_CONFLICT','原单已变更，请查看原记录。');
  must(!this.duplicate(d).length||body.duplicate_warning_acknowledged===true,422,'CHECK_REQUIRED','当前原表单有重复票据提醒，请查看后继续。');
  // Validate the entire submission before applying any fixture inventory change.
  const seen=new Set();
  for(const line of body.items){
   if(line.sku_id){
    const f=this.products.get(line.sku_id);must(f&&f.store===a.store,404);
    must(!seen.has(line.sku_id)&&f.data.product_enabled&&f.data.on_hand_inventory_qty+line.stock_intake_quantity<=2147483647,422,'CHECK_REQUIRED','原 SKU 或数量需要核对。');
    seen.add(line.sku_id);
   }else must(this.cats.get(a.store).some(c=>c.product_category_id===line.new_product.product_category_id),404);
  }
  for(const line of body.items){
   const q=line.stock_intake_quantity;
   if(line.sku_id){
    const f=this.products.get(line.sku_id).data;
    f.on_hand_inventory_qty+=q;f.available_inventory_qty=f.on_hand_inventory_qty-f.reserved_inventory_qty;f.inventory_status=f.available_inventory_qty?'available':'out_of_stock';
    f.row_version=String(+f.row_version+1);
   }else{
    const np=line.new_product,x=this.next();
    const created=p(a.store,x,np.product_name,'MANUAL-NEW',q,0,np.sale_price,np.product_category_id,np.sku_spec_values?.label);
    this.products.set(x,created);
   }
   this.events.stockMoves++;
  }
  d.items=copy(body.items);d.status='posted';d.version=String(+d.version+1);d.at='2026-12-10T12:00:00Z';
  d.history.push({phase:'posted',staff:a.staff,method:d.method,rows:body.items.length});return this.draft(d);
 }
 scheduleStock(role,i){
  const a=this.actor(role,'staff'),d=this.sheet(a,i);
  must(d.status==='editing'&&d.method==='ai_photo',409,'STATE_CONFLICT');
  const j={id:this.next(),intake:d.id,store:d.store,version:d.version,role,photos:[...d.photos],state:'pending'};
  d.latest=j.id;this.stockJobs.set(j.id,j);this.events.stockProviderCalls++;return copy(j);
 }
 stockProviderOutput(j,mode){
  if(mode==='TIMEOUT'||mode==='UNAVAILABLE')return {internalFailure:mode};
  if(mode==='MALFORMED')return {job:j.id,caseId:j.intake,rows:[{item_code:'EXACT-A',label:'坏回执',qty:'two',price:null}]};
  if(mode==='WRONG_SOURCE')return {job:j.id,caseId:'9999',rows:copy(DOCS['1101'].rows)};
  return {job:j.id,caseId:j.intake,rows:copy(j.photos.flatMap(x=>DOCS[x].rows))};
 }
 deliverStock(ticket,mode='OK'){
  const j=this.stockJobs.get(ticket),d=j&&this.drafts.get(j.intake),a=j&&this.actors.get(j.role);
  if(!j||j.state!=='pending'||!a?.active||!d||d.latest!==j.id||d.status!=='editing'||d.version!==j.version||d.store!==a.store){
   if(j?.state==='pending')j.state='superseded';return {phase:'stale',message:messages.scope};
  }
  const r=this.stockProviderOutput(j,mode),good=recognized(r,['job','caseId','rows'])&&r.job===j.id&&r.caseId===j.intake&&
   Array.isArray(r.rows)&&r.rows.length>0&&r.rows.length<=200&&r.rows.every(x=>recognized(x,['item_code','label','qty','price'])&&
   (x.item_code===null||typeof x.item_code==='string'&&/^[A-Z0-9-]{1,40}$/.test(x.item_code))&&
   typeof x.label==='string'&&x.label.trim()!==''&&[...x.label].length<=128&&(x.qty===null||quantity(x.qty))&&(x.price===null||money(x.price)));
  if(!good){j.state='failed';d.history.push({phase:'failed',internalMode:mode});return {phase:'failed',message:r.internalFailure?messages.stockFailed:messages.malformed};}
  const codes=r.rows.map(x=>x.item_code).filter(x=>x!==null);
  d.suggestions=r.rows.map((x,k)=>{
   const candidates=[...this.products.values()].filter(f=>f.store===d.store&&f.code===x.item_code&&f.data.product_enabled);
   const sku=candidates.length===1&&codes.filter(y=>y===x.item_code).length===1?candidates[0].data:null;
   return {stock_intake_item_id:(d.id+'0'+String(k+1).padStart(3,'0')),sku_id:sku?.sku_id??null,product_name:sku?.product_name??x.label,
    sku_spec_values:sku?.sku_spec_values??null,stock_intake_quantity:x.qty,purchase_unit_price:x.price,
    review_status:sku&&x.qty!==null?'matched':'needs_input'};
  });
  j.state='ready';d.history.push({phase:'recognized',items:d.suggestions.length});
  return {phase:'ready',message:'已回填原表单，待店员核对后一键入库。'};
 }
 orderWithin(a,store,order){
  const x=this.orders.get(order);must(x&&x.owner===a.uid&&x.store===store&&a.store===store);return x;
 }
 getService(a,store,service){
  const r=this.records.get(service);must(r);this.orderWithin(a,store,r.order);
  return {service_record_id:service,order_id:r.order,pet_id:r.pet,service_type:r.type,service_customer_status:r.status,
   service_result_version:r.version,service_summary:r.summary,media:[]};
 }
 currentRecords(order){
  return [...this.records.entries()].filter(([,r])=>r.order===order&&['wash','groom'].includes(r.type)&&r.status==='completed')
   .map(([k,r])=>({id:k,version:r.version}));
 }
 reportView(order){
  const old=this.reports.get(order);
  if(old?.state==='ready'&&!this.currentRecords(order).length)return {order_id:order,ai_report_status:'not_requested',ai_report_content:null};
  return {order_id:order,ai_report_status:old?.state||'not_requested',ai_report_content:old?.state==='ready'?old.content:null};
 }
 authorizedReportRows(a,store,order,body){
  this.orderWithin(a,store,order);
  const rows=this.currentRecords(order),g=this.grants.get(body.ad_grant_id);
  must(rows.length>0,409,'STATE_CONFLICT','仅正常完成的原洗美服务可申请报告。');
  must(g?.active&&g.store===store&&g.order===order&&g.owner===a.uid,403,'ACTION_FORBIDDEN','原订单的资格未核实，普通结果仍可查看。');
  return rows;
 }
 startReport(a,store,order,body){
  const rows=this.authorizedReportRows(a,store,order,body);
  if(['generating','ready'].includes(this.reports.get(order)?.state))return this.reportView(order);
  const j={id:this.next(),store,order,records:copy(rows),grant:body.ad_grant_id,owner:a.uid,state:'pending'};
  this.reportJobs.set(j.id,j);this.reports.set(order,{state:'generating',job:j.id,content:null});
  this.events.reportProviderCalls++;
  return this.reportView(order);
 }
 pendingReport(order){return this.reports.get(order)?.job||null;}
 makeProviderReport(j,mode){
  // Test-driver evidence, not an HTTP/customer input or a real provider guarantee.
  if(mode==='NOT_ACCEPTED'||mode==='FOREIGN_REJECTION')return {
   task:mode==='NOT_ACCEPTED'?j.id:j.id+'-other',order:j.order,store:j.store,
   owner:j.owner,grant:j.grant,terminal:'not_accepted'
  };
  if(mode==='TIMEOUT'||mode==='UNAVAILABLE')return {internalFailure:mode};
  if(mode==='MALFORMED')return {task:j.id,order:j.order,records:copy(j.records),observations:{unexpected:'no'}};
  if(mode!=='OK'&&mode!=='WRONG_SOURCE')return {internalFailure:'UNKNOWN'};
  return {task:j.id,order:mode==='WRONG_SOURCE'?'9999':j.order,records:copy(j.records),observations:['basic_wash_observation']};
 }
 deliverReport(ticket,mode='OK'){
  const j=this.reportJobs.get(ticket),r=j&&this.reports.get(j.order);
  if(!j||j.state!=='pending'||!r||r.job!==ticket||r.state!=='generating')return 'stale';
  const out=this.makeProviderReport(j,mode),g=this.grants.get(j.grant),o=this.orders.get(j.order);
  // Only an attributable, final refusal proves this attempt cannot complete later.
  if(recognized(out,['task','order','store','owner','grant','terminal'])&&out.task===ticket&&
     out.order===j.order&&out.store===j.store&&out.owner===j.owner&&out.grant===j.grant&&out.terminal==='not_accepted'){
   j.state='failed';r.state='failed';return 'failed';
  }
  const ok=recognized(out,['task','order','records','observations'])&&out.task===j.id&&out.order===j.order&&
   JSON.stringify(out.records)===JSON.stringify(j.records)&&JSON.stringify(j.records)===JSON.stringify(this.currentRecords(j.order))&&
   o?.owner===j.owner&&o?.store===j.store&&g?.active&&g.store===j.store&&g.owner===j.owner&&g.order===j.order&&g.successes===0&&
   Array.isArray(out.observations)&&out.observations.length===1&&out.observations[0]==='basic_wash_observation';
  // A deadline, an unbound receipt or a changed source is not terminal failure.
  // Keep the original attempt fenced. The public projection remains generating/null;
  // neither a timer nor an unsolicited late callback is an original-request lookup.
  if(!ok){j.state='needs_review';return 'needs_review';}
  j.state='ready';r.state='ready';r.content='本次原洗美服务的合成示例：记录了清洁和外观观察。这不是医疗诊断。';
  g.successes++;this.events.adConsumes++;this.events.reportSuccess++;return 'ready';
 }
 call(role,route,m='GET',body,key){
  const u=new URL(route,'https://only-in-process.invalid');must(u.origin==='https://only-in-process.invalid',404);
  let found;
  for(const [name,o,re] of operations){const match=re.exec(u.pathname);if(o.method===m&&match){found=[name,o,match];break;}}
  must(found,404);
  const [name,o,match]=found,staff=u.pathname.startsWith('/staff/'),a=this.actor(role,staff?'staff':'customer');
  must(o.request?schema(body,o.request):body===undefined,400,'INVALID_REQUEST','未通过冻结结构检查。');
  const f=()=>{
   switch(name){
    case 'listStaffProducts':return {items:[...this.products.values()].filter(x=>x.store===a.store).map(x=>x.data),next_cursor:null};
    case 'listStoreProductCategories':return {items:this.cats.get(a.store)||[],next_cursor:null};
    case 'listStockIntakes':return {items:[...this.drafts.values()].filter(x=>x.store===a.store&&x.status==='posted').map(x=>this.draft(x)),next_cursor:null};
    case 'startStockIntake':return this.openSheet(a,body);
    case 'getStockIntake':return this.draft(this.sheet(a,match[1]));
    case 'postStockIntake':return this.postSheet(a,this.sheet(a,match[1]),body);
    case 'getOwnService':return this.getService(a,match[1],match[2]);
    case 'getOwnWashAiReport':this.orderWithin(a,match[1],match[2]);return this.reportView(match[2]);
    case 'startOwnWashAiReport':return this.startReport(a,match[1],match[2],body);
   }
  };
  // Revalidate current scope before any idempotent receipt lookup.
  if(name==='postStockIntake')this.sheet(a,match[1]);
  if(name==='startOwnWashAiReport'){this.authorizedReportRows(a,match[1],match[2],body);}
  let out=o.idem==='required'?this.withKey(a.uid+'|'+a.store+'|'+name+'|'+u.pathname,key,body,f):f();
  must(schema(out,o.response),502,'CAPABILITY_UNAVAILABLE','回执未通过冻结结构检查。');
  this.traces.push({op:name,method:m,actorRole:a.role??'customer',request:body?copy(body):null});
  if(name==='postStockIntake'&&this.errors.loseStockPostOnce){
   this.errors.loseStockPostOnce=false;this.events.stockAcksLost++;throw new Fault(503,'CAPABILITY_UNAVAILABLE','尚未核实这次入库回执，请保持原单重试。');
  }
  return copy(out);
 }
}
