import {getCurrentScope,onScopeDispose,ref,watch} from 'vue'
import {actionKey,miniapp} from '../../../../../shared/k2'
import type {components} from '../../api-types'
type S=components['schemas']
export type Group=S['ServicePhoto']['comparison_group']
export type Stage=S['ServicePhoto']['media_stage']
type PhotoAttempt=
  | {phase:'selected',path:string,uploadKey:string}
  | {phase:'confirm',mediaId:string,confirmKey:string}
  | {phase:'verified',mediaId:string}
type Draft={group:Group,stage:Stage,attempt:PhotoAttempt}

export function imageBytes(path:string):Promise<ArrayBuffer>{
  return new Promise((resolve,reject)=>uni.getFileSystemManager().readFile({
    filePath:path,success:res=>resolve(res.data as ArrayBuffer),fail:reject
  }))
}
export function imageMime(bytes:ArrayBuffer){
  const b=new Uint8Array(bytes)
  if(b[0]===0xff && b[1]===0xd8 && b[2]===0xff)return 'image/jpeg'
  if(b[0]===0x89 && b[1]===0x50 && b[2]===0x4e && b[3]===0x47)return 'image/png'
  if(b[0]===0x52 && b[1]===0x49 && b[2]===0x46 && b[3]===0x46 && b[8]===0x57 && b[9]===0x45 && b[10]===0x42 && b[11]===0x50)return 'image/webp'
  throw new Error('请选择 JPEG、PNG 或 WebP 图片。')
}

