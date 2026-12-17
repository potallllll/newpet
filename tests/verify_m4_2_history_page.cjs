'use strict'
// Only synthetic in-memory uni requests. Compiles and mounts the real customer home and its history component.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module')
const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild'),Vue=require('vue')
const root=path.resolve(__dirname,'..'),home=path.join(root,'apps/customer-miniapp/src/pages/index/index.vue')
const widgets=new Set(['view','text','button','picker','input','textarea','checkbox','checkbox-group','label'])
async function load(){
  const b=await build({entryPoints:[home],bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],
    define:{'import.meta.env.VITE_NEWPET_API_BASE':'"http://127.0.0.1:9000/api/v1"'},
    plugins:[{name:'uni-component-harness',setup(cx){
      cx.onResolve({filter:/^@dcloudio\/uni-app$/},()=>({path:'events',namespace:'fixture'}))
      cx.onResolve({filter:/\.vue$/},a=>{
        if(a.path.endsWith('index.vue')||a.path.endsWith('CustomerHistory.vue'))return {path:path.resolve(a.resolveDir,a.path),namespace:'sfc'}
        return {path:'unused',namespace:'fixture'}
      })
      cx.onLoad({filter:/.*/,namespace:'fixture'},a=>({contents:a.path==='events'?'export const onShow=fn=>globalThis.__onHistoryShow=fn; export const onHide=()=>{};export const onUnload=()=>{};export const onLoad=()=>{};':'export default {render(){return null}}'}))
      cx.onLoad({filter:/.*/,namespace:'sfc'},a=>{
        const parsed=parse(fs.readFileSync(a.path,'utf8'),{filename:a.path});assert.deepEqual(parsed.errors,[])
        return {contents:compileScript(parsed.descriptor,{id:'newpet-'+path.basename(a.path),inlineTemplate:true,
          templateOptions:{compilerOptions:{isCustomElement:k=>widgets.has(k)}}}).content,resolveDir:path.dirname(a.path),loader:'ts'}
      })
    }}]})
  const mod=new Module(home,module);mod.paths=Module._nodeModulePaths(root);mod._compile(b.outputFiles[0].text,home+'.cjs');return mod.exports.default
}
if(!global.document)global.document={activeElement:null}
const n=(type,text='')=>({type,text,props:{},children:[],parent:null,style:{},value:'',addEventListener(){},removeEventListener(){}})
const detach=v=>{if(v.parent){const a=v.parent.children;a.splice(a.indexOf(v),1);v.parent=null}}
const renderer=Vue.createRenderer({createElement:n,createText:t=>n('#text',t),createComment:t=>n('#comment',t),setText:(v,t)=>{v.text=t},setElementText:(v,t)=>{v.text=t;v.children=[]},
 insert:(v,p,anchor)=>{detach(v);v.parent=p;const i=anchor?p.children.indexOf(anchor):-1;p.children.splice(i<0?p.children.length:i,0,v)},
 remove:detach,parentNode:v=>v.parent,nextSibling:v=>v.parent?.children[v.parent.children.indexOf(v)+1]||null,patchProp:(v,k,_p,x)=>v.props[k]=x})
