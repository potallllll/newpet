// Persist only an opaque request fingerprint + original idempotency key. Never a token or payload.
import { sha256 } from '@noble/hashes/sha256'
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils'
type Ticket = {slot:string,key:string,fresh:boolean}
export function reserveMutation(scope:string[],path:string,method:string,data:unknown,key:string):Ticket {
  const canonical=JSON.stringify([scope,path,method,data],(_,v)=>v && typeof v==='object'&&!Array.isArray(v)
    ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v)
  const slot='newpet:pending:v1:'+bytesToHex(sha256(utf8ToBytes(canonical)))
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