export function validMediaRef(value:unknown):value is string{
  return typeof value==='string' && value.length<=382 && /\S/.test(value) && Array.from(value).length<=191
}
export function dated(value:unknown):value is string{
  if(typeof value!=='string'||!/^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/i.test(value))return false
  const day=value.slice(0,10),midnight=new Date(day+'T00:00:00Z')
  return Number.isFinite(Date.parse(value))&&Number.isFinite(midnight.valueOf())&&midnight.toISOString().slice(0,10)===day
}
function uploadUrl(value:unknown):value is string{
  // Validate without normalizing/rebuilding a signed capability. DNS-only fallback works in
  // miniapp runtimes without URL; the issuer/gateway remains authoritative for scope and expiry.
  if(typeof value!=='string'||/[^\x21-\x7E]|[\\#]/.test(value)||/%(?![a-f0-9]{2})/i.test(value))return false
  const authority=/^https:\/\/([^/?#]+)/i.exec(value)?.[1]
  const hostPort=authority?.match(/^(\[[a-f0-9:.]+\]|[a-z0-9.-]+)(?::(\d{1,5}))?$/i)
  if(!hostPort || (hostPort[2]!==undefined && (+hostPort[2]<1 || +hostPort[2]>65535)))return false
  const host=hostPort[1]
  if(host.startsWith('[')){
    try{return typeof URL!=='undefined' && !!new URL(value).hostname}catch{return false}
  }
  const name=host.replace(/\.$/,'')
  if(name.length>253 || !name.split('.').every(part=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(part)))return false
  // Numeric hosts must have a canonical IPv4 form, not a browser-dependent short form.
  return !/^[\d.]+$/.test(name) || (name.split('.').length===4
    && name.split('.').every(part=>/^(0|[1-9]\d{0,2})$/.test(part)&&+part<=255))
}

export function servicePhotos(api:ReturnType<typeof miniapp>,onScopeLost:()=>void=()=>{}){
  const drafts=ref<Record<string,Record<string,Draft>>>({})
  const key=actionKey()
  const pickerTickets=new Map<string,Map<string,object>>()
  type Scope={user:string,store:string,staff:string,role:string,app:string,session:string}
  let owner:Scope|null=null,epoch=0,disposed=false,preparing=false
  const app=()=>uni.getAccountInfoSync().miniProgram.appId || ''
  const credential=()=>{
    try{return uni.getStorageSync('newpet:staff:token')}catch{return ''}
  }
  const ownsCredential=()=>!!owner&&owner.session===credential()&&owner.app===app()

  function activeScope():Scope|null{
    const user=api.context.value, staff=user?.staff_context
    if(api.phase.value!=='ready'||user?.entry_mode!=='staff'||!user.platform_user_id||!staff?.store_id||!staff.staff_id
      || !['merchant_owner','store_staff'].includes(staff.role_key))return null
    // Compare the existing session in memory only; never copy it into a draft or write storage.
    const session=credential()
    if(typeof session!=='string'||!session)return null
    return {user:user.platform_user_id,store:staff.store_id,staff:staff.staff_id,role:staff.role_key,app:app(),session}
  }
  const same=(a:Scope|null,b:Scope|null)=>!!a&&!!b&&a.user===b.user&&a.store===b.store&&a.staff===b.staff
    &&a.role===b.role&&a.app===b.app&&a.session===b.session
  function canKeepRecovery(){
    const checked=api.phase.value
    return !disposed&&((checked==='checking'||checked==='retry')?ownsCredential():same(owner,activeScope()))
  }
  function reset(){++epoch;drafts.value={};pickerTickets.clear()}
  function moveScope(now:Scope|null){
    const left=!!owner
    owner=now;reset()
    if(left)onScopeLost()
  }
  function bindScope(){
    const now=activeScope()
    if(now&&!same(owner,now))moveScope(now)
    return now
  }
  watch([api.phase,api.context],([phase,context],[previous])=>{
    if(phase==='ready'){
      // boot() clears context synchronously before it sets checking. A resolved unassigned
      // staff session, including a missing final DTO, is different and cannot keep old media.
      if(context==null&&previous==='ready'){
        if(owner&&!ownsCredential())moveScope(null)
        return
      }
      if(!bindScope()&&owner)moveScope(null)
    }else if(owner&&((phase!=='checking'&&phase!=='retry')||!ownsCredential()))moveScope(null)
  },{flush:'sync',immediate:true})
  if(getCurrentScope())onScopeDispose(()=>{disposed=true;owner=null;reset()})
  function captureScope(){
    const scope=bindScope(),n=epoch
    return ()=>!disposed&&n===epoch&&same(scope,activeScope())
  }

  async function choose(id:string,group:Group,stage:Stage,isCurrent:()=>boolean){
    const active=captureScope()
    if(preparing||!active()||!isCurrent())return
    const slot=group+':'+stage,previous=drafts.value[id]?.[slot]?.attempt
    if(previous?.phase==='confirm')return
    const tickets=pickerTickets.get(id)||new Map<string,object>()
    const ticket={}
    pickerTickets.set(id,tickets);tickets.set(slot,ticket)
    const stillPicking=()=>!preparing&&active()&&isCurrent()&&pickerTickets.get(id)===tickets
      &&tickets.get(slot)===ticket&&drafts.value[id]?.[slot]?.attempt===previous
    try{
      const file=await uni.chooseImage({count:1,sourceType:['album','camera'],sizeType:['compressed']})
      const path=Array.isArray(file?.tempFilePaths)?file.tempFilePaths[0]:undefined
      if(typeof path!=='string'||!path||!stillPicking())return
      drafts.value[id]??={}
      drafts.value[id][slot]={group,stage,attempt:{phase:'selected',path,uploadKey:key([id,slot],true)}}
    }catch(e){if(stillPicking()&&!String((e as {errMsg?:string}|null)?.errMsg).includes('cancel'))throw e}
    finally{
      if(pickerTickets.get(id)===tickets&&tickets.get(slot)===ticket){
        tickets.delete(slot);if(!tickets.size)pickerTickets.delete(id)
      }
    }
  }

  function remove(id:string,group:Group,stage:Stage){
    const slot=group+':'+stage,tickets=pickerTickets.get(id),row=drafts.value[id]
    tickets?.delete(slot);if(!tickets?.size)pickerTickets.delete(id)
    if(row){delete row[slot];if(!Object.keys(row).length)delete drafts.value[id]}
  }

  function mediaPath(id:unknown){
    // MediaId is opaque in the frozen contract, not necessarily a numeric database ID.
    if(!validMediaRef(id)||id==='.'||id==='..')
      throw new Error('图片引用不合法。')
    return '/media/'+encodeURIComponent(id)+'/complete'
  }

  async function prepare(id:string,isCurrent:()=>boolean):Promise<S['ServicePhoto'][]>{
    if(preparing)throw new Error('照片正在处理，请稍后。')
    const active=captureScope()
    const result:S['ServicePhoto'][]=[]
    const scoped=()=>{if(!active()||!isCurrent())throw new Error('服务或登录状态已切换，请重新打开。')}
    scoped()
    pickerTickets.delete(id)
    preparing=true
    try{
      for(const [slot,file] of Object.entries(drafts.value[id] || {})){
        const assertDraft=()=>{
          scoped()
          if(drafts.value[id]?.[slot]!==file)throw new Error('照片已更换，请重新核对。')
        }
        assertDraft()
        if(file.attempt.phase==='selected'){
          const selected=file.attempt
          const bytes=await imageBytes(selected.path),mime=imageMime(bytes)
          assertDraft()
          const intent=await api.call<S['MediaUpload']>('/media/upload-intents','POST',
            {media_purpose:'service_photo',mime_type:mime,size_bytes:bytes.byteLength},selected.uploadKey)
          assertDraft()
          mediaPath(intent?.media_id)
          if(!uploadUrl(intent.upload_url)||!dated(intent.expires_at))throw new Error('图片上传授权响应无效。')
          // Once starting PUT, even an unsuccessful response may leave a staged object.
          // Keep only its original reference and confirmation key, not bytes, file path or URL.
          file.attempt={phase:'confirm',mediaId:intent.media_id,confirmKey:selected.uploadKey+'-verify'}
          const sent=await uni.request({url:intent.upload_url,method:'PUT',data:bytes,header:{'Content-Type':mime}})
          assertDraft()
          if(!Number.isInteger(sent?.statusCode)||sent.statusCode<200||sent.statusCode>=300)
            throw new Error('照片上传结果待核对。')
        }
        const attempt=file.attempt
        if(attempt.phase==='confirm'){
          const ack=await api.call<S['Ack']>(mediaPath(attempt.mediaId),'POST',undefined,attempt.confirmKey)
          assertDraft()
          if(ack?.acknowledged!==true)throw new Error('照片尚未通过校验。')
          file.attempt={phase:'verified',mediaId:attempt.mediaId}
        }
        if(file.attempt.phase!=='verified')throw new Error('照片尚未通过校验。')
        result.push({comparison_group:file.group,media_stage:file.stage,media_asset_ref:file.attempt.mediaId})
      }
      return result
    }finally{preparing=false}
  }
  return {drafts,choose,remove,prepare,reset,captureScope,canKeepRecovery}
}
