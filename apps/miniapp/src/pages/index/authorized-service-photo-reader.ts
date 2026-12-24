import {isId,localFrame,matches,parts} from './service-photos'
import type {Frame,FrameRead,PhotoReader,PhotoSlot} from './service-photos'

export type PhotoViewer=Readonly<{audience:'customer',user:string,epoch:number}>
export type PhotoRequest=Readonly<{slot:PhotoSlot,viewer:PhotoViewer}>
type ImageType='image/png'|'image/jpeg'
export type AuthorizedPhoto=Readonly<PhotoRequest&{
  purpose:'service_photo'
  status:'completed'
  serviceType:'wash'|'groom'
  active:true
  attachmentId:string
  objectId:string
  objectVersion:string
  type:ImageType
  size:number
  sha256:string
}>
export type PhotoReadSignal=Readonly<{cancelled:boolean,onCancel:(fn:()=>void)=>()=>void}>
type Disposable={release:()=>void}
type ByteLease=Readonly<Disposable&{photo:AuthorizedPhoto,bytes:Uint8Array}>
type LocalImage=Readonly<Disposable&{src:string}>

// Only a trusted authority may implement this port. It must determine visibility
// and active attachment from the actual caller's current authenticated session,
// not echo the supplied hint. read must reauthorize at the true bytes boundary and
// return that exact immutable version, never a reusable gateway URL.
export interface AuthorizedPhotoSource {
  authorize(request:PhotoRequest,signal:PhotoReadSignal):Promise<AuthorizedPhoto|null>
  // A completed lease transfers disposal responsibility to the adapter; a
  // cancellation notification must not dispose an already transferred lease.
  read(photo:AuthorizedPhoto,signal:PhotoReadSignal):Promise<ByteLease|null>
}
export interface PhotoMemory {
  // A platform primitive; it must hash the provided bytes without modifying them.
  hash(bytes:Uint8Array,signal:PhotoReadSignal):Promise<string>
  // Must copy into a fresh, unshared, disposable local image (memory or an
  // ephemeral temp file). No persistence, sharing or network requests.
  image(bytes:Uint8Array,type:ImageType,signal:PhotoReadSignal):Promise<LocalImage>
}

const byteLimit=10*1024*1024,maxWaitMs=10000
const safeOpaque=/^[a-z0-9][a-z0-9._~-]{0,190}$/i
const digest=/^[0-9a-f]{64}$/
const groupIds=new Set(parts.map(([part])=>part))
const png=[0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a],jpeg=[0xff,0xd8,0xff]
const unavailable=()=>new Error('照片暂不可用。')
const quietly=(f:()=>void)=>{try{f()}catch{/* release or cancellation never provides a user-visible error */}}
const release=(v:Disposable|null|undefined)=>quietly(()=>v?.release())

