import type {components} from '../../api-types'
import {actionKey,miniapp} from '../../../../../shared/k2'
import {imageBytes,imageMime} from './service-photos'
type S=components['schemas']
export type LocalPhoto={path:string,key:string,asset?:string}
const key=actionKey()
export async function choosePictures(limit:number):Promise<LocalPhoto[]>{
  if(limit<=0)throw new Error('最多可选 20 张。')
  try{
    const chosen=await uni.chooseImage({count:Math.min(limit,9),sourceType:['album','camera'],sizeType:['compressed']})
    const paths=Array.isArray(chosen.tempFilePaths)?chosen.tempFilePaths:[chosen.tempFilePaths]
    return paths.filter(Boolean).slice(0,limit).map(path=>({path,key:key(path,true)}))
  }catch(e){if(String((e as {errMsg?:string}).errMsg).includes('cancel'))return [];throw e}
}
export async function preparePictures(api:ReturnType<typeof miniapp>,files:LocalPhoto[],purpose:'boarding_care'|'boarding_health',active:()=>boolean){
  for(const file of files){
    if(!active())throw new Error('记录已切换。')
    if(file.asset)continue
    const bytes=await imageBytes(file.path), mime=imageMime(bytes)
    if(!active())throw new Error('记录已切换。')
    const intent=await api.call<S['MediaUpload']>('/media/upload-intents','POST',{media_purpose:purpose,mime_type:mime,size_bytes:bytes.byteLength},file.key)
    if(!active())throw new Error('记录已切换。')
    if(!/^https:\/\//i.test(intent.upload_url))throw new Error('图片上传地址无效。')
    const res=await uni.request({url:intent.upload_url,method:'PUT',data:bytes,header:{'Content-Type':mime}})
    if(!active())throw new Error('记录已切换。')
    if(res.statusCode<200 || res.statusCode>=300){file.key=key(file.path,true);throw new Error('照片上传失败，请重试。')}
    const ack=await api.call<S['Ack']>('/media/'+encodeURIComponent(intent.media_id)+'/complete','POST',undefined,file.key+'-verify')
    if(!ack.acknowledged)throw new Error('照片尚未通过校验。')
    file.asset=intent.media_id
  }
  return files.map(f=>f.asset!)
}
