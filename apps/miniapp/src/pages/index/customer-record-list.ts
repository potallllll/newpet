import {recordWindow} from '../../../../shared/record-window'
import {ref,shallowRef} from 'vue'
import type {miniapp} from '../../../../shared/k2'
import {isId} from '../../../../shared/wire-values'

// Commit a page only after checking every item, ID and cursor. A failed "more"
// keeps the valid prefix; an invalid cursor chain must restart from page one.
export function customerRecordList<T>(api:ReturnType<typeof miniapp>,currentStore:()=>string,
  path:(store:string)=>string,valid:(row:T,store:string)=>boolean,id:(row:T)=>string,label:string){
  const rows=shallowRef<T[]>([]),next=ref<string|null>(null),loaded=ref(false),loading=ref(false),error=ref('')
  const seen=recordWindow()
  let version=0
  function reset(){
    version++;rows.value=[];next.value=null;loaded.value=false;loading.value=false;error.value=''
    seen.reset()
  }
  async function list(more=false){
    const context=api.context.value,store=currentStore(),cursor=more?next.value:null
    if(!isId(context?.platform_user_id)||!isId(store)||(more&&(!cursor||loading.value)))return
    if(!more)reset()
    const request=++version,active=()=>request===version&&context===api.context.value&&store===currentStore()
    loading.value=true;error.value=''
    try{
      const route=path(store)
      const page=await api.call<{items:T[],next_cursor:string|null}>(route+(cursor?(route.includes('?')?'&':'?')+'cursor='+encodeURIComponent(cursor):''))
      if(!active())return
      if(!seen.accept(page,r=>valid(r,store),id)){
        next.value=null;error.value=label+'列表未能核对，请重新读取。';return
      }
      rows.value=rows.value.concat(page.items);next.value=page.next_cursor;loaded.value=true
    }catch{if(active())error.value=label+'暂时无法读取，请重试。'}
    finally{if(request===version)loading.value=false}
  }
  return {rows,next,loaded,loading,error,reset,list}
}
