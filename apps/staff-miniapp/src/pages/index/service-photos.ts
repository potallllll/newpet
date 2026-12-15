import {getCurrentScope,onScopeDispose,ref,watch} from 'vue'
import {actionKey,miniapp} from '../../../../shared/k2'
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

export function servicePhotos(api:ReturnType<typeof miniapp>){
  const drafts=ref<Record<string,Record<string,Draft>>>({})
  const key=actionKey()
  type Scope=readonly string[]
  let owner:Scope|null=null,epoch=0,disposed=false,preparing=false

  function activeScope():Scope|null{
    const user=api.context.value, staff=user?.staff_context
    if(api.phase.value!=='ready'||user?.entry_mode!=='staff'||!user.platform_user_id||!staff?.store_id||!staff.staff_id
      || !['merchant_owner','store_staff'].includes(staff.role_key))return null
    // Compare the existing session in memory only; never copy it into a draft or write storage.
    const session=uni.getStorageSync('newpet:staff:token')
    if(typeof session!=='string'||!session)return null
    return [user.platform_user_id,staff.store_id,staff.staff_id,staff.role_key,uni.getAccountInfoSync().miniProgram.appId || '',session]
  }
  const same=(a:Scope|null,b:Scope|null)=>!!a&&!!b&&a.every((value,i)=>value===b[i])
  function reset(){++epoch;drafts.value={}}
  function bindScope(){
    const now=activeScope()
    if(now && !same(owner,now)){owner=now;reset()}
    return now
  }
  watch([api.phase,api.context],([phase])=>{
    if(phase==='ready')bindScope()
    else if(phase!=='checking'){owner=null;reset()}
  },{flush:'sync',immediate:true})
  if(getCurrentScope())onScopeDispose(()=>{disposed=true;owner=null;reset()})
  function captureScope(){
    const scope=bindScope(),n=epoch
    return ()=>!disposed&&n===epoch&&same(scope,activeScope())
  }

  async function choose(id:string,group:Group,stage:Stage,isCurrent:()=>boolean){
    const active=captureScope()
    if(preparing||!active()||!isCurrent())return
    let file
    try{file=await uni.chooseImage({count:1,sourceType:['album','camera'],sizeType:['compressed']})}
    catch(e){if(String((e as {errMsg?:string}).errMsg).includes('cancel'))return;throw e}
    const path=file.tempFilePaths[0]
    if(!path||preparing||!active()||!isCurrent())return
    const slot=group+':'+stage
    drafts.value[id]??={}
    drafts.value[id][slot]={group,stage,attempt:{phase:'selected',path,uploadKey:key([id,slot],true)}}
  }

  function mediaPath(id:unknown){
    // MediaId is opaque in the frozen contract, not necessarily a numeric database ID.
    if(typeof id!=='string'||id.length>382||!/\S/.test(id)||Array.from(id).length>191||id==='.'||id==='..')
      throw new Error('图片引用不合法。')
    return '/media/'+encodeURIComponent(id)+'/complete'
  }

  async function prepare(id:string,isCurrent:()=>boolean):Promise<S['ServicePhoto'][]>{
    if(preparing)throw new Error('照片正在处理，请稍后。')
    const active=captureScope()
    const result:S['ServicePhoto'][]=[]
    const scoped=()=>{if(!active()||!isCurrent())throw new Error('服务或登录状态已切换，请重新打开。')}
    scoped()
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
          if(typeof intent.upload_url!=='string'||!/^https:\/\//.test(intent.upload_url))throw new Error('图片上传地址无效。')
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
  return {drafts,choose,prepare,reset,captureScope}
}
