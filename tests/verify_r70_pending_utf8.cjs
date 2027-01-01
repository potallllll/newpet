// R70: exercise compiled real shared pending + API code in a host without
// TextEncoder/TextDecoder. All HTTP here is a synthetic receipt transport.
const assert=require('node:assert/strict')
const {createHash,randomUUID}=require('node:crypto')
const {TextEncoder:Reference}=require('node:util')
const {buildSync}=require('esbuild')
const Module=require('node:module')
const path=require('node:path')
const root=path.resolve(__dirname,'..')
const result=buildSync({stdin:{contents:`export * from './apps/shared/pending';export {miniapp} from './apps/shared/k2'`,resolveDir:root,sourcefile:'r70-test.ts'},bundle:true,write:false,platform:'node',format:'cjs',external:['vue'],define:{'import.meta.env.VITE_NEWPET_API_BASE':'"https://test.invalid/api/v1"'}})
const m=new Module(path.join(root,'r70-test.cjs'),module);m.paths=Module._nodeModulePaths(root)
const oldEncoder=global.TextEncoder,oldDecoder=global.TextDecoder,oldUni=global.uni
const slots=new Map(),server=new Map(),requests=[]
let drop=false,failStorage=false
const canonical=(scope,url,method,data)=>JSON.stringify([scope,url,method,data],(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v)
const expectedSlot=(...args)=>'newpet:pending:v1:'+createHash('sha256').update(new Reference().encode(canonical(...args))).digest('hex')
const base='https://test.invalid/api/v1',scope=[base,'staff','1001','2001'],url='/staff/orders/3001/settlements/4001/payments'
const body={final_receivable_amount:'1.00',order_amount_version:'1',payment_occurred_at:'2026-12-30T17:57:00+08:00',payment_splits:[{payment_method:'other',payment_amount:'1.00'}]}
const key1='legacy-k2-abc123',key2='second-k2-abc123',key3='third-k2-abc123'
async function main(){
  global.TextEncoder=undefined;global.TextDecoder=undefined
  global.uni={
    getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),
    getStorageSync:k=>slots.get(k)??'',
    setStorageSync:(k,v)=>{if(failStorage)throw Error('storage failure');slots.set(k,v)},
    removeStorageSync:k=>slots.delete(k),
    request:async r=>{
      const key=r.header['Idempotency-Key'];requests.push(key)
      if(!server.has(key))server.set(key,{payment_record_id:'1',settlement:{settlement_status:'paid',paid_amount:'1.00'}})
      if(drop){drop=false;throw Error('synthetic lost response after simulated commit')}
      const rid=randomUUID()
      return {statusCode:201,header:{'X-Request-ID':rid},data:{request_id:rid,data:server.get(key)}}
    }
  }
  assert.equal(typeof global.TextEncoder,'undefined')
  m._compile(result.outputFiles[0].text,path.join(root,'r70-test.cjs'))
  const {pendingUtf8,reserveMutation,releaseMutation,miniapp}=m.exports
  const strings=['','ASCII','快乐宠物','¥1.00','é e\u0301','😀🐈','\ud800','\udc00','\ud800x','\ud800\ud800\udc00','\u0000\u007f\u0080\u07ff\u0800\uffff','\udbff\udfff']
  // Exhaust BMP code units, supplementary pairs and mixed lone surrogates.
  for(let i=0;i<65536;i+=97)strings.push(String.fromCharCode(i))
  for(let i=0;i<0x100000;i+=8191)strings.push(String.fromCodePoint(0x10000+i))
  strings.push(String.fromCharCode(...Array.from({length:65536},(_,i)=>i)))
  for(const s of strings)assert.deepEqual(pendingUtf8(s),new Reference().encode(s))
  const slot=expectedSlot(scope,url,'POST',body)
  slots.set(slot,key1)
  const ticket=reserveMutation(scope,url,'POST',body,key2)
  assert.deepEqual(ticket,{slot,key:key1,fresh:false})
  assert.equal(reserveMutation(scope,url,'POST',{...body, payment_occurred_at:'2026-12-30T17:56:00+08:00'},key2).fresh,true)
  assert.notEqual(reserveMutation(scope,url,'POST',{...body,payment_occurred_at:'2026-12-30T17:56:00+08:00'},key3).slot,slot)
  assert.notEqual(reserveMutation([base,'staff','1001','2002'],url,'POST',body,key3).slot,slot)
  assert.notEqual(reserveMutation([base,'staff','1002','2001'],url,'POST',body,key3).slot,slot)
  const a=miniapp('staff');a.context.value={platform_user_id:'1001',staff_context:{store_id:'2001',staff_id:'5001',role_key:'merchant_owner'}}
  // Existing persisted legacy key must survive a restart and lost success.
  drop=true;await assert.rejects(a.call(url,'POST',body,key2,'test-token'),/网络连接失败/)
  assert.equal(requests.length,1);assert.equal(requests[0],key1);assert.equal(slots.get(slot),key1);assert.equal(server.size,1)
  const b=miniapp('staff');b.context.value=a.context.value
  const receipt=await b.call(url,'POST',{payment_splits:body.payment_splits,payment_occurred_at:body.payment_occurred_at,order_amount_version:'1',final_receivable_amount:'1.00'},key3,'test-token')
  assert.equal(receipt.payment_record_id,'1');assert.deepEqual(requests,[key1,key1]);assert.equal(server.size,1);assert.ok(!slots.has(slot))
  // Storage error must not send any financial mutation.
  failStorage=true;await assert.rejects(b.call(url,'POST',body,key3,'test-token'),/storage failure/);assert.equal(requests.length,2);failStorage=false
  slots.set(slot,'invalid');await assert.rejects(b.call(url,'POST',body,key3,'test-token'),/原单请求记录异常/);assert.equal(requests.length,2)
  slots.set(slot,key3);releaseMutation(ticket);assert.equal(slots.get(slot),key3)
  console.log('PASS '+strings.length+' UTF-8 reference cases; legacy v1 SHA-256 slot, scope isolation, real k2 request path without TextEncoder, retained key after lost receipt, replay with same key, write failure/corrupt key block network; synthetic transport only')
}
main().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{global.TextEncoder=oldEncoder;global.TextDecoder=oldDecoder;global.uni=oldUni})
