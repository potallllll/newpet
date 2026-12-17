'use strict';
const A=require('node:assert/strict'),path=require('node:path'),{pathToFileURL}=require('node:url'),{tools}=require('./verify-http.cjs');
async function browser(run,pw,chrome){
 if(!pw||!chrome)throw Error('installed Playwright and Chrome paths required');
 const {chromium}=require(pw),x=tools(run),d=run.dr;
 const app=await chromium.launch({executablePath:chrome,headless:true,args:['--disable-component-update','--disable-background-networking','--disable-sync','--no-first-run']});
 let n=0;
 const good=(name,ok)=>{A.ok(ok,name);n++;console.log('PASS '+name);};
 try{
  const files=await app.newContext({offline:true,serviceWorkers:'block'});
  const dormant=await files.newPage();
  await dormant.goto(pathToFileURL(path.join(__dirname,'preview','index.html')).href);
  good('B01 本地文件直接打开默认停用、不展示业务操控',(await dormant.locator('#ready').innerText()).includes('停用')&&!(await dormant.locator('#tester').isVisible()));
  await files.close();

  const ctx=await app.newContext({serviceWorkers:'block',viewport:{width:1000,height:820}});
  await ctx.addInitScript(conf=>{if(location.origin===conf.origin)globalThis.__newpetLocalTest=conf;},{
   origin:run.origin,staff:{token:run.tokens.clerk,context:{platform_user_id:'5201',staff_context:{store_id:'41',staff_id:'6101',role_key:'store_staff'}}},
   customer:{token:run.tokens.customer,store:'41',fixtureGrantIds:{701:'631',702:'632',703:'633',704:'634'}}
  });
  const page=await ctx.newPage(),external=[],errors=[];
  await page.route('**/*',r=>{const dest=new URL(r.request().url());if(dest.origin===run.origin)return r.continue();external.push(dest.origin);return r.abort();});
  page.on('pageerror',e=>errors.push(e.message));
  const get=async()=>{await page.goto(run.origin,{waitUntil:'domcontentloaded'});await wait('ready','已启用');await wait('inventory','总库存 10');};
  const click=id=>page.locator('#'+id).click(),txt=id=>page.locator('#'+id).innerText(),select=(id,val)=>page.selectOption('#'+id,val),
      wait=(id,value)=>page.waitForFunction(([k,s])=>document.getElementById(k).textContent.includes(s),[id,value],{timeout:5500});
  d.reset();d.enqueue('stock',{mode:'OK'});await get();
  await select('sample','AB');await click('photo');await wait('stock-state','原表单已打开');const op=await txt('stock-id');
  await x.event(e=>e.kind==='stock'&&e.phase==='ready');await click('stock-read');await wait('stock-state','等待人工确认');
  good('B02 两张合成图的结果只通过同一个冻结 GET 回填，未确认库存仍是 10',(await txt('stock-id'))===op&&(await txt('inventory')).includes('总库存 10')&&(await page.locator('#qty1').count())===1);
  good('B03 原表单缺进货价时保留空格',await page.locator('#cost0').inputValue()==='');
  await page.fill('#qty0','3');await click('stock-post');await wait('stock-state','确认过账');
  good('B04 真实点击一键入库才改账；允许修识别数量，仍保留预占',(await txt('inventory')).includes('总库存 13、预占 3')&&d.snapshot().business.stockMoves===2);

  d.reset();d.enqueue('stock',{mode:'OK',deadline:45,delivery:245,late:true});await get();
  await click('photo');await wait('stock-state','原表单已打开');const original=await txt('stock-id');
  await x.event(e=>e.kind==='stock'&&e.source==='deadline');
  await click('stock-read');await wait('stock-state','尚未取得可用识别');
  good('B05 识别超时，原单内诚实显示暂无可用识别；未显示成功或丢普通表单',(await txt('stock-id'))===original&&d.snapshot().business.stockMoves===0);
  await click('stock-add');await wait('stock-state','手填原表单');await page.fill('#qty0','4');
  await x.event(e=>e.kind==='stock'&&e.source==='late-callback'&&e.phase==='stale');
  await click('stock-post');await wait('stock-state','确认过账');
  good('B06 晚到识别未覆盖人工填写；原拍照单仍能一键手工确认',(await txt('inventory')).includes('总库存 14')&&d.snapshot().business.stockMoves===1);

  d.enqueue('report',{mode:'OK',deadline:55,delivery:290,late:true});
  await select('service','901');await click('service-open');await wait('ordinary','原订单 701');
  good('B07 只打开本人的正常洗美结果不发起 AI，正文为空',(await txt('report-content'))===''&&d.snapshot().business.reportProviderCalls===0);
  await click('report-start');await wait('report-phase','生成中');const old=d.latest('report','701');
  good('B08 顾客明确点击后才通过冻结 POST 发起一次，生成中不显示正文',old&&d.snapshot().business.reportProviderCalls===1&&(await txt('report-content'))==='');
  const posts=()=>d.snapshot().traces.filter(t=>t.op==='startOwnWashAiReport').length;
  await x.event(e=>e.ticket===old&&e.source==='deadline'&&e.phase==='needs_review');await click('report-read');
  await wait('report-phase','生成中');
  good('B09 超时仍只能查原任务，普通结果仍可看，未知不扣次',posts()===1&&d.snapshot().business.adConsumes===0&&
   (await txt('report-content'))===''&&(await txt('ordinary')).includes('901 / 原订单 701'));
  await click('report-start');await x.event(e=>e.ticket===old&&e.source==='late-callback'&&e.phase==='stale');
  await click('report-start');await select('service','902');await click('service-open');await wait('ordinary','原服务 902');
  good('B10 两宠继续看生成中，查询按钮和迟到回执均未产生第二个申请',posts()===1&&
   d.snapshot().business.reportProviderCalls===1&&d.snapshot().business.reportSuccess===0&&(await txt('report-content'))==='');

  d.reset();d.enqueue('report',{mode:'NOT_ACCEPTED'});await get();
  await select('service','901');await click('service-open');await wait('ordinary','原订单 701');
  await click('report-start');await wait('report-phase','生成中');const refused=d.latest('report','701');
  await x.event(e=>e.ticket===refused&&e.phase==='failed');await click('report-read');await wait('report-phase','报告未生成');
  good('B11 已证实未受理后才提示用原资格重试',posts()===1&&d.snapshot().business.adConsumes===0);
  d.enqueue('report',{mode:'OK'});await click('report-start');await wait('report-phase','生成中');const plan=d.latest('report','701');A.notEqual(plan,refused);
  await x.event(e=>e.ticket===plan&&e.phase==='ready');await click('report-read');await wait('report-content','不是医疗诊断');
  await select('service','902');await click('service-open');await wait('ordinary','原服务 902');await wait('report-content','不是医疗诊断');
  good('B12 顾客明确再发起，两宠共享同一份正文，只扣一次',posts()===2&&d.snapshot().business.reportProviderCalls===2&&
   d.snapshot().business.reportSuccess===1&&d.snapshot().business.adConsumes===1);

  await ctx.setOffline(true);await click('report-read');await wait('report-phase','暂不可核实');
  good('B13 临时断开回环，保留普通结果、不展示缓存正文',(await txt('ordinary')).includes('原服务 902')&&(await txt('report-content'))==='');
  await ctx.setOffline(false);await click('report-start');await wait('report-content','不是医疗诊断');
  good('B14 查询状态未知后，入口先走 GET 并清除过期错误，不把 GET 失败变成 POST',posts()===2&&(await txt('report-error'))==='');
  await select('service','903');await click('service-open');await wait('ordinary','原订单 702');
  await click('report-start');await wait('report-error','原资格');
  good('B15 换到未核实资格的另一单，原报告不外带、不调用 Provider',(await txt('report-content'))===''&&d.snapshot().business.reportProviderCalls===2);
  await select('service','904');await click('service-open');await wait('report-phase','没有 AI 报告入口');
  good('B16 已中止的原服务不提供报告按钮',!(await page.locator('#report-start').isVisible())&&(await txt('ordinary')).includes('无正常完成结果'));
  d.reset();const releaseOld=d.holdNextReport();await get();
  await select('service','901');await click('service-open');await wait('ordinary','原订单 701');
  await click('report-start');await wait('report-phase','生成中');const fromOld=d.latest('report','701');
  await select('service','903');await click('service-open');await wait('ordinary','原订单 702');
  A.ok(!d.snapshot().events.some(e=>e.ticket===fromOld&&e.phase==='ready'),'old fixture callback arrived before the page switch');
  releaseOld(fromOld);
  await x.event(e=>e.ticket===fromOld&&e.binding==='701'&&e.source==='callback'&&e.phase==='ready');
  await click('report-read');await wait('report-phase','尚未发起');
  good('B17 顾客已切换到另一原服务才收到旧单回执，702 不显示 701 正文', (await txt('report-content'))===''&&(await x.showReport('701')).d.ai_report_status==='ready'&&d.snapshot().business.reportProviderCalls===1);
  d.reset();d.enqueue('report',{mode:'UNAVAILABLE'});await get();
  await select('service','901');await click('service-open');await wait('ordinary','原订单 701');
  const reportUrl=run.origin+'/api/v1/customer/stores/41/orders/701/wash-ai-report';
  let lostStatus;
  const loseAck=async route=>{
   if(route.request().method()!=='POST')return route.fallback();
   const acknowledged=await route.fetch({maxRedirects:0});
   try{lostStatus=acknowledged.status();}finally{await acknowledged.dispose();}
   await route.abort('connectionreset');
  };
  await page.route(reportUrl,loseAck);await click('report-start');await wait('report-phase','暂不可核实');
  await page.unroute(reportUrl,loseAck);
  good('B18 服务器已收申请但首次 POST 回执丢失，不假报失败或成功',lostStatus===202&&posts()===1&&(await txt('report-content'))==='');
  await click('report-start');await wait('report-phase','生成中');
  await select('service','902');await click('service-open');await wait('ordinary','原服务 902');await click('report-read');
  good('B19 重进、查询均未再 POST；仍无资格扣次和报告正文',posts()===1&&d.snapshot().business.reportProviderCalls===1&&
   d.snapshot().business.adConsumes===0&&(await txt('report-content'))==='');
  good('B20 浏览器外部请求尝试与脚本错误均为零',external.length===0&&errors.length===0);
  await ctx.close();
  console.log('TOTAL '+n+'/'+n+' browser loopback checks; '+await app.version()+'; zero external requests.');
 }finally{await app.close();}
}
module.exports={browser};
