/** Only public storefront pins come from HTTP. Device coordinates stay ephemeral on device. */
export const nearbyMetres = 5000
export type Point = {latitude:number; longitude:number}
export type ShopPin = {store_id:string; store_gcj02_latitude?:number|null; store_gcj02_longitude?:number|null}
export const validPoint=(lat:unknown,lon:unknown):boolean=>
  typeof lat==='number' && Number.isFinite(lat) && Math.abs(lat)<=90 &&
  typeof lon==='number' && Number.isFinite(lon) && Math.abs(lon)<=180 && (lat!==0 || lon!==0)
export function metres(a:Point,b:Point):number {
  const r=Math.PI/180, q=Math.sin((a.latitude-b.latitude)*r/2)**2+
    Math.cos(a.latitude*r)*Math.cos(b.latitude*r)*Math.sin((a.longitude-b.longitude)*r/2)**2
  return 6371008.8 * 2 * Math.asin(Math.sqrt(Math.max(0,Math.min(1,q))))
}
export type NearbyResult={kind:'found';id:string}|{kind:'outside'|'ambiguous'|'invalid'}
export function nearestShop(point:Point,shops:readonly ShopPin[]):NearbyResult{
  if(!validPoint(point.latitude,point.longitude))return {kind:'invalid'}
  let closest=Infinity,id='',tied=false
  for(const shop of shops){
    const lat=shop.store_gcj02_latitude,lon=shop.store_gcj02_longitude
    if(typeof lat!=='number'||typeof lon!=='number'||!validPoint(lat,lon))continue
    const d=metres(point,{latitude:lat,longitude:lon})
    if(d>nearbyMetres+1e-8)continue // compare unrounded distance; tolerance only for floating-point roundoff
    if(Math.abs(d-closest)<=1e-8){tied=true;continue}
    if(d<closest){closest=d;id=shop.store_id;tied=false}
  }
  return !id?{kind:'outside'}:tied?{kind:'ambiguous'}:{kind:'found',id}
}

type Call<T>=(opts:{success:(result:T)=>void; fail:(error?:unknown)=>void;[key:string]:unknown})=>void
type GeoRuntime={
  getSetting?:Call<{authSetting?:Record<string,boolean>}>; getPrivacySetting?:Call<{needAuthorization?:boolean}>
  requirePrivacyAuthorize?:Call<unknown>; getLocation?:Call<Point&{accuracy?:number;horizontalAccuracy?:number}>
}
declare const wx:GeoRuntime|undefined
const native=():GeoRuntime|undefined=>typeof wx!=='undefined'?wx:undefined
// Existing grants may be inspected at ordinary launch; these two calls MUST NOT show an authorization prompt.
export async function hasLocationConsent(host=native()):Promise<boolean>{
  if(!host?.getSetting||!host.getPrivacySetting)return false
  try{
    const [s,p]=await Promise.all([call(host,'getSetting'),call(host,'getPrivacySetting')]) as [{authSetting?:Record<string,boolean>},{needAuthorization?:boolean}]
    return s?.authSetting?.['scope.userLocation']===true && p?.needAuthorization===false
  }catch{return false}
}
function call(host:GeoRuntime,name:keyof GeoRuntime,extra:Record<string,unknown>={}):Promise<any>{
  return new Promise((ok,no)=>{
    const t=setTimeout(()=>no(Error('timeout')),10000)
    try{const op=host[name];if(!op)throw Error('unsupported');op.call(host,{...extra,success:r=>{clearTimeout(t);ok(r)},fail:()=>{clearTimeout(t);no(Error('unavailable'))}})}
    catch{clearTimeout(t);no(Error('unavailable'))}
  })
}
/** Never log, cache or send these values. No background subscription; a late/aborted callback cannot switch stores. */
export async function locateStore(shops:readonly ShopPin[],explicit:boolean,stillCurrent:()=>boolean,host=native()):Promise<NearbyResult|{kind:'unavailable'|'cancelled'}>{
  if(!host?.getLocation||!host.getSetting||!host.getPrivacySetting)return {kind:'unavailable'}
  try{
    if(!stillCurrent())return {kind:'cancelled'}
    if(explicit){
      const p=await call(host,'getPrivacySetting')
      if(!stillCurrent())return {kind:'cancelled'}
      if(p?.needAuthorization!==false){await call(host,'requirePrivacyAuthorize');if(!stillCurrent())return {kind:'cancelled'}}
    }else if(!await hasLocationConsent(host))return {kind:'cancelled'}
    if(!stillCurrent())return {kind:'cancelled'}
    const loc=await call(host,'getLocation',{type:'gcj02',altitude:false})
    if(!stillCurrent())return {kind:'cancelled'}
    if(!validPoint(loc?.latitude,loc?.longitude))return {kind:'invalid'}
    const uncertainty=loc.horizontalAccuracy>0?loc.horizontalAccuracy:loc.accuracy
    if(uncertainty!==undefined && (!Number.isFinite(uncertainty)||uncertainty<0||uncertainty>nearbyMetres))return {kind:'invalid'}
    return nearestShop({latitude:loc.latitude,longitude:loc.longitude},shops)
  }catch{return {kind:'unavailable'}}
}
