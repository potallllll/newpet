import {makeClient} from './test-client.mjs';
const el=id=>document.getElementById(id);
const phase={closed:'先打开自己的原服务',not_requested:'尚未发起',generating:'生成中，查询同一原任务',failed:'报告未生成，可按原资格重试',ready:'原订单报告已就绪','not-eligible':'当前服务没有 AI 报告入口',unavailable:'报告暂不可核实'};
let a,busy=false;
try{a=makeClient(globalThis.__newpetLocalTest);delete globalThis.__newpetLocalTest;}
catch{
 el('ready').textContent='本地 HTTP 沙箱默认停用；仅允许从本包测试运行器启动。';
 returnDisabled();
}
function returnDisabled(){el('tester').hidden=true;delete globalThis.__newpetLocalTest;}
function render(){
 const s=a.ui.firstProduct,d=a.stock.draft.value,r=a.r;
 el('stock-state').textContent=a.ui.stockMsg;
 el('inventory').textContent=s?'合成商品 A：总库存 '+s.on_hand_inventory_qty+'、预占 '+s.reserved_inventory_qty+'、可用 '+s.available_inventory_qty:'尚未读到本店模拟库存';
 el('stock-id').textContent=d?'原入库单 '+d.stock_intake_id+' / '+(d.stock_intake_method==='ai_photo'?'拍照来源':'手工来源'):(a.stock.detail.value?'已查原单 '+a.stock.detail.value.stock_intake_id:'尚无原入库单');
 el('duplicate').textContent=a.visibleWarnings().length?'可能重复入库；看原记录后仍可从本表单继续。':'';
 el('rows').replaceChildren();
 a.stock.lines.value.forEach((line,i)=>{
  const box=document.createElement('div');box.className='row';
  const t=document.createElement('span');t.textContent=line.title||'待核实';box.append(t);
  const s=document.createElement('select');s.id='sku'+i;s.ariaLabel='当前本店SKU';s.append(new Option('选择本店商品',''));
  a.stock.choices.value.forEach(x=>s.append(new Option(x.product_name,x.sku_id)));
  s.value=line.sku;s.onchange=()=>{line.sku=s.value;};box.append(s);
  for(const [k,label] of [['qty','数量'],['cost','进货价可空']]){
   const f=document.createElement('input');f.id=k+i;f.placeholder=label;f.ariaLabel=label;f.value=line[k];f.oninput=()=>{line[k]=f.value;};box.append(f);
  }
  el('rows').append(box);
 });
 el('ordinary').textContent=r.detail?'原服务 '+r.detail.service_record_id+' / 原订单 '+r.detail.order_id+'：'+(r.detail.service_summary||'本次无正常完成结果。'):'尚未打开原服务。';
 el('report-phase').textContent=phase[r.state];
 el('report-error').textContent=r.error;
 el('report-content').textContent=r.state==='ready'&&r.detail?.order_id===r.body?.order_id?r.body.ai_report_content||'':'';
 el('report-start').hidden=!a.allowed(r.detail);el('report-read').hidden=!a.allowed(r.detail);
 el('report-start').textContent=r.state==='ready'?'查看原报告':r.state==='generating'||r.state==='unavailable'?'查询原任务':'顾客主动请求 AI 报告';
}
function bind(id,fn){
 el(id).addEventListener('click',async()=>{
  if(busy)return;busy=true;
  try{await fn();}finally{busy=false;render();}
 });
}
if(a){
 el('tester').hidden=false;
 el('ready').textContent='隔离回环测试已启用（合成会话，无 Provider 网络）';
 bind('photo',()=>a.openStock('ai_photo',el('sample').value==='AB'?['1101','1102']:el('sample').value==='C'?['1103']:el('sample').value==='none'?[]:['1101']));
 bind('manual',()=>a.openStock('manual'));
 bind('stock-read',a.readRecognition);bind('stock-add',a.addManual);bind('stock-post',a.confirmStock);
 bind('service-open',()=>a.openService(el('service').value));bind('report-start',a.requestReport);bind('report-read',a.refreshReport);
 render();a.refreshInventory().then(render);
}
