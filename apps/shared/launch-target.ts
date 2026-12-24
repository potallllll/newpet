import {isId} from './product-sales'
export type LaunchTarget =
 | {kind:'invite',token:string} | {kind:'workbench'}
 | {kind:'message',id:string,store:string,workbench:boolean}
 | {kind:'service',id:string,store:string}
const TOKEN=/^[A-Za-z0-9_-]{43}$/
const base=import.meta.env.VITE_NEWPET_API_BASE || ''
function flat(value:string){
  const out:Record<string,string>={}
  for(const item of value.split('&')){
    const i=item.indexOf('=')
    if(i<1) return {}
    const k=decodeURIComponent(item.slice(0,i)),v=decodeURIComponent(item.slice(i+1))
    if(!['invite_token','message_id','store_id','service_record_id','to'].includes(k)||Object.hasOwn(out,k))return {}
    out[k]=v
  }
  return out
}
// Only data keys are recognized. Never open a supplied URL, switch stores from a staff link,
// or trust roles/addresses in query strings. Unknown/ambiguous actions return to normal launch.
export function launchTarget(input:Record<string,unknown>|undefined,apiBase=base):LaunchTarget|null {
  if(!input)return null
  let o=input
  try{
    if(input.q!==undefined || input.scene!==undefined){
      if(['invite_token','message_id','store_id','service_record_id','to'].some(k=>Object.hasOwn(input,k)) ||
         input.q!==undefined&&input.scene!==undefined)return null
      const raw=input.q??input.scene
      if(typeof raw!=='string'||!raw||raw.length>2048)return null
      const value=decodeURIComponent(raw)
      if(input.q!==undefined){
        const origin=/^(https:\/\/[a-z0-9.-]+)\/api\/v1$/.exec(apiBase)?.[1]
        if(!origin||!value.startsWith(origin+'/newpet/open?')||value.includes('#'))return null
        o=flat(value.slice((origin+'/newpet/open?').length))
      }else{o=flat(value)}
    }
    const store=o.store_id, id=o.message_id, svc=o.service_record_id, token=o.invite_token
    if([token,id,svc].filter(x=>x!==undefined).length>1)return null
    if(o.to!==undefined&&o.to!=='workbench')return null
    if(token!==undefined)return o.to===undefined&&typeof token==='string'&&TOKEN.test(token)?{kind:'invite',token}:null
    if(store!==undefined&&!isId(store))return null
    if(id!==undefined)return isId(id)?{kind:'message',id,store:typeof store==='string'?store:'',workbench:o.to==='workbench'}:null
    if(svc!==undefined)return o.to===undefined&&isId(store)&&isId(svc)?{kind:'service',store,id:svc}:null
    return o.to==='workbench'?{kind:'workbench'}:null
  }catch{return null}
}
export function messageQuery(t:Extract<LaunchTarget,{kind:'message'}>){
  return 'message_id='+encodeURIComponent(t.id)+(t.store?'&store_id='+encodeURIComponent(t.store):'')+(t.workbench?'&to=workbench':'')
}
