import {isId} from '../../../../shared/wire-values'
import {readableStay} from './customer-records'
import {customerRecordList} from './customer-record-list'
import {ref} from 'vue'
import type {components} from '../../api-types'
import {miniapp} from '../../../../shared/k2'
type S=components['schemas']
type Row=S['CustomerBoarding']
export function ownBoarding(api:ReturnType<typeof miniapp>,currentStore:()=>string){
  const page=customerRecordList<Row>(api,currentStore,store=>'/customer/stores/'+store+'/boardings?limit=20',
    readableStay,r=>r.boarding_id,'寄养记录')
  const row=ref<Row|null>(null),error=page.error
  let selection=0
  const owner=()=>api.context.value?.platform_user_id || ''
  function reset(){page.reset();selection++;row.value=null}
  async function open(boardingId:string,current:()=>boolean=()=>true){
    const seq=++selection,viewer=api.context.value,store=currentStore()
    row.value=null;error.value=''
    if(!isId(viewer?.platform_user_id)||!isId(store)||!isId(boardingId)||!current())return false
    const active=()=>seq===selection&&viewer===api.context.value&&store===currentStore()&&current()
    try{
      const r=await api.call<Row>('/customer/stores/'+store+'/boardings/'+boardingId)
      if(!active())return false
      if(!readableStay(r)||r.boarding_id!==boardingId)throw Error('Unexpected boarding')
      row.value=r;return true
    }catch{if(active())error.value='暂时无法核对这条寄养记录，请重试。';return false}
  }
  async function preview(mediaId:string){
    const seq=selection,id=owner(),store=currentStore()
    if(!id || !store || !row.value?.care_timeline.some(c=>c.boarding_event_media_refs.includes(mediaId)))return
    try{
      const media=await api.call<S['MediaDownload']>('/media/'+encodeURIComponent(mediaId)+'/download')
      if(seq!==selection || id!==owner() || store!==currentStore())return
      if(!/^https:\/\//i.test(media.download_url))throw new Error('暂时无法查看图片。')
      await uni.previewImage({urls:[media.download_url]})
    }catch(e){if(seq===selection && id===owner() && store===currentStore())error.value=(e as Error).message}
  }
  return {...page,row,reset,open,preview}
}
