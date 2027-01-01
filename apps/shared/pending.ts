// Persist only an opaque request fingerprint + original idempotency key. Never a token or payload.
import { sha256 } from '@noble/hashes/sha256'
import { bytesToHex } from '@noble/hashes/utils'
// WeChat iOS may not expose the browser's TextEncoder. Keep precisely the same
// UTF-8 bytes as TextEncoder (including replacement for isolated surrogates) so
// existing persistent v1 request slots and their original keys are still found.
// Do not install a global polyfill or change the fingerprint/key namespace.
export function pendingUtf8(text:string):Uint8Array {
  const bytes=new Uint8Array(text.length*3)
  let offset=0
  for(let i=0;i<text.length;i++){
    let cp=text.charCodeAt(i)
    if(cp>=0xd800&&cp<=0xdbff){
      const low=text.charCodeAt(i+1)
      if(low>=0xdc00&&low<=0xdfff){
        cp=0x10000+((cp-0xd800)<<10)+(low-0xdc00);i++
      }else cp=0xfffd
    }else if(cp>=0xdc00&&cp<=0xdfff)cp=0xfffd
    if(cp<=0x7f)bytes[offset++]=cp
    else if(cp<=0x7ff){bytes[offset++]=0xc0|(cp>>6);bytes[offset++]=0x80|(cp&0x3f)}
    else if(cp<=0xffff){bytes[offset++]=0xe0|(cp>>12);bytes[offset++]=0x80|((cp>>6)&0x3f);bytes[offset++]=0x80|(cp&0x3f)}
    else {bytes[offset++]=0xf0|(cp>>18);bytes[offset++]=0x80|((cp>>12)&0x3f);bytes[offset++]=0x80|((cp>>6)&0x3f);bytes[offset++]=0x80|(cp&0x3f)}
  }
  return bytes.subarray(0,offset)
}
type Ticket = {slot:string,key:string,fresh:boolean}
export function reserveMutation(scope:string[],path:string,method:string,data:unknown,key:string):Ticket {
  const canonical=JSON.stringify([scope,path,method,data],(_,v)=>v && typeof v==='object'&&!Array.isArray(v)
    ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v)
  const slot='newpet:pending:v1:'+bytesToHex(sha256(pendingUtf8(canonical)))
  const previous=uni.getStorageSync(slot)
  if(previous!=='' && previous!=null){
    if(typeof previous!=='string'||!/^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$/.test(previous))throw Error('原单请求记录异常，请核对后再试。')
    return {slot,key:previous,fresh:false}
  }
  uni.setStorageSync(slot,key)
  if(uni.getStorageSync(slot)!==key)throw Error('无法保存原单重试记录，本次未提交。')
  return {slot,key,fresh:true}
}
export function releaseMutation(t:Ticket){
  try{if(uni.getStorageSync(t.slot)===t.key)uni.removeStorageSync(t.slot)}catch{/* Retaining the key safely replays the original receipt. */}
}
