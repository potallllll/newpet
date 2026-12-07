import {ref} from 'vue'
import type {components} from '../../contracts/generated/openapi'
import {actionKey,miniapp} from './k2'

type S=components['schemas']
export function messageInbox(api:ReturnType<typeof miniapp>, selectedStore:()=>string|undefined) {
  const messages=ref<S['Message'][] >([]), selected=ref<S['Message']|null>(null)
  const visible=ref(false), busy=ref(false), problem=ref(''), cursor=ref<string|null>(null), important=ref(false)
  const key=actionKey()
  let generation=0
  const params=()=>selectedStore()?['store_id='+encodeURIComponent(selectedStore()!)]:[]
  function reset(){
    generation++;messages.value=[];selected.value=null;visible.value=false;problem.value='';cursor.value=null;busy.value=false
  }
  async function load(more=false){
    if(more && !cursor.value)return
    const seq=++generation, store=selectedStore(), user=api.context.value?.platform_user_id
    const query=params()
    if(important.value)query.push('message_priority=important')
    if(more)query.push('cursor='+encodeURIComponent(cursor.value!))
    visible.value=true;busy.value=true;problem.value=''
    if(!more){selected.value=null;messages.value=[]}
    try{
      const result=await api.call<S['MessageList']>('/messages'+(query.length?'?'+query.join('&'):''))
      if(seq!==generation || store!==selectedStore() || api.context.value?.platform_user_id!==user)return
      messages.value=more?[...messages.value,...result.items]:result.items;cursor.value=result.next_cursor
    }catch(e){if(seq===generation)problem.value=(e as Error).message}
    finally{if(seq===generation)busy.value=false}
  }
  async function open(row:S['Message']){
    const seq=++generation, query=params()
    const path='/messages/'+row.message_id+'/read'+(query.length?'?'+query.join('&'):'')
    busy.value=true;problem.value=''
    try{
      if(!row.read_status)await api.call<S['Ack']>(path,'POST',undefined,key(path))
      if(seq!==generation)return
      selected.value={...row,read_status:true}
      messages.value=messages.value.map(item=>item.message_id===row.message_id?selected.value!:item)
    }catch(e){if(seq===generation)problem.value=(e as Error).message}
    finally{if(seq===generation)busy.value=false}
  }
  return {messages,selected,visible,busy,problem,cursor,important,reset,load,open}
}