function sameViewer(a:PhotoViewer|null|undefined,b:PhotoViewer):boolean{
  return !!a&&a.audience===b.audience&&a.user===b.user&&a.epoch===b.epoch
}
function requestFor(input:PhotoSlot,viewer:PhotoViewer|null):PhotoRequest{
  if(!viewer||viewer.audience!=='customer'||!Number.isSafeInteger(viewer.epoch)||viewer.epoch<1||
    !input||input.user!==viewer.user||![input.store,input.user,input.pet,input.service,input.version].every(isId)||
    !groupIds.has(input.part)||!['before','after'].includes(input.side)||!opaque(input.asset))throw unavailable()
  // An exact local snapshot, not an authorization decision.
  const {store,user,pet,service,version,part,side,asset}=input
  return Object.freeze({slot:Object.freeze({store,user,pet,service,version,part,side,asset}),
    viewer:Object.freeze({audience:viewer.audience,user:viewer.user,epoch:viewer.epoch})})
}
const opaque=(s:unknown)=>typeof s==='string'&&safeOpaque.test(s)
function receipt(raw:AuthorizedPhoto|null|undefined,req:PhotoRequest):AuthorizedPhoto{
  if(!raw||raw.purpose!=='service_photo'||raw.status!=='completed'||
    (raw.serviceType!=='wash'&&raw.serviceType!=='groom')||raw.active!==true||!sameViewer(raw.viewer,req.viewer)||
    !matches(raw.slot,req.slot)||!isId(raw.attachmentId)||!opaque(raw.objectId)||!opaque(raw.objectVersion)||
    (raw.type!=='image/png'&&raw.type!=='image/jpeg')||!Number.isSafeInteger(raw.size)||
    raw.size<(raw.type==='image/png'?png.length:jpeg.length)||raw.size>byteLimit||
    typeof raw.sha256!=='string'||!digest.test(raw.sha256))throw unavailable()
  const {purpose,status,serviceType,active,attachmentId,objectId,objectVersion,type,size,sha256}=raw
  return Object.freeze({...req,purpose,status,serviceType,active,attachmentId,objectId,objectVersion,type,size,sha256})
}
function requireSame(raw:AuthorizedPhoto|null|undefined,photo:AuthorizedPhoto){
  const next=receipt(raw,photo)
  if(next.serviceType!==photo.serviceType||next.attachmentId!==photo.attachmentId||next.objectId!==photo.objectId||next.objectVersion!==photo.objectVersion||
    next.type!==photo.type||next.size!==photo.size||next.sha256!==photo.sha256)throw unavailable()
}
function safeLocal(src:unknown):src is string{
  return localFrame(src)&&src.length<=512&&(
    /^blob:(?:null|https?:\/\/[^\s\/?#@\\]+)\/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(src)||
    /^wxfile:\/\/tmp(?:_|\/)[a-z0-9_-]+(?:\.[a-z0-9]+)?$/i.test(src)
  )
}

// This factory is deliberately never registered by the app. Current-session
// identity is an ephemeral generation, not a bearer credential. It MUST advance
// for every new authentication, including a replacement session of the same user.
export function createAuthorizedPhotoReader(
  source:AuthorizedPhotoSource,memory:PhotoMemory,currentViewer:()=>PhotoViewer|null,timeoutMs=maxWaitMs
):PhotoReader{
  if(!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>maxWaitMs)throw unavailable()
  return {open(input:PhotoSlot):FrameRead{
    let req:PhotoRequest
    try{req=requestFor(input,currentViewer())}catch{return {result:Promise.reject(unavailable()),cancel(){}}}
    let settled=false,cancelled=false,bytes:Uint8Array|undefined,image:LocalImage|undefined
    let resolve!: (frame:Frame)=>void,reject!: (reason:Error)=>void
    const hooks=new Set<()=>void>()
    const signal:PhotoReadSignal=Object.freeze({
      get cancelled(){return cancelled},
      onCancel(fn:()=>void){
        if(cancelled){quietly(fn);return ()=>{}}
        if(settled)return ()=>{}
        hooks.add(fn);return ()=>{hooks.delete(fn)}
      }
    })
    const result=new Promise<Frame>((res,rej)=>{resolve=res;reject=rej})
    const timer=setTimeout(stop,timeoutMs)
    function wipe(){bytes?.fill(0);bytes=undefined}
    function stop(){
      if(settled)return
      settled=true;cancelled=true;clearTimeout(timer)
      for(const fn of [...hooks])quietly(fn)
      hooks.clear();wipe();const pending=image;image=undefined;release(pending);reject(unavailable())
    }
    function guard(){
      if(settled||!sameViewer(currentViewer(),req.viewer))throw unavailable()
    }
    async function run(){
      guard()
      const first=await source.authorize(req,signal)
      guard()
      const photo=receipt(first,req)
      const lease=await source.read(photo,signal)
      try{
        guard()
        if(!lease||typeof lease.release!=='function')throw unavailable()
        requireSame(lease.photo,photo)
        const data=lease.bytes,magic=photo.type==='image/png'?png:jpeg
        if(!(data instanceof Uint8Array)||data.length!==photo.size||!magic.every((b,i)=>data[i]===b))throw unavailable()
        bytes=new Uint8Array(data)
      }finally{release(lease)}
      guard()
      const hashed=await memory.hash(bytes,signal)
      guard()
      if(hashed!==photo.sha256)throw unavailable()

      // No local image until the current attachment and immutable byte receipt
      // are still authoritative after transfer. Do not publish until a second
      // recheck after local materialization (an asynchronous platform step).
      const afterBytes=await source.authorize(req,signal)
      guard();requireSame(afterBytes,photo)
      const created=await memory.image(bytes,photo.type,signal)
      wipe()
      if(settled){release(created);return}
      image=created
      guard()
      const src=created?.src
      if(!created||typeof created.release!=='function'||!safeLocal(src))throw unavailable()
      const beforeDelivery=await source.authorize(req,signal)
      guard();requireSame(beforeDelivery,photo)
      image=undefined;settled=true;clearTimeout(timer);hooks.clear()
      let live=true
      resolve(Object.freeze({slot:req.slot,src,release(){if(live){live=false;release(created)}}}))
    }
    void run().catch(stop)
    return {result,cancel:stop}
  }}
}
