import {ref} from 'vue'
import {actionKey,miniapp} from '../../../../shared/k2'
import type {components} from '../../api-types'
type S=components['schemas']
export type Group=S['ServicePhoto']['comparison_group']
export type Stage=S['ServicePhoto']['media_stage']
type Draft={group:Group,stage:Stage,path:string,uploadKey:string,asset?:string}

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
  async function choose(id:string,group:Group,stage:Stage,isCurrent:()=>boolean){
    let file
    try{file=await uni.chooseImage({count:1,sourceType:['album','camera'],sizeType:['compressed']})}
    catch(e){if(String((e as {errMsg?:string}).errMsg).includes('cancel'))return;throw e}
    const path=file.tempFilePaths[0]
    if(!path || !isCurrent())return
    const slot=group+':'+stage
    drafts.value[id]??={}
    drafts.value[id][slot]={group,stage,path,uploadKey:key([id,slot],true)}
  }
  async function prepare(id:string,isCurrent:()=>boolean):Promise<S['ServicePhoto'][]>{
    const result:S['ServicePhoto'][]=[]
    for(const file of Object.values(drafts.value[id] || {})){
      if(!isCurrent())throw new Error('服务已切换，请重新打开。')
      if(!file.asset){
        const bytes=await imageBytes(file.path), mime=imageMime(bytes)
        const intent=await api.call<S['MediaUpload']>('/media/upload-intents','POST',
          {media_purpose:'service_photo',mime_type:mime,size_bytes:bytes.byteLength},file.uploadKey)
        if(!isCurrent())throw new Error('服务已切换。')
        if(!/^https:\/\//.test(intent.upload_url))throw new Error('图片上传地址无效。')
        const sent=await uni.request({url:intent.upload_url,method:'PUT',data:bytes,header:{'Content-Type':mime}})
        if(sent.statusCode<200 || sent.statusCode>=300){
          file.uploadKey=key([id,file.group,file.stage],true)
          throw new Error('照片上传失败，请重试。')
        }
        if(!isCurrent())throw new Error('服务已切换。')
        const ack=await api.call<S['Ack']>('/media/'+encodeURIComponent(intent.media_id)+'/complete','POST',undefined,file.uploadKey+'-verify')
        if(!ack.acknowledged)throw new Error('照片尚未通过校验。')
        file.asset=intent.media_id
      }
      result.push({comparison_group:file.group,media_stage:file.stage,media_asset_ref:file.asset})
    }
    return result
  }
  return {drafts,choose,prepare}
}
