import type {components} from '../../api-types'
import type {InjectionKey} from 'vue'

type S=components['schemas']
export type Result=S['CustomerService']
export type Part=S['ServicePhoto']['comparison_group']
export type Side=S['ServicePhoto']['media_stage']
export const parts:ReadonlyArray<[Part,string]>=[
  ['skin','皮肤'],['ears','耳道'],['eyes','眼睛'],['mouth','口腔'],['nails','指甲'],['coat','毛发'],['full_body','全身']
]
export type Group={part:Part,label:string,before?:string,after?:string}
const validParts=new Set<string>(parts.map(([part])=>part))
export const isId=(s:unknown): s is string=>typeof s==='string'&&/^[1-9]\d{0,19}$/.test(s)&&(s.length<20||s<='18446744073709551615')

// These are slots on ONE authorized service result, never a pet/date album query.
// Repeated assets or ambiguous slots cannot safely be paired.
export function photoGroups(raw:unknown):Group[]|null {
  if(!Array.isArray(raw)||raw.length>2*parts.length)return null
  const found=new Map<Part,Group>(),seen=new Set<string>()
  for(const item of raw){
    if(!item||typeof item!=='object'||!validParts.has(item.comparison_group)||
      !['before','after'].includes(item.media_stage)||typeof item.media_asset_ref!=='string'||
      !item.media_asset_ref.trim()||item.media_asset_ref.length>191||seen.has(item.media_asset_ref))return null
    const part=item.comparison_group as Part,side=item.media_stage as Side
    const group=found.get(part)??{part,label:parts.find(([p])=>p===part)![1]}
    if(group[side]!==undefined)return null
    group[side]=item.media_asset_ref;seen.add(item.media_asset_ref);found.set(part,group)
  }
  return parts.flatMap(([part])=>found.has(part)?[found.get(part)!]:[])
}

export function isWashResult(row:Result|null):row is Result{
  return !!row&&row.service_customer_status==='completed'&&
    (row.service_type==='wash'||row.service_type==='groom')&&isId(row.service_result_version)
}
export type PhotoScope=Readonly<{store:string,user:string,pet:string,service:string,version:string}>
export type PhotoSlot=Readonly<PhotoScope&{part:Part,side:Side,asset:string}>
export type Frame=Readonly<{slot:PhotoSlot,src:string,release:()=>void}>
export type FrameRead={result:Promise<Frame>,cancel:()=>void}
// No operational transport is registered. A future adapter must reauthorize each
// read against the active session and parent, and return disposable LOCAL images
// only. A media ID, remote/signed URL or a client-side binding is not authority.
export type PhotoReader={open:(slot:PhotoSlot)=>FrameRead}
export const photoReaderKey:InjectionKey<PhotoReader>=Symbol('authorized service photo frames')

export function matches(a:PhotoSlot,b:PhotoSlot):boolean{
  return !!a&&a.store===b.store&&a.user===b.user&&a.pet===b.pet&&a.service===b.service&&
    a.version===b.version&&a.part===b.part&&a.side===b.side&&a.asset===b.asset
}
export function localFrame(src:unknown):src is string{
  return typeof src==='string'&&/^(?:blob:[^\s]+|wxfile:\/\/tmp(?:_|\/)[^\s?#]+)$/.test(src)
}
