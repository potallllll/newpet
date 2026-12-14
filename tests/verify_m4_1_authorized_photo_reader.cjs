'use strict'
// Local-only defensive tests of the app port. All authorities/decisions and media use fixtures.
const assert=require('node:assert/strict'),Module=require('node:module'),path=require('node:path')
const {createHash}=require('node:crypto'),{PNG}=require('pngjs'),{encode:jpeg}=require('jpeg-js'),{buildSync}=require('esbuild')
const file=path.resolve(__dirname,'../apps/customer-miniapp/src/pages/index/authorized-service-photo-reader.ts')
const b=buildSync({entryPoints:[file],bundle:true,write:false,platform:'node',format:'cjs'})
const m=new Module(file,module);m.paths=Module._nodeModulePaths(path.join(__dirname,'..'));m._compile(b.outputFiles[0].text,file+'.out')
const {createAuthorizedPhotoReader}=m.exports
const slot=Object.freeze({store:'41',user:'51',pet:'31',service:'21',version:'4',part:'skin',side:'before',asset:'1'})
const viewer=Object.freeze({audience:'customer',user:'51',epoch:1})
const pixels=Buffer.from([20,80,160,255,160,80,20,255,20,80,160,255,160,80,20,255])
const png=PNG.sync.write({width:2,height:2,data:pixels}),jpg=jpeg({width:2,height:2,data:pixels},90).data
const hash=bytes=>createHash('sha256').update(bytes).digest('hex')
const failure=err=>err instanceof Error&&err.message==='照片暂不可用。'&&err.cause===undefined
const delay=()=>new Promise(r=>setImmediate(r))
const deferred=()=>{let resolve,reject;const promise=new Promise((res,rej)=>{resolve=res;reject=rej});return {promise,resolve,reject}}
const mutation=(p,delta)=>({...p,...delta})
let groups=0,scenarios=0,sourceReleased=0,localReleased=0
function fixture(options={}){
  scenarios++
  const trace=[],reads=[],locals=[],buffers=[],bytes=new Uint8Array(options.bytes||png)
  let active=options.viewer===undefined?viewer:options.viewer, n=0
  const grant=req=>({...req,purpose:'service_photo',status:'completed',serviceType:options.serviceType||'wash',active:true,attachmentId:'81',objectId:'object-'+req.slot.asset,
    objectVersion:'fixed-v11',type:options.mime||'image/png',size:bytes.length,sha256:hash(bytes)})
  const byteLease=(photo,data=bytes)=>{
    const saved=new Uint8Array(data);const lease={photo,bytes:saved,released:0,release(){lease.released++;sourceReleased++;saved.fill(0)}}
    reads.push(lease);return lease
  }
  const localLease=(src)=>{
    const frame={src:src||'wxfile://tmp_frame_'+String(locals.length+1)+'.png',released:0,release(){frame.released++;localReleased++}}
    locals.push(frame);return frame
  }
  const reader=createAuthorizedPhotoReader({
    async authorize(req,signal){
      trace.push('authorize');const p=grant(req);n++
      return options.authorize?options.authorize(n,p,signal):p
    },
    async read(p,signal){trace.push('read');return options.read?options.read(p,signal,byteLease):byteLease(p)}
  },{
    async hash(data,signal){trace.push('hash');buffers.push(data);return options.hash?options.hash(data,signal):hash(data)},
    async image(data,type,signal){
      trace.push('image');assert.ok(type==='image/png'||type==='image/jpeg');assert.deepEqual(data,bytes)
      return options.image?options.image(data,type,signal,localLease):localLease()
    }
  },()=>active,options.timeoutMs)
  return {reader,trace,reads,locals,buffers,rotate:(v)=>active=v,lease:byteLease,localLease,grant}
}
async function group(name,fn){await fn();groups++;console.log('PASS '+name)}
const attempt=(f,input=slot)=>f.reader.open(input).result
const deny=async(f,input=slot)=>assert.rejects(attempt(f,input),failure)
const allWiped=f=>f.buffers.every(b=>b.every(x=>x===0))
const once=list=>assert.ok(list.every(x=>x.released===1))
async function run(){
  assert.equal(process.versions.node.split('.')[0],'22','Node 22')
  await group('01 valid PNG and JPEG, exact session/slot/receipt, ordered reauthorization',async()=>{
    for(const [bytes,mime] of [[png,'image/png'],[jpg,'image/jpeg']]){
      const f=fixture({bytes,mime,serviceType:mime==='image/jpeg'?'groom':'wash',authorize(n,p){assert.ok(Object.isFrozen(p.viewer)&&Object.isFrozen(p.slot));return p}})
      const frame=await attempt(f);assert.deepEqual(frame.slot,slot)
      assert.deepEqual(f.trace,['authorize','read','hash','authorize','image','authorize'])
      assert.deepEqual(Object.keys(frame).sort(),['release','slot','src'])
      assert.equal(f.reads[0].photo.objectVersion,'fixed-v11');assert.equal(f.reads[0].photo.viewer.epoch,1)
      assert.ok(allWiped(f));once(f.reads);assert.equal(f.locals[0].released,0)
      frame.release();frame.release();once(f.locals)
    }
  })
  await group('02 invalid role/session and invalid input do no authorization or byte work',async()=>{
    for(const v of [null,{...viewer,audience:'staff'},{...viewer,user:'52'},{...viewer,epoch:0},{...viewer,epoch:1.5}]){
      const f=fixture({viewer:v});await deny(f);assert.deepEqual(f.trace,[])
    }
    for(const change of [{store:'41/'},{part:'unknown'},{side:'front'},{asset:'https://private.invalid/x'},{service:'18446744073709551616'}]){
      const f=fixture();await deny(f,{...slot,...change});assert.deepEqual(f.trace,[])
    }
  })
  await group('03 absent authorization, source failures sanitized; no implicit read fallback',async()=>{
    for(const auth of [()=>null,()=>{throw Error('private backend field')}]){
      const f=fixture({authorize:auth});await deny(f);assert.deepEqual(f.trace,['authorize'])
    }
    const f=fixture({read(){throw Error('private provider field')}});await deny(f);assert.deepEqual(f.trace,['authorize','read'])
  })
  await group('04 foreign store, customer, pet, service, version, slot or attachment denied before reading',async()=>{
    for(const delta of [{store:'42'},{user:'52'},{pet:'32'},{service:'22'},{version:'5'},{part:'coat'},{side:'after'},{asset:'2'}]){
      const f=fixture({authorize:(n,p)=>mutation(p,{slot:{...p.slot,...delta}})});await deny(f);assert.deepEqual(f.trace,['authorize'])
    }
    for(const delta of [{viewer:{...viewer,epoch:2}},{purpose:'boarding_health'},{status:'interrupted'},{status:'in_progress'},{serviceType:'other'},{active:false},
      {attachmentId:'0'},{objectId:'https://private.invalid/raw'},{objectVersion:''},{type:'image/webp'},{size:10*1024*1024+1},{size:1},{sha256:'placeholder'}]){
      const f=fixture({authorize:(n,p)=>mutation(p,delta)});await deny(f);assert.deepEqual(f.trace,['authorize'])
    }
  })
  await group('05 authoritative byte receipt must repeat exact attachment, object, version and digest',async()=>{
    for(const delta of [{attachmentId:'82'},{serviceType:'groom'},{objectId:'object-other'},{objectVersion:'fixed-v12'},{size:500},{sha256:'1'.repeat(64)},{type:'image/jpeg'},
      {viewer:{...viewer,epoch:2}},{slot:{...slot,service:'22'}}]){
      const f=fixture({read:(p,s,lease)=>lease(mutation(p,delta))});await deny(f);assert.deepEqual(f.trace,['authorize','read']);once(f.reads)
    }
  })
  await group('06 bounds/signature/digest reject wrong bytes; source lease always closed',async()=>{
    for(const data of [png.subarray(1),Buffer.alloc(png.length),Buffer.from(png).fill(0xab,png.length-1)]){
      const f=fixture({read:(p,s,lease)=>lease(p,data)});await deny(f);assert.ok(!f.trace.includes('image'));once(f.reads);assert.ok(allWiped(f))
    }
    const f=fixture({hash(){throw Error('private digest error')}});await deny(f);once(f.reads);assert.ok(allWiped(f))
  })
  await group('07 replacement or revocation after byte transfer makes no local image',async()=>{
    for(const replace of [()=>null,p=>mutation(p,{objectVersion:'fixed-v12'}),p=>mutation(p,{status:'interrupted'}),p=>mutation(p,{attachmentId:'82'})]){
      const f=fixture({authorize:(n,p)=>n===2?replace(p):p});await deny(f)
      assert.deepEqual(f.trace,['authorize','read','hash','authorize']);once(f.reads);assert.ok(allWiped(f))
    }
  })
  await group('08 authorization changed after local materialization; never exports stale image',async()=>{
    for(const replace of [()=>null,p=>mutation(p,{objectVersion:'fixed-v12'}),p=>mutation(p,{status:'in_progress'})]){
      const f=fixture({authorize:(n,p)=>n===3?replace(p):p});await deny(f);once(f.reads);once(f.locals);assert.ok(allWiped(f))
    }
  })
  await group('09 unsafe materialization refused; generated blob URL and temporary file accepted only',async()=>{
    for(const src of ['https://private.invalid/direct','data:image/png;base64,a','file:///example', 'blob:https://user@private.invalid/a',
      'blob:javascript:alert(1)','wxfile://tmp/../original','wxfile://tmp_a.png?share=true']){
      const f=fixture({image:(d,t,s,lease)=>lease(src)});await deny(f);once(f.locals);assert.ok(!f.trace.slice(f.trace.indexOf('image')+1).length)
    }
    const blob='blob:null/f72116af-bca7-4077-b563-e65d7b4d3605'
    const f=fixture({image:(d,t,s,lease)=>lease(blob)}),frame=await attempt(f);assert.equal(frame.src,blob);frame.release();once(f.locals)
  })
  await group('10 same account epoch rotation at every awaited authorization or byte boundary fails closed',async()=>{
    for(const stage of [1,2,3,'read','image']){
      const gate=deferred(),entered=deferred()
      const f=fixture({authorize:(n,p)=>stage===n?(entered.resolve(p),gate.promise):p,
        read:(p,s,l)=>stage==='read'?(entered.resolve(l(p)),gate.promise):l(p),
        image:(d,t,s,l)=>stage==='image'?(entered.resolve(l()),gate.promise):l()})
      const result=attempt(f),check=assert.rejects(result,failure)
      const value=await entered.promise;f.rotate({...viewer,epoch:2});gate.resolve(value)
      await check;await delay();once(f.reads);once(f.locals);assert.ok(allWiped(f))
    }
  })
  await group('11 cancel during initial authority request; no follow-on read after returned authority',async()=>{
    const gate=deferred();let signalled=0,p
    const f=fixture({authorize:(n,record,signal)=>{p=record;signal.onCancel(()=>signalled++);const off=signal.onCancel(()=>{throw Error('should be removed')});off();return gate.promise}})
    const job=f.reader.open(slot),check=assert.rejects(job.result,failure);job.cancel();job.cancel();await check
    gate.resolve(p);await delay();assert.equal(signalled,1);assert.deepEqual(f.trace,['authorize'])
  })
  await group('12 uncancellable late byte lease is disposed without hash or projection',async()=>{
    const gate=deferred(),entered=deferred();let notified=0
    const f=fixture({read:(p,s,lease)=>{entered.resolve(lease(p));s.onCancel(()=>notified++);return gate.promise}})
    const job=f.reader.open(slot),check=assert.rejects(job.result,failure),lease=await entered.promise
    job.cancel();await check;assert.equal(notified,1)
    gate.resolve(lease);await delay();once(f.reads);assert.deepEqual(f.trace,['authorize','read'])
  })
  await group('13 cancellation wipes adapter bytes and releases both late and already-issued local handles',async()=>{
    for(const stage of ['image','last']){
      const gate=deferred(),entered=deferred()
      const f=fixture({image:(d,t,s,l)=>stage==='image'?(entered.resolve(l()),gate.promise):l(),
        authorize:(n,p)=>stage==='last'&&n===3?(entered.resolve(p),gate.promise):p})
      const job=f.reader.open(slot),check=assert.rejects(job.result,failure),value=await entered.promise
      job.cancel();await check;assert.ok(allWiped(f));once(f.reads)
      if(stage==='last')once(f.locals)
      gate.resolve(value);await delay();once(f.locals)
    }
  })
  await group('14 timeout closes pending task; retry starts clean and never reuses result',async()=>{
    const gate=deferred();let C=0
    const f=fixture({timeoutMs:20,authorize:(n,p)=>++C===1?gate.promise:p})
    await deny(f);assert.deepEqual(f.trace,['authorize'])
    const next=await attempt(f);next.release();gate.resolve(f.grant({slot,viewer}));await delay()
    assert.deepEqual(f.trace,['authorize','authorize','read','hash','authorize','image','authorize']);once(f.reads);once(f.locals)
  })
  await group('15 simultaneous before/after reads do not swap slots and are independently disposable',async()=>{
    const f=fixture(),after={...slot,side:'after',asset:'2'}
    const [a,b]=await Promise.all([attempt(f),attempt(f,after)])
    assert.deepEqual(a.slot,slot);assert.deepEqual(b.slot,after);assert.notEqual(a.src,b.src)
    a.release();assert.equal(f.locals[0].released,1);assert.equal(f.locals[1].released,0);b.release()
    const mutationProbe={...slot};const later=attempt(f,mutationProbe);mutationProbe.asset='999'
    const pinned=await later;assert.equal(pinned.slot.asset,'1');pinned.release()
    once(f.reads);once(f.locals);assert.ok(allWiped(f))
  })
  console.log(JSON.stringify({readAdapterGroups:groups,syntheticFixtures:scenarios,sourceLeasesReleased:sourceReleased,localLeasesReleased:localReleased,externalFacilities:false}))
}
run().catch(e=>{console.error(e);process.exitCode=1})
