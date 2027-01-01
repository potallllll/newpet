import {getCurrentInstance,getCurrentScope,inject,onScopeDispose,shallowRef,type InjectionKey} from 'vue'
import {isId} from '../../../../shared/wire-values'
import {localFrame} from './service-photos'

/** A typed renderer extension, not a grant. No transport, URL signer or provider is
 * registered by the app. An approved reader must reauthorize the viewer and purpose for each open. In particular the service-photo lease is purpose-specific
 * and cannot be repurposed for an owner avatar or a public product. */
export type ThumbnailSubject=Readonly<{purpose:'pet-avatar'|'product-thumbnail',viewer:string,store:string,resource:string,asset:string}>
export type ThumbnailFrame={subject:ThumbnailSubject,local:string,release:()=>void}
export interface ApprovedThumbnailReader{open:(subject:ThumbnailSubject)=>Promise<ThumbnailFrame>}
export const thumbnailReaderKey:InjectionKey<ApprovedThumbnailReader>=Symbol('purpose-scoped approved thumbnail frames')
const same=(a:ThumbnailSubject,b:ThumbnailSubject)=>a?.purpose===b.purpose&&a.viewer===b.viewer&&a.store===b.store&&a.resource===b.resource&&a.asset===b.asset
const acceptable=(s:ThumbnailSubject)=>['pet-avatar','product-thumbnail'].includes(s.purpose)&&[s.viewer,s.store,s.resource,s.asset].every(isId)
export function scopedThumbnails(explicit?:ApprovedThumbnailReader|null){
 const reader=explicit===undefined?(getCurrentInstance()?inject(thumbnailReaderKey,null):null):explicit
 const urls=shallowRef<Record<string,string>>({}),frames=new Map<string,ThumbnailFrame>();let epoch=0
 function dispose(frame?:ThumbnailFrame){try{frame?.release()}catch{/* A failed renderer must not retain a stale visible frame. */}}
 function reset(){epoch++;urls.value={};for(const f of frames.values())dispose(f);frames.clear()}
 function drop(resource:string,url:unknown){if(urls.value[resource]!==url)return;const copy={...urls.value};delete copy[resource];urls.value=copy;const f=frames.get(resource);frames.delete(resource);dispose(f)}
 async function replace(subjects:ThumbnailSubject[],current:(s:ThumbnailSubject)=>boolean){
  reset();const n=epoch
  if(!reader)return // MediaId is metadata, never a URL or the authority to make a generic download.
  for(const s of subjects){
   if(n!==epoch)return
   if(!acceptable(s)||!current(s))continue
   let f:ThumbnailFrame|undefined
   try{
    f=await reader.open(s)
    if(n!==epoch||!current(s)||!f||typeof f.release!=='function'||!same(f.subject,s)||!localFrame(f.local)){dispose(f);continue}
    dispose(frames.get(s.resource));frames.set(s.resource,f);urls.value={...urls.value,[s.resource]:f.local}
   }catch{dispose(f)}
  }
 }
 if(getCurrentScope())onScopeDispose(reset)
 return {urls,reset,drop,replace}
}
