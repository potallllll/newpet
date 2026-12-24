import { ref } from 'vue'
import { reserveMutation, releaseMutation } from './pending'
import { isId } from './product-sales'
import type { components } from '../../contracts/generated/openapi'
type Schema = components['schemas']
type Audience = 'customer' | 'staff'
type AuthResult = Schema['ExchangeResult'] | Schema['PhoneResult']

// entry_mode describes the user's membership, not the app used to sign in.
function usableSession(ctx:Schema['UserContext']){
  if(!isId(ctx?.platform_user_id))return false
  const staff=ctx.staff_context
  if(ctx.entry_mode==='customer')return staff===null
  return ctx.entry_mode==='staff' && isId(staff?.staff_id) && isId(staff?.store_id) &&
    (staff.role_key==='merchant_owner'||staff.role_key==='store_staff')
}

const endpoint = (import.meta.env.VITE_NEWPET_API_BASE || '').replace(/\/$/, '')
const messages: Record<string, string> = {
  SESSION_REVOKED: '登录已失效，请重新登录。', AUTH_REQUIRED: '请先登录。',
  APP_AUDIENCE_MISMATCH: '操作身份已失效，请重新登录。', ACTION_FORBIDDEN: '当前账号没有此项权限。',
  VERSION_CONFLICT: '记录已有变动，请刷新原单。', STATE_CONFLICT: '当前状态不支持此操作，请刷新原单。',
  RECEIVABLE_AMOUNT_CONFLICT: '应收已变化，请重新核对原单。', PAYMENT_TOTAL_MISMATCH: '收款合计须与当前应收一致。',
  INVITE_INELIGIBLE: '当前账号不符合本店入职条件。', ACCOUNT_BINDING_CONFLICT: '当前微信绑定无法确认，请联系客服处理。',
  STORE_NOT_OPEN: '这个时间门店休息，请另选到店时间。', TIME_WINDOW_CLOSED: '已到预约确认或改期截止，请刷新原预约。',
  CUSTOMER_LINK_REQUIRED: '这家店有待核对的顾客资料，请联系门店。',
  NOT_FOUND: '记录不存在或当前账号无法查看。', INVALID_REQUEST: '请核对填写的资料。',
  TOO_MANY_REQUESTS: '操作频繁，请稍后再试。', DEPENDENCY_UNAVAILABLE: '服务暂时不可用，请重试。',
  CHECK_REQUIRED: '请完成现场检查并核对接收决定。', COUPON_UNAVAILABLE: '此批次的优惠券状态已变，请回原单核对。',
  INVALID_AUTH_PROOF: '微信凭证已失效，请重新登录。', CHECKOUT_TIME_INVALID: '请核对实际时间：入住不能晚于离店，离店不能在未来。'
}
export class ApiError extends Error {
  constructor(public status: number, public code: string, detail?: string, public retryAfter?: number,
              public readonly trustedProblem=false) {
    super(detail || messages[code] || '请求未完成，请重试。')
  }
}
// An error code alone cannot prove a financial write was rejected. This marker
// requires the actual application Problem envelope and its server-generated request ID.
function provesProblem(raw:unknown,status:number,headers:Record<string,unknown>){
  if(status<400||status>599||!Number.isInteger(status)||!raw||typeof raw!=='object'||Array.isArray(raw))return false
  const field=(name:string)=>{
    const match=Object.entries(headers).filter(([key])=>key.toLowerCase()===name)
    return match.length===1&&typeof match[0][1]==='string'?match[0][1]:''
  }
  const p=raw as Record<string,unknown>
  const type=field('content-type').split(';',1)[0].trim().toLowerCase()
  const request=field('x-request-id')
  return type==='application/problem+json'&&p.type==='about:blank'&&p.status===status&&
    typeof p.title==='string'&&!!p.title.trim()&&p.title.length<=160&&
    typeof p.code==='string'&&/^[A-Z_]{1,96}$/.test(p.code)&&
    /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i.test(request)&&p.request_id===request
}
// Only a fresh write can be released on an explicit application rejection.
// A later refusal says nothing about an earlier attempt whose response was lost.
export function rejectedWrite(error:unknown, fresh:boolean):error is ApiError {
  const e=error as ApiError
  if(!fresh || e?.trustedProblem!==true)return false
  switch(e.status){
    case 400:return e.code==='INVALID_REQUEST'
    case 403:return ['ACTION_FORBIDDEN','OWNER_REQUIRED_FOR_RECHARGE_REFUND'].includes(e.code)
    case 404:return e.code==='NOT_FOUND'
    case 409:return ['VERSION_CONFLICT','STATE_CONFLICT','RECEIVABLE_AMOUNT_CONFLICT',
      'CUSTOMER_LINK_REQUIRED','RECHARGE_REFUND_OWNER_MANUAL_REQUIRED'].includes(e.code)
    case 422:return ['BUSINESS_RULE_VIOLATION','COUPON_UNAVAILABLE','INSUFFICIENT_BALANCE','INVENTORY_UNAVAILABLE',
      'PAYMENT_TOTAL_MISMATCH','RECHARGE_REFUND_MODE_INELIGIBLE','REFUND_LIMIT_EXCEEDED','REQUIRED_GIFT_NOTE'].includes(e.code)
    default:return false
  }
}
export function displayTime(value: string) {
  const china = new Date(Date.parse(value) + 8 * 3600000)
  return china.toISOString().slice(0,16).replace('T',' ')
}
export function statusLabel(status: string) {
  const labels: Record<string,string> = { pending:'待门店确认', confirmed:'已确认', expired:'已过期',
    cancelled:'已取消', completed:'已完成', rejected:'门店已拒绝', awaiting_customer:'待顾客确认', awaiting_store:'待门店确认新时间' }
  return labels[status] || status
}
let contextEpoch=0
let switching=false
let activeWrites=0
export function miniapp(audience: Audience) {
  const storage = 'newpet:' + audience + ':token'
  const context = ref<Schema['UserContext'] | null>(null)
  const phase = ref<'checking'|'login'|'phone'|'rebind'|'ready'|'retry'>('checking')
  const message = ref('')
  // Keep proof and its prompt together: boot may temporarily show 'retry' while
  // a native authorization or an explicit rebind confirmation is still pending.
  let challenge:{token:string,phase:'phone'|'rebind'}|null = null
  let generation = 0, sessionRevision = 0
  let authBusy = false
  const rebindKey = actionKey()

  function forgetSession(){
    // The server has already rejected or revoked this credential. Device storage failure
    // must not leave the user looking at an authenticated page.
    contextEpoch++;generation++;sessionRevision++;challenge=null;context.value=null;phase.value='login'
    try{uni.removeStorageSync(storage)}catch{message.value='请重新登录。'}
  }

  async function call<T>(path: string, method: 'GET'|'POST'|'PUT'|'PATCH'|'DELETE' = 'GET', body?: unknown, key?: string,
                         credential: string = uni.getStorageSync(storage) || '', onHeaders?: (headers:Record<string,unknown>)=>void,
                         ifMatchVersion?: string): Promise<T> {
    const started=generation, rev=sessionRevision, epoch=contextEpoch
    if(switching && path!=='/auth/session/switch')throw new Error('正在切换身份，请稍候。')
    const dev = uni.getAccountInfoSync().miniProgram.envVersion === 'develop'
    // A configured test/production build folds the local fallback out of emitted JS entirely.
    const base = endpoint || (dev && !import.meta.env.VITE_NEWPET_API_BASE ? 'http://127.0.0.1:8080/api/v1' : '')
    if (!/^https:\/\//.test(base) && !(dev && /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/.test(base)))
      throw new Error('请配置本环境的 API 地址。')
    const header: Record<string,string> = { 'X-Miniapp-Client': audience }
    if (credential) header.Authorization = 'Bearer ' + credential
    const user=context.value
    const moneyOrStock=/\/(?:wallet|recharges?|settlements?|refund[^/]*|inventory[^/]*|stock[^/]*|product-orders|supplemental-payments)(?:\/|$)/.test(path)
    const ticket=key && method!=='GET' && user && moneyOrStock ? reserveMutation(
      [base,audience,user.platform_user_id,audience==='staff'?(user.staff_context?.store_id||''):''],
      path,method,body,key) : null
    if (key) header['Idempotency-Key'] = ticket?.key || key
    if (ifMatchVersion!==undefined) {
      if(method!=='DELETE' || !/^[1-9]\d{0,19}$/.test(ifMatchVersion)) throw new Error('商品版本无效，请刷新后重试。')
      header['If-Match']='"'+ifMatchVersion+'"'
    }
    // WeChat's request API supports POST but does not expose PATCH.
    if (method === 'PATCH') header['X-HTTP-Method-Override'] = 'PATCH'
    let res
    const write=method!=='GET'
    if(write)activeWrites++
    try { res = await uni.request({ url: base + path, method: method === 'PATCH' ? 'POST' : method, data: body as object, header, timeout: 10000 }) }
    catch { throw new Error('网络连接失败，请重试。') }
    finally {if(write)activeWrites--}
    if(epoch!==contextEpoch || rev!==sessionRevision)throw new Error('身份已更新，请回原单核对。')
    const packet = res.data as {data:T, code?:string, detail?:string}
    if (res.statusCode < 200 || res.statusCode >= 300) {
      const header = res.statusCode===429
        ? Object.entries(res.header||{}).find(([name])=>name.toLowerCase()==='retry-after')?.[1] : undefined
      const after = typeof header==='string' || typeof header==='number' ? String(header).trim() : ''
      const until = !after ? NaN : /^\d+$/.test(after) ? Date.now()+Number(after)*1000 : Date.parse(after)
      const error = new ApiError(res.statusCode, packet?.code || 'REQUEST_FAILED', packet?.detail,
        Number.isFinite(until) ? until : undefined,provesProblem(res.data,res.statusCode,res.header||{}))
      if (['SESSION_REVOKED','AUTH_REQUIRED','APP_AUDIENCE_MISMATCH'].includes(error.code) && credential) {
        let current:boolean
        try{current=credential===uni.getStorageSync(storage)}
        catch{current=started===generation && credential!==challenge?.token}
        if(current){forgetSession();message.value=error.message}
      }
      if(ticket && rejectedWrite(error,ticket.fresh))releaseMutation(ticket)
      throw error
    }
    if(ticket){
      const rid=Object.entries(res.header||{}).find(([k])=>k.toLowerCase()==='x-request-id')?.[1]
      const envelope=res.data as {request_id?:unknown,data?:unknown}|undefined
      if(typeof rid==='string' && /^[a-fA-F0-9-]{36}$/.test(rid) &&
         ((res.statusCode===204&&!res.data)||(envelope?.request_id===rid && envelope.data!=null)))releaseMutation(ticket)
    }
    onHeaders?.(res.header || {})
    return packet?.data
  }
  async function detailWithServices<T>(path:string, serviceBase:string){
    const ids:string[]=[]
    const data=await call<T>(path,'GET',undefined,undefined,undefined,headers=>{
      const raw=Object.entries(headers).find(([name])=>name.toLowerCase()==='link')?.[1]
      const prefix='/api/v1'+serviceBase+'/service-records/'
      for(const entry of (Array.isArray(raw)?raw.join(','):String(raw || '')).split(',')){
        const link=entry.trim().match(/^<([^>]+)>\s*;\s*rel="related"$/)
        if(!link || !link[1].startsWith(prefix))continue
        const id=link[1].slice(prefix.length)
        if(/^[1-9][0-9]{0,19}$/.test(id) && !ids.includes(id))ids.push(id)
      }
    })
    return {data,ids}
  }
  async function boot() {
    const current=++generation
    context.value=null; message.value=''
    let credential:string
    try{credential=uni.getStorageSync(storage)}
    catch{phase.value='retry';message.value='暂时无法读取登录信息，请重试。';return}
    let staffCredential=''
    try { if(!credential && audience==='customer')staffCredential=uni.getStorageSync('newpet:staff:token') || '' }
    catch {phase.value='retry';message.value='暂时无法读取登录信息，请重试。';return}
    if (staffCredential) {
      // Cold launch defaults to customer. Exchange the surviving workbench credential on the server.
      try{await miniapp('staff').rotate('customer');if(current===generation) return boot()}
      catch(e){if(current===generation){phase.value=uni.getStorageSync('newpet:staff:token')?'retry':'login';message.value=(e as Error).message}}
      return
    }
    if (!credential) {
      phase.value=challenge?.phase ?? 'login'
      return
    }
    phase.value='checking'
    try {
      const result = await call<Schema['UserContext']>('/auth/session','GET',undefined,undefined,credential)
      if(current!==generation)return
      if(!usableSession(result))throw Error('未能确认账号或门店信息，请重试。')
      challenge=null; context.value=result; phase.value='ready'
    } catch(e) {
      if(current!==generation)return
      phase.value='retry'
      message.value=(e as Error).message
    }
  }
  async function accept(result:AuthResult,expected?:'mobile_required'|'rebind_required') {
    if(result?.state==='authenticated'){
      if(result.token_type!=='Bearer' || !/^[A-Za-z0-9_-]{43}$/.test(result.access_token) ||
          !usableSession(result.context))throw Error('未能确认登录信息，请重新登录。')
      // The server has accepted this proof. Do not present the consumed rebind
      // button if device storage is full; a fresh login can recover the session.
      challenge=null;contextEpoch++
      try{
        uni.removeStorageSync(storage)
        uni.removeStorageSync('newpet:'+(audience==='customer'?'staff':'customer')+':token')
        uni.setStorageSync(storage,result.access_token)
      }
      catch{
        generation++;context.value=null;phase.value='login'
        throw Error('无法保存登录状态，请检查设备存储空间后重新登录。')
      }
      await boot()
    }else{
      if(!expected || result?.state!==expected || typeof result.challenge_token!=='string' ||
          !/^[A-Za-z0-9_-]{43}$/.test(result.challenge_token))throw Error('微信授权信息不完整，请重新登录。')
      challenge={token:result.challenge_token,phase:expected==='mobile_required'?'phone':'rebind'}
      phase.value=challenge.phase
    }
  }
  async function login() {
    if(authBusy) return
    authBusy=true; message.value=''; challenge=null
    try {
      const {code} = await uni.login({provider:'weixin'})
      await accept(await call<AuthResult>('/auth/wechat/exchange','POST',{wx_login_code:code},undefined,''),'mobile_required')
    } catch(e){phase.value='login';message.value=(e as Error).message || '微信登录未完成。'}
    finally {authBusy=false}
  }
  async function phone(code?:string) {
    if(authBusy || phase.value!=='phone' || challenge?.phase!=='phone')return
    if(!code){message.value='需要授权微信验证手机号后才能继续。';return}
    authBusy=true;message.value=''
    try {await accept(await call<AuthResult>('/auth/wechat/phone','POST',{wx_phone_code:code},undefined,challenge.token),'rebind_required')}
    catch(e){challenge=null;phase.value='login';message.value=(e as Error).message}
    finally {authBusy=false}
  }
  async function rebind(){
    if(authBusy || phase.value!=='rebind' || challenge?.phase!=='rebind')return
    authBusy=true;message.value=''
    const body={confirmed:true}
    try {await accept(await call<Schema['Session']>('/auth/wechat/rebind','POST',body,rebindKey(challenge.token),challenge.token))}
    catch(e){
      if(e instanceof ApiError && e.code==='INVALID_AUTH_PROOF'){challenge=null;phase.value='login'}
      message.value=(e as Error).message
    }
    finally{authBusy=false}
  }
  async function logout(){
    await call('/auth/session','DELETE')
    forgetSession()
  }
  async function all<T>(path:string):Promise<T[]> {
    const result:T[]=[],seen=new Set<string>()
    let cursor:string|null=null
    do {
      const separator=path.includes('?')?'&':'?'
      const page:{items:T[],next_cursor:string|null}=await call(path+separator+'limit=50'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
      if(!Array.isArray(page?.items) || page.next_cursor!==null &&
          (typeof page.next_cursor!=='string' || !page.next_cursor || seen.has(page.next_cursor)))
        throw Error('列表信息异常，请刷新后重试。')
      result.push(...page.items);cursor=page.next_cursor
      if(cursor)seen.add(cursor)
    }while(cursor)
    return result
  }
  async function rotate(target:Audience) {
    if(target===audience || switching || activeWrites)throw new Error('请等当前操作完成后再切换。')
    const token=uni.getStorageSync(storage)
    if(!token)throw new Error('请先登录。')
    switching=true;contextEpoch++
    try{
      const r=await call<Schema['Session']>('/auth/session/switch','POST',{target_context:target},undefined,token)
      if(r?.state!=='authenticated'||!usableSession(r.context)||!r.access_token?.match(/^[A-Za-z0-9_-]{43}$/)
          ||target==='staff'&&!r.context.staff_context)throw new Error('切换结果未核实，请重新登录。')
      forgetSession()
      uni.setStorageSync('newpet:'+target+':token',r.access_token)
    }finally{switching=false}
  }
  function detach(){generation++;sessionRevision++;challenge=null;context.value=null;phase.value='login'}
  return {audience,phase,context,message,call,detailWithServices,all,boot,login,phone,rebind,logout,rotate,detach}
}

export function actionKey() {
  let previous='', key=''
  return (body: unknown, reset=false) => {
    const signature=JSON.stringify(body)
    if(reset || !key || previous!==signature) {
      previous=signature
      key='k2-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+'-'+Math.random().toString(36).slice(2)
    }
    return key
  }
}
