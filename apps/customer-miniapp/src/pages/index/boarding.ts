import {ref} from 'vue'
import type {components} from '../../api-types'
import {miniapp} from '../../../../shared/k2'
type S=components['schemas']
type Row=S['CustomerBoarding']
export function ownBoarding(api:ReturnType<typeof miniapp>,currentStore:()=>string){
  const rows=ref<Row[]>([]),row=ref<Row|null>(null),next=ref<string|null>(null)
  const error=ref(''),loaded=ref(false),loading=ref(false)
  let listing=0,selection=0
  const owner=()=>api.context.value?.platform_user_id || ''
  function reset(){listing++;selection++;rows.value=[];row.value=null;next.value=null;error.value='';loaded.value=false;loading.value=false}
  async function list(more=false){
    const id=owner(),store=currentStore(),seq=++listing
    const cursor=more?next.value:null
    if(!id || !store || (more && !cursor))return
    if(!more){rows.value=[];next.value=null;loaded.value=false}
    const active=()=>seq===listing && id===owner() && store===currentStore()
    loading.value=true;error.value=''
    try{
      const data=await api.call<S['CustomerBoardingList']>('/customer/stores/'+store+'/boardings?limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
      if(active()){rows.value=more?[...rows.value,...data.items]:data.items;next.value=data.next_cursor;loaded.value=true}
    }catch(e){if(active())error.value=(e as Error).message}
    finally{if(active())loading.value=false}
  }
  async function open(boardingId:string){
    const seq=++selection,id=owner(),store=currentStore()
    row.value=null;error.value=''
    if(!id || !store)return false
    const active=()=>seq===selection && id===owner() && store===currentStore()
    try{
      const r=await api.call<Row>('/customer/stores/'+store+'/boardings/'+boardingId)
      if(!active())return false
      row.value=r;return true
    }catch(e){if(active())error.value=(e as Error).message;return false}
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
  return {rows,row,next,error,loaded,loading,reset,list,open,preview}
}
