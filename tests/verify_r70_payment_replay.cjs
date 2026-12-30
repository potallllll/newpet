// True loopback Spring + SQL fixture; no production address or credential accepted.
const assert=require('node:assert/strict'), fs=require('node:fs'),path=require('node:path'),http=require('node:http'),Module=require('node:module')
const {buildSync}=require('esbuild')
const {createHash}=require('node:crypto')
const args=JSON.parse(fs.readFileSync(0,'utf8'))
const base=new URL(args.base);assert.equal(base.hostname,'127.0.0.1');assert.equal(base.protocol,'http:');assert.equal(base.pathname,'/api/v1')
const root=path.resolve(__dirname,'..')
const js=buildSync({stdin:{contents:`export {miniapp} from './apps/shared/k2';export {settlementWork} from './apps/miniapp/src/workbench/pages/index/settlement'`,resolveDir:root},bundle:true,write:false,format:'cjs',platform:'node',external:['vue'],define:{'import.meta.env.VITE_NEWPET_API_BASE':JSON.stringify(args.base),'import.meta.env.VITE_NEWPET_LOCAL_SETTLEMENT_POSTING':'"false"'}}).outputFiles[0].text
const m=new Module(path.join(root,'r70-sql.cjs'),module);m.paths=Module._nodeModulePaths(root)
const storage=new Map([['newpet:staff:token',args.token]]), receipts=[]
const url='/staff/orders/'+args.order+'/settlements/'+args.settlement+'/payments'
let drop=true,failRead=false,allowReplay=false
const savedEncoder=global.TextEncoder,savedDecoder=global.TextDecoder
async function main(){
 global.TextEncoder=undefined;global.TextDecoder=undefined
 global.uni={getAccountInfoSync:()=>({miniProgram:{envVersion:'develop'}}),getStorageSync:k=>storage.get(k)??'',setStorageSync:(k,v)=>storage.set(k,v),removeStorageSync:k=>storage.delete(k),
  request:r=>new Promise((resolve,reject)=>{
   const u=new URL(r.url);assert.equal(u.origin,base.origin)
   if(failRead&&r.method==='GET')return reject(Error('synthetic read failure after committed payment'))
   const isPayment=r.method==='POST'&&u.pathname===base.pathname+url
   if(isPayment&&receipts.length&&!allowReplay)return reject(Error('unexpected second write'))
   const data=r.data===undefined?undefined:JSON.stringify(r.data)
   const req=http.request(u,{method:r.method,headers:{...r.header,...(data?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(data)}:{})}},res=>{
    const bufs=[];res.on('data',b=>bufs.push(b));res.on('end',()=>{
     try{
      const raw=Buffer.concat(bufs).toString(),packet=raw?JSON.parse(raw):null
      if(isPayment){receipts.push({status:res.statusCode,key:r.header['Idempotency-Key'],body:r.data,receipt:packet?.data})
       if(drop){drop=false;failRead=true;return reject(Error('lost successful response after actual HTTP'))}}
      resolve({statusCode:res.statusCode,header:res.headers,data:packet})
     }catch(e){reject(e)}
    })
   });req.on('error',reject);req.end(data)
  })}
 m._compile(js,path.join(root,'r70-sql.cjs'))
 const {miniapp,settlementWork}=m.exports
 const api=miniapp('staff');api.context.value=args.context;api.phase.value='ready'
 const w=settlementWork(api,()=>false);await w.open(args.order,args.settlement)
 assert.equal(w.current.value.settlement_status,'pending');assert.equal(w.current.value.paid_amount,'0.00')
 w.day.value=args.day;w.time.value=args.time;w.method.value=3;w.amount.value=w.current.value.final_receivable_amount
 // Use the actual cashier save action. Pre-seed the v1 slot using legacy byte semantics.
 const body={order_amount_version:w.current.value.order_amount_version,final_receivable_amount:w.current.value.final_receivable_amount,payment_splits:[{payment_method:'other',payment_amount:w.amount.value}],payment_occurred_at:args.day+'T'+args.time+':00+08:00'}
 const canon=JSON.stringify([[args.base,'staff',args.context.platform_user_id,args.context.staff_context.store_id],url,'POST',body],(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v)
 const slot='newpet:pending:v1:'+createHash('sha256').update(canon,'utf8').digest('hex'),key='r70-legacy-key-original'
 storage.set(slot,key)
 await w.record()
 assert.equal(receipts.length,1);assert.equal(receipts[0].status,201);assert.equal(receipts[0].key,key);assert.equal(storage.get(slot),key)
 // Real server already committed, and read-back failed. On restart replay exactly the same request once.
 failRead=false;allowReplay=true
 const api2=miniapp('staff');api2.context.value=args.context;api2.phase.value='ready'
 const replay=await api2.call(url,'POST',body,'r70-fresh-proposed-key')
 assert.equal(receipts.length,2);assert.equal(receipts[1].key,key);assert.equal(receipts[1].status,201)
 assert.equal(replay.payment_record_id,receipts[0].receipt.payment_record_id);assert.equal(replay.settlement.settlement_status,'paid')
 assert.equal(replay.settlement.paid_amount,body.final_receivable_amount);assert(!storage.has(slot))
 const w2=settlementWork(api2,()=>false);await w2.open(args.order,args.settlement)
 assert.equal(w2.current.value.settlement_status,'paid');await w2.record();assert.equal(receipts.length,2)
 console.log(JSON.stringify({payment_record_id:replay.payment_record_id,amount:replay.settlement.paid_amount,http_receipts:receipts.length,same_key:true,paid_no_repeat:true}))
}
main().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{global.TextEncoder=savedEncoder;global.TextDecoder=savedDecoder})
