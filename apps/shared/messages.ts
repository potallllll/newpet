import {nextTick,onScopeDispose,ref,watch} from 'vue'
import type {components} from '../../contracts/generated/openapi'
import {isId} from './product-sales'
import {actionKey,miniapp} from './k2'
type S=components['schemas']
type Message=S['Message']
export async function focusOpened(ok:boolean,section:string,stillCurrent:()=>boolean,reduce=false){
  if(!ok || !stillCurrent())return false
  await nextTick()
  if(!stillCurrent())return false
  // Scrolling is presentation only; a missing selector never turns a denied target into a successful read.
  let deviceReduced=false
  try{deviceReduced=typeof globalThis.matchMedia==='function'&&globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches}catch{/* unavailable hosts keep the local setting */}
  if(typeof uni.pageScrollTo==='function')uni.pageScrollTo({selector:'#'+section,duration:reduce||deviceReduced?0:220,fail:()=>{}})
  return true
}
export function messageInbox(api:ReturnType<typeof miniapp>,currentStore:()=>string,openTarget:(t:S['MessageTarget'],stillCurrent:()=>boolean)=>Promise<boolean>){
  const rows=ref<Message[]>([]),opened=ref<Message|null>(null),next=ref<string|null>(null),loaded=ref(false)
  const unread=ref(false),priority=ref<''|'important'|'normal'>(''),busy=ref(false),error=ref('')
  const visible=ref(false)
  const unreadCount=ref<number|null>(null)
  let listing=0,action=0,counting=0
  const key=actionKey(),keys=new Map<string,string>()
  // Keep the IDs behind the displayed badge. A page can have been read on
  // the server before its acknowledgement reaches this particular device.
  let badge:{owner:string,ids:Set<string>,acknowledged:Set<string>}|null=null
  let pageReads:Set<string>|null=null
  const cursors=new Set<string>()
  function scope(){const c=api.context.value;return c?[api.audience,c.entry_mode,c.platform_user_id,currentStore()].join(':'):''}
  function allowed(m:Message,store:string){return m.jump_target?m.jump_target.store_id===store:true}
  // Current-shop context is explicit on every mailbox read/write; an absent shop means platform-only.
  const shopQuery=(id:string)=>id?'&store_id='+encodeURIComponent(id):''
  function reset(){action++;listing++;counting++;unreadCount.value=null;rows.value=[];next.value=null;opened.value=null;loaded.value=false;busy.value=false
    visible.value=false;error.value='';unread.value=false;priority.value='';keys.clear()
    badge=null;pageReads=null;cursors.clear()}
  async function count(){
    const seq=++counting,owner=scope(),store=currentStore()
    badge=null;unreadCount.value=null;if(!owner)return
    const snapshot={owner,ids:new Set<string>(),acknowledged:new Set<string>()}
    badge=snapshot
    let cursor:string|null=null
    const seen=new Set<string>()
    try{
      do{
        if(seq!==counting || owner!==scope())return
        const p:S['MessageList']=await api.call('/messages?unread_only=true&limit=50'+shopQuery(store)+(cursor?'&cursor='+encodeURIComponent(cursor):''))
        if(seq!==counting || owner!==scope())return
        for(const m of p.items)
          if(!m.read_status && allowed(m,store) && !snapshot.acknowledged.has(m.message_id))snapshot.ids.add(m.message_id)
        cursor=p.next_cursor
        if(cursor && seen.has(cursor))return
        if(cursor)seen.add(cursor)
      }while(cursor && snapshot.ids.size<100)
      unreadCount.value=snapshot.ids.size
    }catch{/* An unavailable badge is unknown, not zero unread. The mailbox itself has an explicit error and retry. */}
    finally{
      snapshot.acknowledged.clear()
      if(badge===snapshot && unreadCount.value===null)badge=null
    }
  }
  async function list(more=false){
    const owner=scope(),store=currentStore(),cursor=more?next.value:null
    if(!owner || (more && (!cursor || busy.value)))return
    const seq=++listing;action++;visible.value=true;opened.value=null;busy.value=true;error.value=''
    const acknowledged=new Set<string>()
    pageReads=acknowledged
    if(!more){rows.value=[];next.value=null;loaded.value=false;cursors.clear()}
    try{
      let pageAt=cursor
      // Empty filtered pages must not be shown as an empty mailbox while another page is available.
      do{
        const p=await api.call<S['MessageList']>('/messages?limit=30'+shopQuery(store)+(unread.value?'&unread_only=true':'')+
          (priority.value?'&message_priority='+priority.value:'')+(pageAt?'&cursor='+encodeURIComponent(pageAt):''))
        if(seq!==listing || owner!==scope())return
        if(p.next_cursor && cursors.has(p.next_cursor)){
          next.value=null;loaded.value=rows.value.length>0
          throw Error('消息列表已变化，请刷新后重试。')
        }
        if(p.next_cursor)cursors.add(p.next_cursor)
        // A read can finish while this older refresh is still in flight.
        const accepted=p.items.filter(m=>allowed(m,store))
          .map(m=>acknowledged.has(m.message_id)?{...m,read_status:true}:m)
          .filter(m=>!unread.value || !m.read_status)
        rows.value=[...rows.value,...accepted]
        next.value=p.next_cursor;loaded.value=true
        if(accepted.length || !p.next_cursor)break
        pageAt=p.next_cursor
      }while(pageAt)
    }catch(e){if(seq===listing && owner===scope())error.value=(e as Error).message}
    finally{
      if(pageReads===acknowledged)pageReads=null
      if(seq===listing && owner===scope())busy.value=false
    }
  }
  async function mark(m:Message,owner:string,store:string){
    const id=owner+':'+m.message_id
    const k=keys.get(id) || key(id,true);keys.set(id,k)
    const ack=await api.call<S['Ack']>('/messages/'+m.message_id+'/read'+(store?'?store_id='+encodeURIComponent(store):''),'POST',undefined,k)
    if(ack?.acknowledged!==true)throw new Error('已读状态尚未确认，请重试。')
    if(owner!==scope() || keys.get(id)!==k)return
    keys.delete(id)
    pageReads?.add(m.message_id)
    if(!m.read_status && badge?.owner===owner){
      const counted=badge.ids.delete(m.message_id)
      if(unreadCount.value===null)badge.acknowledged.add(m.message_id)
      else if(counted && unreadCount.value>=100)void count()
      else unreadCount.value=badge.ids.size
    }
    if(unread.value)rows.value=rows.value.filter(r=>r.message_id!==m.message_id)
    else rows.value=rows.value.map(r=>r.message_id===m.message_id?{...r,read_status:true}:r)
    if(opened.value?.message_id===m.message_id)opened.value={...m,read_status:true}
  }
  async function open(message:Message){
    const owner=scope(),store=currentStore()
    const m=rows.value.find(r=>r.message_id===message.message_id)
    if(!owner || busy.value || !m || !allowed(m,store))return false
    const seq=++action;listing++;busy.value=true;opened.value=null;error.value=''
    const valid=()=>seq===action && owner===scope()
    try{
      if(m.jump_target && !(await openTarget(m.jump_target,valid))){if(valid())error.value='原记录未能打开，消息没有标为已读。';return false}
      if(!valid())return false
      opened.value=m
      if(!m.read_status)await mark(m,owner,store)
      return valid()
    }catch(e){if(valid())error.value=(e as Error).message;return false}
    finally{if(valid())busy.value=false}
  }
  // Reopen only the just-read, still scoped original. This is navigation,
  // never a second read receipt, arrival, handling action, or staff privilege.
  async function reopenOriginal(){
    const m=opened.value,owner=scope(),store=currentStore()
    if(!owner||busy.value||!m?.jump_target||!m.read_status||!allowed(m,store))return false
    const seq=++action,valid=()=>seq===action&&owner===scope()&&opened.value?.message_id===m.message_id
    busy.value=true;error.value=''
    try{const ok=await openTarget(m.jump_target,valid);if(valid()&&!ok)error.value='原记录暂时不可访问。';return valid()&&ok}
    catch{if(valid())error.value='原记录暂时不可访问。';return false}
    finally{if(valid())busy.value=false}
  }
  async function markAll(){
    const owner=scope(),store=currentStore();if(!owner || busy.value)return
    // Snapshot before writing. New notices or a store/account change cannot extend this explicit action.
    const seq=++action;++listing;const cutoff=Date.now(),valid=()=>seq===action && owner===scope()
    busy.value=true;error.value=''
    try{
      const all:Message[]=[],seen=new Set<string>()
      let cursor:string|null=null
      do{
        if(!valid())return
        const page:S['MessageList']=await api.call('/messages?unread_only=true&limit=50'+shopQuery(store)+(cursor?'&cursor='+encodeURIComponent(cursor):''))
        if(!valid())return
        all.push(...page.items);cursor=page.next_cursor
        if(cursor && seen.has(cursor))throw new Error('消息列表已变化，请刷新后重试。')
        if(cursor)seen.add(cursor)
      }while(cursor)
      for(const m of all.filter(m=>!m.read_status && Date.parse(m.created_at)<=cutoff && allowed(m,store))){
        if(!valid())return
        await mark(m,owner,store)
      }
      if(valid())await list()
    }catch(e){if(valid())error.value=(e as Error).message}
    finally{if(valid())busy.value=false}
  }
  async function openReference(id:string){
    const owner=scope()
    if(!isId(id)||!owner||busy.value)return false
    visible.value=true;unread.value=false;priority.value=''
    await list()
    const seen=new Set<string>()
    while(owner===scope() && !error.value){
      const m=rows.value.find(r=>r.message_id===id)
      if(m)return open(m)
      if(!next.value || seen.has(next.value))break
      seen.add(next.value);await list(true)
    }
    return false
  }
  return {reopenOriginal,visible,rows,opened,next,loaded,unread,priority,busy,error,unreadCount,scope,count,reset,list,open,openReference,markAll}
}
export type Inbox=ReturnType<typeof messageInbox>

// Confirming a native dialog grants no action on the next shop or a remounted inbox.
export function useInboxConfirmation(inbox:Inbox){
  let version=0
  watch([inbox.scope,inbox.visible],()=>{version++},{flush:'sync'})
  onScopeDispose(()=>{version++})
  return async function confirmAll(){
    const owner=inbox.scope(),seq=++version
    if(!owner || !inbox.visible.value || inbox.busy.value)return
    const answer=await uni.showModal({title:'将当前可见范围内的未读消息标为已读？'})
    if(answer.confirm && seq===version && owner===inbox.scope() && inbox.visible.value)await inbox.markAll()
  }
}