const flatten=v=>[v,...v.children.flatMap(flatten)],content=v=>[typeof v.text==='string'?v.text:'',...v.children.map(content)].join('')
const tick=async()=>{for(let i=0;i<8;i++){await Promise.resolve();await Vue.nextTick()}}
const S='41',B='42',t='2026-12-01T22:04:00Z',big='18446744073709551615'
const stores=[{store_id:S,store_name:'甲店',store_address:'模拟甲'},{store_id:B,store_name:'乙店',store_address:'模拟乙'}]
const order=(oid,s=S,kind='product')=>({history_type:'order',order:{order_id:String(oid),store_id:s,order_type:kind,customer_visible_status:'completed',payment_status:'partially_refunded',original_receivable_amount:null,final_receivable_amount:'0.00',paid_amount:'80.00',refund_amount:'20.00',created_at:t}})
const claim=(oid,extra={})=>({history_type:'invite_claim',coupon_instance_id:String(oid),coupon_name:'家庭券',terms:{coupon_type:'direct_discount',minimum_spend:'0.00',discount_amount:'3.00',applicable_scope:{business_types:['product'],sku_ids:['19']},validity_days:8},coupon_status:'available',valid_from:t,valid_until:t,order_id:null,coupon_redeemed_at:null,...extra})
const page=(items,next_cursor=null)=>({items,next_cursor})
const detail=(oid,s=S)=>({order:{...order(oid,s).order},items:[],settlements:[]})
const data=(v)=>({statusCode:200,data:{data:v,request_id:'not-for-display'},header:{}})
const problem=(status,code)=>({statusCode:status,data:{code,detail:'SENSITIVE-SHOULD-NOT-RENDER'},header:{}})
let component
async function setup(){
  let user='51',token='mock-A';const hist=[],details=[],calls=[],unexpected=[],scroll=[],st=new Map([['newpet:customer:token',token]])
  global.uni={getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),getStorageSync:k=>st.get(k),setStorageSync:(k,v)=>st.set(k,v),removeStorageSync:k=>st.delete(k),
    pageScrollTo:o=>scroll.push(o.selector),request:async r=>{
      const u=new URL(r.url),p=u.pathname.slice('/api/v1'.length)
      assert.equal(u.origin,'http://127.0.0.1:9000');assert.equal(r.header['X-Miniapp-Client'],'customer');calls.push([r.method,p,u.search])
      if(p==='/auth/session' && r.method==='GET')return data({platform_user_id:user,entry_mode:'customer',staff_context:null})
      if(p==='/auth/session' && r.method==='DELETE')return data({})
      if(p==='/stores')return data(page(stores))
      if(p==='/stores/'+S || p==='/stores/'+B)return data(stores.find(x=>x.store_id===p.split('/').pop()))
      if(p.endsWith('/business-hours'))return data({store_business_hours:[],store_temporary_closures:[]})
      if(p.endsWith('/appointment-services')||p.endsWith('/products')||p==='/customer/pets')return data(page([]))
      if(p.endsWith('/consumption-history')){assert.equal(r.method,'GET');assert.equal(r.header.Authorization,'Bearer '+token);assert.equal(r.data,undefined);
        return new Promise(resolve=>hist.push({p,q:u.searchParams,resolve}))}
      if(/^\/customer\/stores\/\d+\/orders\/\d+$/.test(p)){assert.equal(r.method,'GET');return new Promise(resolve=>details.push({p,resolve}))}
      if(p.endsWith('/orders'))return data(page([order('81',p.split('/')[3]).order]))
      unexpected.push(p);throw Error('Unexpected mocked route '+p)
    }}
  const app=renderer.createApp(component);app.config.warnHandler=msg=>{if(!/^Failed to resolve component: (picker|checkbox|checkbox-group)/.test(msg)) throw Error(msg)};const rootNode=n('root');app.mount(rootNode)
  await global.__onHistoryShow();await tick()
  const all=()=>flatten(rootNode),find=(label)=>all().find(x=>x.type==='button' && content(x).trim()===label)
  const click=(label)=>{const v=find(label);assert.ok(v,'missing button '+label);v.props.onClick()}
  const text=()=>content(rootNode);const rows=()=>all().map(v=>v.props['data-history-key']).filter(Boolean)
  function openRow(key){const b=all().find(v=>v.props['data-history-detail']===key);assert.ok(b,'no history detail '+key);b.props.onClick()}
  function chooseStore(number){const p=all().find(x=>x.type==='picker' && x.props['range-key']==='store_name');assert.ok(p);p.props.onChange({detail:{value:number}})}
  async function account(id,cred){user=id;token=cred;st.set('newpet:customer:token',cred);await global.__onHistoryShow();await tick()}
  function close(){app.unmount();assert.deepEqual(unexpected,[])}
  return {hist,details,calls,scroll,text,click,find,rows,openRow,chooseStore,account,close,async ok(i,v){hist[i].resolve(data(v));await tick()},async bad(i,status,code){hist[i].resolve(problem(status,code));await tick()}}
}
function compiledBindingSmoke(){
  // Compiled mp-weixin artifacts from the current source, not a snapshot or DevTools/device run.
  const dir=path.join(root,'apps/customer-miniapp/dist/build/mp-weixin/pages/index'),file=s=>fs.readFileSync(path.join(dir,s),'utf8')
  assert.equal(JSON.parse(file('index.json')).usingComponents['customer-history'],'./CustomerHistory')
  assert.match(file('index.wxml'),/<customer-history\b[^>]*u-p=/)
  const wxml=file('CustomerHistory.wxml'), buttons=Array.from(wxml.matchAll(/<button\b([^>]+)>([^<]+)<\/button>/g),m=>({attr:m[1],label:m[2]}))
  const binding=label=>{const b=buttons.find(b=>b.label===label);assert.ok(b,label);const m=b.attr.match(/bindtap="\{\{([a-z]+)\}\}"/);assert.ok(m);return m[1]}
  const fakeVendor={e:Object.assign,unref:Vue.unref,t:String,o:f=>f,f:(xs,f)=>Array.from(xs,f),defineComponent:x=>x,_export_sfc:x=>x}
  let def;const cx={wx:{createComponent:c=>{def=c}},require:m=>{if(m==='../../common/vendor.js')return fakeVendor;if(m==='./consumption-history.js')return {historyFilters:[]};throw Error(m)}}
  require('node:vm').runInNewContext(file('CustomerHistory.js'),cx)
  const event=[],w=Object.fromEntries(Object.entries({opened:false,busy:false,loaded:true,filter:'',error:'',rows:[],cursor:'after',detailError:''}).map(([k,v])=>[k,Vue.ref(v)]))
  for(const m of ['first','more','close','choose','detail'])w[m]=(...args)=>event.push([m,...args])
  const render=def.setup({work:w});render({},[])[binding('查看消费历史')]();w.opened.value=true
  const view=render({},[]);view[binding('加载更多消费历史')]();view[binding('刷新消费历史')]();view[binding('收起消费历史')]()
  w.error.value='read error';render({},[])[binding('重新读取首页')]();assert.deepEqual(event,[['first'],['more'],['first'],['close'],['first']])
  console.log('PASS compiled mp-weixin home registration and five emitted tap callbacks (mocked WeChat host)')
}
let count=0
async function group(name,fn){const h=await setup();try{await fn(h)}finally{h.close()}count++;console.log('PASS '+name)}
async function main(){
  assert.equal(process.versions.node.split('.')[0],'22','use the locked Node 22 runtime')
  component=await load()
  await group('01 actual home entry lazy GET, order and invite, amounts and Beijing time',async h=>{
    assert.equal(h.hist.length,0);assert.ok(h.find('查看本店订单'));h.click('查看消费历史')
    assert.equal(h.hist[0].p,'/customer/stores/41/consumption-history');assert.deepEqual([...h.hist[0].q],[['limit','20']])
    await h.ok(0,page([order(big),claim(big)]));assert.deepEqual(h.rows(),['order:'+big,'invite_claim:'+big])
    for(const s of ['原应收 待确认','最终应收 ¥0.00','实收 ¥80.00','已退 ¥20.00','限指定商品','2026-12-02 06:04'])assert.ok(h.text().includes(s),s)
    assert.equal(h.text().includes('not-for-display'),false);assert.ok(!h.find('查看核销原订单'))
  })
  await group('02 opaque cursor, duplicate taps, deduplication without reordering',async h=>{
    h.click('查看消费历史');const cursor='o+/=&? cursor';await h.ok(0,page([order(3),order(2)],cursor))
    h.click('加载更多消费历史');h.click('加载更多消费历史');assert.equal(h.hist.length,2);assert.equal(h.hist[1].q.get('cursor'),cursor)
    await h.ok(1,page([order(2),claim(2)]));assert.deepEqual(h.rows(),['order:3','order:2','invite_claim:2']);assert.ok(!h.find('加载更多消费历史'))
  })
  await group('03 filter change drops old page, success and failure; no cursor in new request',async h=>{
    h.click('查看消费历史');await h.ok(0,page([claim(8)],'old'));h.click('加载更多消费历史');h.click('寄养');await tick()
    assert.deepEqual(h.rows(),[]);assert.deepEqual([...h.hist[2].q],[['limit','20'],['order_type','boarding']])
    await h.ok(2,page([order(9,S,'boarding')]));await h.bad(1,503,'UNAVAILABLE');assert.deepEqual(h.rows(),['order:9']);assert.ok(!h.find('重新读取首页'))
  })
  await group('04 full home store picker ignores delayed results for prior store',async h=>{
    h.click('查看消费历史');await h.ok(0,page([order(1)],'X'));h.click('加载更多消费历史')
    h.chooseStore(1);await tick();assert.deepEqual(h.rows(),[]);h.click('查看消费历史');assert.ok(h.hist[2].p.startsWith('/customer/stores/42/'))
    await h.ok(2,page([order(2,B)]));await h.ok(1,page([claim(5)]));assert.deepEqual(h.rows(),['order:2'])
  })
  await group('05 same-store account/session rotation and logout suppress stale responses',async h=>{
    h.click('查看消费历史');await h.account('52','mock-B');h.click('查看消费历史');await h.ok(1,page([order(2)]))
    await h.bad(0,401,'SESSION_REVOKED');assert.deepEqual(h.rows(),['order:2'])
    h.click('刷新消费历史');await h.account('52','mock-C');h.click('查看消费历史');await h.ok(3,page([order(3)]));await h.ok(2,page([order(99)]))
    assert.deepEqual(h.rows(),['order:3']);h.click('刷新消费历史');h.click('退出登录');await tick();await h.ok(4,page([order(99)]));assert.deepEqual(h.rows(),[])
  })
  await group('06 visible claim navigates through existing read-authorized detail only; legacy order list intact',async h=>{
    h.click('查看消费历史');await h.ok(0,page([claim(1,{coupon_status:'used',order_id:'91',coupon_redeemed_at:t}),claim(2,{coupon_status:'used'}),order(91)]))
    h.openRow('invite_claim:1');assert.equal(h.details[0].p,'/customer/stores/41/orders/91');h.details[0].resolve(data(detail('91')));await tick();assert.ok(h.scroll.includes('#own-bill'))
    assert.ok(h.text().includes('订单 91'));h.click('查看本店订单');await tick();assert.ok(h.calls.some(v=>v[1]==='/customer/stores/41/orders'));await tick()
    h.openRow('order:91');h.details[1].resolve(problem(404,'NOT_FOUND'));await tick();assert.ok(h.text().includes('无法读取这笔原订单'));assert.ok(!h.text().includes('SENSITIVE'))
  })
  await group('07 historical detail race store/filter change and wrong id are fail-closed',async h=>{
    h.click('查看消费历史');await h.ok(0,page([order(3)]));h.openRow('order:3')
    h.click('寄养');h.details[0].resolve(data(detail('3')));await h.ok(1,page([order(4,S,'boarding')]));assert.equal(h.scroll.length,0)
    h.openRow('order:4');h.details[1].resolve(data(detail('77')));await tick();assert.equal(h.scroll.length,0);assert.ok(!h.text().includes('订单 77'))
    h.openRow('order:4');h.chooseStore(1);await tick();h.details[2].resolve(data(detail('4')));await tick();assert.equal(h.scroll.length,0)
  })
  await group('08 400 invalid cursor resets to page one only after a user tap; empty versus outage',async h=>{
    h.click('查看消费历史');await h.ok(0,page([order(4)],'invalid'));h.click('加载更多消费历史');await h.bad(1,400,'INVALID_REQUEST')
    assert.deepEqual(h.rows(),[]);assert.ok(!h.text().includes('暂无消费历史'));h.click('重新读取首页');assert.ok(!h.hist[2].q.has('cursor'));await h.ok(2,page([]));assert.ok(h.text().includes('本店暂无消费历史'))
  })
  await group('09 sanitized 403/404/409/429/500/503, no empty-state or payload leakage',async h=>{
    const cases=[[403,'ACTION_FORBIDDEN','无权'],[404,'NOT_FOUND','门店不可用'],[409,'CUSTOMER_LINK_REQUIRED','核对顾客资料'],[429,'TOO_MANY_REQUESTS','过于频繁'],[500,'ERROR','暂不可用'],[503,'DEPENDENCY_UNAVAILABLE','暂不可用']]
    h.click('查看消费历史');for(const [i,c] of cases.entries()){if(i)h.click('重新读取首页');await h.bad(i,c[0],c[1]);assert.ok(h.text().includes(c[2]));assert.ok(!h.text().includes('SENSITIVE'));assert.ok(!h.text().includes('暂无消费历史'))}
  })
  await group('10 reject invalid DTO/store, pair, scope, amount, ID and cyclic cursor',async h=>{
    const bad=[order(3,B),order('18446744073709551616'),claim(1,{coupon_redeemed_at:t}),claim(1,{coupon_status:'available',coupon_redeemed_at:t,order_id:'9'}),claim(1,{coupon_code:'SECRET'}),claim(1,{terms:{...claim(1).terms,discount_amount:null}}),claim(1,{terms:{...claim(1).terms,applicable_scope:{business_types:[]}}})]
    h.click('查看消费历史');for(let i=0;i<bad.length;i++){if(i)h.click('重新读取首页');await h.ok(i,page([bad[i]]));assert.deepEqual(h.rows(),[]);assert.ok(h.find('重新读取首页'));assert.ok(!h.text().includes('SECRET'))}
    const i=bad.length;h.click('重新读取首页');await h.ok(i,page([order(931)],'c1'));h.click('加载更多消费历史');await h.ok(i+1,page([order(932)],'c1'));assert.deepEqual(h.rows(),[]);assert.ok(h.find('重新读取首页'))
  })
  await group('11 401 invalidates same active identity, a different account cannot reuse data',async h=>{
    h.click('查看消费历史');await h.bad(0,401,'SESSION_REVOKED');assert.deepEqual(h.rows(),[]);assert.ok(!h.find('查看消费历史'));await h.account('72','mock-new');h.click('查看消费历史');assert.ok(!h.hist[1].q.has('cursor'));await h.ok(1,page([]))
  })
  compiledBindingSmoke()
  console.log(count+'/'+count+' real Vue home + component groups passed, only a mocked uni transport. Node '+process.version+', Vue '+Vue.version)
}
main().catch(e=>{console.error(e);process.exitCode=1})
