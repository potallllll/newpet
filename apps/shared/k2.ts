import { ref } from 'vue'
import { reserveMutation, releaseMutation } from './pending'
import { isId } from './product-sales'
import type { components } from '../../contracts/generated/openapi'
type Schema = components['schemas']
type Audience = 'customer' | 'staff'
type AuthResult = Schema['ExchangeResult'] | Schema['PhoneResult']
type SessionContext = Schema['SessionContext']

// entry_mode describes the user's membership, not the app used to sign in.
function usableSession(ctx:SessionContext):ctx is Schema['UserContext']{
  if(!ctx || !('platform_user_id' in ctx) || !isId(ctx.platform_user_id) || 'state' in ctx)return false
  if(ctx.phone_status!==undefined && ctx.phone_status!=='self_reported')return false
  const staff=ctx.staff_context
  if(ctx.entry_mode==='customer')return staff===null
  return ctx.entry_mode==='staff' && isId(staff?.staff_id) && isId(staff?.store_id) &&
    (staff.role_key==='merchant_owner'||staff.role_key==='store_staff')
}

// This projection has no platform_user_id, membership or customer identity.
function restrictedSession(ctx:SessionContext):ctx is Schema['WechatSessionContext']{
  return !!ctx && 'state' in ctx && ctx.state==='wechat_authenticated' &&
    ctx.phone_bound===false && Object.keys(ctx).every(k=>k==='state'||k==='phone_bound')
}
const endpoint = (import.meta.env.VITE_NEWPET_API_BASE || '').replace(/\/$/, '')
const messages: Record<string, string> = {
  MOBILE_UNAVAILABLE:'此号码不可用于新账号，请核对号码或使用其他号码。',
  VERIFIED_PHONE_REQUIRED:'经营身份需要微信核验手机号。',
  PHONE_BINDING_REQUIRED: '微信已登录，请先绑定手机号后使用此功能。',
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
  // 'phone' and 'rebind' are verified, restricted WeChat sessions, never
  // authenticated Platform User contexts. A rebind challenge is memory-only
  // and is tied to the confirmed session token, not a second sign-in account.
  let challenge:{token:string,parent:string}|null = null
  let verifiedCredential=''
  let generation = 0, sessionRevision = 0
  const authBusy = ref(false), authPrompt=ref(0), cancelPending=ref(false)
  let booting:{done:Promise<void>,superseded:Promise<void>,supersede:()=>void}|null=null
  let restoringCustomer:Promise<unknown>|null=null
  function supersedeBoot(){const old=booting;booting=null;old?.supersede()}
  function clearChallenge(){challenge=null;cancelPending.value=false}
  const rebindKey = actionKey()

  function forgetSession(){
    // The server has already rejected or revoked this credential. Device storage failure
    // must not leave the user looking at an authenticated page.
    contextEpoch++;generation++;sessionRevision++;authPrompt.value++;verifiedCredential='';supersedeBoot();clearChallenge();context.value=null;phase.value='login'
    try{uni.removeStorageSync(storage)}catch{message.value='请重新登录。'}
  }

  async function call<T>(path: string, method: 'GET'|'POST'|'PUT'|'PATCH'|'DELETE' = 'GET', body?: unknown, key?: string,
                         credential: string = uni.getStorageSync(storage) || '', onHeaders?: (headers:Record<string,unknown>)=>void,
                         ifMatchVersion?: string,expectedStatus?:number): Promise<T> {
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
    if(epoch!==contextEpoch || rev!==sessionRevision ||
      (path==='/auth/session' && method==='GET' && started!==generation))
      throw new Error('身份已更新，请回原单核对。')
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
    if(expectedStatus!==undefined && res.statusCode!==expectedStatus)throw Error('服务端结果尚未核实，请重试。')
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
  function boot(force=false):Promise<void>{
    if(authBusy.value && !force)return Promise.resolve()
    // A new foreground/retry read supersedes the previous one, even when
    // its transport is still waiting. Never let an old response (including
    // an old 401) overwrite a newly verified session.
    supersedeBoot()
    let supersede!:()=>void
    const superseded=new Promise<void>(resolve=>{supersede=resolve})
    const done=performBoot().finally(()=>{if(booting===turn)booting=null})
    const turn={done,superseded,supersede}
    booting=turn
    return done
  }
  async function performBoot() {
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
      // Rotation is a credential-consuming mutation, unlike GET revalidation.
      // Coalesce just this write so repeated foreground events cannot spend it twice.
      const rotation=restoringCustomer??miniapp('staff').rotate('customer')
      restoringCustomer=rotation
      try{await rotation;if(current===generation) return performBoot()}
      catch(e){
        if(current===generation){
          try{phase.value=uni.getStorageSync('newpet:staff:token')?'retry':'login'}
          catch{phase.value='retry'}
          message.value=(e as Error).message
        }
      }finally{if(restoringCustomer===rotation)restoringCustomer=null}
      return
    }
    if (!credential) {
      if(verifiedCredential){authPrompt.value++;verifiedCredential=''}
      clearChallenge();phase.value='login'
      return
    }
    if(verifiedCredential!==credential){authPrompt.value++;clearChallenge();verifiedCredential=''}
    phase.value='checking'
    try {
      const result = await call<SessionContext>('/auth/session','GET',undefined,undefined,credential)
      if(current!==generation)return
      if(credential!==uni.getStorageSync(storage))throw Error('登录状态已变化，请重新核验。')
      if(usableSession(result)){
        clearChallenge();verifiedCredential=credential;context.value=result;phase.value='ready'
      }else if(audience==='customer' && restrictedSession(result)){
        verifiedCredential=credential;phase.value=challenge?.parent===credential?'rebind':'phone'
      }else throw Error('未能确认账号或门店信息，请重试。')
    } catch(e) {
      if(current!==generation)return
      phase.value='retry'
      message.value=(e as Error).message
    }
  }
  async function accept(result:AuthResult,expected:'exchange'|'phone'|'rebind'|'enter'|'verify-entered',parent='') {
    if(result?.state==='authenticated' || result?.state==='wechat_authenticated'){
      const validContext = result.state==='authenticated'?usableSession(result.context):
        expected==='exchange' && audience==='customer' && restrictedSession(result.context)
      if(result.token_type!=='Bearer' || !/^[A-Za-z0-9_-]{43}$/.test(result.access_token) ||
          !validContext || expected==='enter' && (result.state!=='authenticated' || result.context.phone_status!=='self_reported' || result.context.entry_mode!=='customer' || result.context.staff_context!==null) ||
          expected==='verify-entered' && (result.state!=='authenticated' || result.context.phone_status==='self_reported'))throw Error('未能确认登录信息，请重新登录。')
      // The server has accepted this proof. Do not present the consumed rebind
      // button if device storage is full; a fresh login can recover the session.
      clearChallenge();contextEpoch++;sessionRevision++;authPrompt.value++;verifiedCredential=''
      context.value=null;phase.value='checking'
      try{
        uni.removeStorageSync(storage)
        uni.removeStorageSync('newpet:'+(audience==='customer'?'staff':'customer')+':token')
        uni.setStorageSync(storage,result.access_token)
      }
      catch{
        generation++;context.value=null;phase.value='login'
        throw Error('无法保存登录状态，请检查设备存储空间后重新登录。')
      }
      await boot(true)
    }else{
      if(expected!=='phone' || result?.state!=='rebind_required' || typeof result.challenge_token!=='string' ||
          !/^[A-Za-z0-9_-]{43}$/.test(result.challenge_token) || !parent || parent!==verifiedCredential)
        throw Error('微信授权信息不完整，请重新授权。')
      challenge={token:result.challenge_token,parent};cancelPending.value=false
      phase.value='rebind'
    }
  }
  function authStamp(){
    const g=generation,e=contextEpoch,r=sessionRevision
    return ()=>g===generation && e===contextEpoch && r===sessionRevision
  }
  async function login() {
    if(authBusy.value || phase.value!=='login') return
    authBusy.value=true; message.value=''; clearChallenge()
    const active=authStamp()
    try {
      const {code} = await uni.login({provider:'weixin'})
      if(!active())return
      const result=await call<AuthResult>('/auth/wechat/exchange','POST',{wx_login_code:code},undefined,'')
      if(active())await accept(result,'exchange')
    } catch(e){if(phase.value==='login' || active())message.value=(e as Error).message || '微信登录未完成。'}
    finally {authBusy.value=false}
  }
  async function phone(code?:string,errMsg?:string,prompt=authPrompt.value) {
    if(authBusy.value || prompt!==authPrompt.value)return
    // Returning from native authorization may start a foreground revalidation.
    // Wait for that already-running read, but never accept another session's event.
    while(!authBusy.value && prompt===authPrompt.value && phase.value==='checking' && verifiedCredential && booting){
      const checking=booting
      await Promise.race([checking.done,checking.superseded])
    }
    if(authBusy.value || phase.value!=='phone' || prompt!==authPrompt.value || !verifiedCredential)return
    if(!code){
      message.value=/no permission/i.test(errMsg||'')?'当前小程序暂无微信手机号授权权限。微信登录仍有效，可直接录入未占用号码或继续浏览公开内容。':
        '未完成手机号授权。微信登录仍有效，可继续浏览公开内容或稍后再试。'
      return
    }
    authBusy.value=true;message.value=''
    const parent=verifiedCredential,active=authStamp()
    try {
      if(parent!==uni.getStorageSync(storage))throw Error('登录状态已变化，请刷新核验。')
      const result=await call<AuthResult>('/auth/wechat/phone','POST',{wx_phone_code:code},undefined,parent)
      if(active())await accept(result,'phone',parent)
    } catch(e){
      const reason=(e as Error).message
      if(active()){
        // An upstream refusal leaves the restricted session intact, but a
        // lost successful response may have revoked it during promotion.
        await boot(true)
        const now=String(phase.value)
        if(now==='phone')message.value=reason+' 微信登录仍有效，可稍后重试。'
        else if(now==='login')message.value='授权结果尚未核实，请重新微信登录确认。'
        else if(now==='retry')message.value='暂时无法核实授权结果，请重新连接。'
      }else if(String(phase.value)==='login')message.value=reason
    }
    finally {authBusy.value=false}
  }
  async function enterPhone(mobile:string,prompt=authPrompt.value) {
    if(authBusy.value || prompt!==authPrompt.value || phase.value!=='phone' || !verifiedCredential)return
    if(!/^1[3-9][0-9]{9}$/.test(mobile)){message.value='请输入11位中国大陆手机号码。';return}
    const parent=verifiedCredential,active=authStamp()
    authBusy.value=true;message.value=''
    try{
      if(parent!==uni.getStorageSync(storage))throw Error('登录状态已变化，请刷新核验。')
      const r=await call<AuthResult>('/auth/wechat/enter-phone','POST',{mobile},undefined,parent)
      if(active())await accept(r,'enter',parent)
    }catch(e){
      const reason=(e as Error).message
      if(active())await boot(true)
      if(phase.value==='phone')message.value=reason
      else if(String(phase.value)==='login')message.value='请重新微信登录核对录入结果；已创建的账号不会重复创建。'
    }finally{authBusy.value=false}
  }
  async function verifyEntered(code?:string,errMsg?:string,prompt=authPrompt.value) {
    while(!authBusy.value && prompt===authPrompt.value && phase.value==='checking' && verifiedCredential && booting){
      const checking=booting
      await Promise.race([checking.done,checking.superseded])
    }
    if(authBusy.value || prompt!==authPrompt.value || phase.value!=='ready' || !verifiedCredential || context.value?.phone_status!=='self_reported')return
    if(!code){message.value=/no permission/i.test(errMsg||'')?'当前小程序暂无微信手机号核验权限，顾客账号不变。':'未完成手机号核验，顾客账号不变。';return}
    const parent=verifiedCredential,active=authStamp()
    authBusy.value=true;message.value=''
    try{
      if(parent!==uni.getStorageSync(storage))throw Error('登录状态已变化，请刷新核验。')
      const r=await call<AuthResult>('/auth/wechat/verify-entered-phone','POST',{wx_phone_code:code},undefined,parent)
      if(active())await accept(r,'verify-entered',parent)
    }catch(e){
      const reason=(e as Error).message
      if(active())await boot(true)
      if(String(phase.value)==='ready')message.value=reason
      else if(String(phase.value)==='login')message.value='请重新微信登录核对手机号核验结果。'
    }finally{authBusy.value=false}
  }
  async function cancelRebind(){
    if(authBusy.value||phase.value!=='rebind'||!challenge||challenge.parent!==verifiedCredential)return
    // A lost cancellation receipt is not permission to confirm. Keep the
    // same challenge solely for idempotent cancellation until HTTP 204.
    cancelPending.value=true;authBusy.value=true;message.value=''
    const pending=challenge,active=authStamp()
    try{
      if(pending.parent!==uni.getStorageSync(storage))throw Error('登录状态已变化，请刷新核验。')
      await call<void>('/auth/wechat/rebind/cancel','POST',{challenge_token:pending.token},undefined,
        pending.parent,undefined,undefined,204)
      if(active()&&challenge===pending){
        clearChallenge();phase.value='phone';message.value='已取消换绑，原账号绑定保持不变。'
      }
    }catch(e){
      if(active() && challenge===pending)
        message.value='尚未确认取消换绑，请重试取消或退出登录。'
    }finally{authBusy.value=false}
  }
  async function rebind(){
    if(authBusy.value || cancelPending.value || phase.value!=='rebind' || !challenge || challenge.parent!==verifiedCredential)return
    authBusy.value=true;message.value=''
    const body={confirmed:true}, pending=challenge,active=authStamp()
    try {
      if(pending.parent!==uni.getStorageSync(storage))throw Error('登录状态已变化，请刷新核验。')
      const result=await call<Schema['Session']>('/auth/wechat/rebind','POST',body,rebindKey(pending.token),pending.token)
      if(active())await accept(result,'rebind')
    }
    catch(e){
      if(active() && e instanceof ApiError && e.code==='INVALID_AUTH_PROOF'){
        clearChallenge()
        // A lost successful confirmation might have consumed the old session;
        // revalidate, rather than asserting this stale restricted login is usable.
        await boot(true)
      }
      if(active() || ['login','phone'].includes(phase.value))message.value=(e as Error).message
    }
    finally{authBusy.value=false}
  }
  async function logout(){
    if(authBusy.value || switching)throw Error('请等当前微信操作完成后再退出。')
    authBusy.value=true
    try{
      await call('/auth/session','DELETE')
      forgetSession()
    }catch(e){
      if(!(e instanceof ApiError && ['SESSION_REVOKED','AUTH_REQUIRED'].includes(e.code) && phase.value==='login'))throw e
    }finally{authBusy.value=false}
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
    if(target===audience || switching || activeWrites || authBusy.value)throw new Error('请等当前操作完成后再切换。')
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
  function detach(){generation++;sessionRevision++;authPrompt.value++;verifiedCredential='';supersedeBoot();clearChallenge();context.value=null;phase.value='login'}
  return {audience,phase,context,message,authBusy,authPrompt,cancelPending,call,detailWithServices,all,boot,login,phone,enterPhone,verifyEntered,rebind,cancelRebind,logout,rotate,detach}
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
