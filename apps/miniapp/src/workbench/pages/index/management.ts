import {ref,watch} from 'vue'
import type {components} from '../../api-types'
import {actionKey,displayTime,miniapp} from '../../../../../shared/k2'

type S=components['schemas']
type Method='POST'|'PUT'|'PATCH'
export const categories=['wash','groom','other'] as const
export const categoryLabels=['洗护','美容','其他']

export function management(api:ReturnType<typeof miniapp>){
  const error=ref(''),busy=ref(false),key=actionKey()
  const inviteToken=ref(''), inviteName=ref(''), storeName=ref(''), storeAddress=ref('')
  const invitation=ref<S['StaffInvite']|null>(null), preview=ref<S['InvitePreview']|null>(null)
  const team=ref<S['StaffDirectoryEntry'][] >([]), newName=ref('')
  const nameValidation='请填写1至64个字符的本人称呼。'
  watch(newName,value=>{const name=value.trim();if(error.value===nameValidation&&name&&Array.from(name).length<=64)error.value=''},{flush:'sync'})
  const hours=ref<S['BusinessSettings']|null>(null), weekday=ref(1), from=ref('09:00'), to=ref('20:00')
  const closedDay=ref(''),closedEndDay=ref(''), closedFrom=ref('09:00'),closedTo=ref('20:00')
  const items=ref<S['ServiceItem'][] >([]), item=ref<S['ServiceItem']|null>(null)
  const itemName=ref(''), itemPrice=ref(''), itemDescription=ref(''), category=ref(0)
  const query=ref(''), customers=ref<S['StoreCustomer'][] >([]), customer=ref<S['StoreCustomer']|null>(null)
  const customerName=ref(''), phone=ref(''), wechat=ref(''), petName=ref(''), petBreed=ref(''), petType=ref(0)
  const arrivalDay=ref(''),arrivalTime=ref(''),selectedPets=ref<string[]>([])
  const matches=ref<S['AppointmentSummary'][] >([]),matchReady=ref(false)
  const desk=ref<S['Workbench']|null>(null)
  let generation=0,localDirectoryIssue:''|'contact'|'pet'=''
  const contactNeeded='请输入顾客称呼，并至少提供一种本店联系方式。',petNeeded='请填写宠物昵称与品种；尚不明确可填“不详”。'
  watch([customerName,phone,wechat],()=>{if(localDirectoryIssue==='contact'&&error.value===contactNeeded&&customerName.value.trim()&&(phone.value.trim()||wechat.value.trim())){localDirectoryIssue='';error.value=''}},{flush:'sync'})
  watch([petName,petBreed],()=>{if(localDirectoryIssue==='pet'&&error.value===petNeeded&&petName.value.trim()&&petBreed.value.trim()){localDirectoryIssue='';error.value=''}},{flush:'sync'})
  const scope=()=>[api.context.value?.platform_user_id,api.context.value?.staff_context?.store_id].join(':')
  // Reviewing an invitation for one store must never authorize a changed
  // invitation code. Invalidate synchronously, even on A -> B -> A edits.
  let previewRevision=0,reviewed=''
  function clearPreview(){
    previewRevision++;reviewed='';preview.value=null;inviteName.value=''
  }
  watch([scope,()=>inviteToken.value.trim()],clearPreview,{flush:'sync'})
  async function run(fn:()=>Promise<void>){
    if(busy.value)return
    const current=++generation
    busy.value=true;localDirectoryIssue='';error.value=''
    try{await fn()}catch(e){if(current===generation)error.value=(e as Error).message}
    finally{if(current===generation)busy.value=false}
  }
  async function change<T>(path:string,method:Method,body?:object){
    const owner=scope(),seq=generation,identity=[owner,path,body]
    const value=await api.call<T>(path,method,body,key(identity))
    if(seq!==generation||owner!==scope())throw Error('当前身份已变更，请刷新原记录。')
    key(identity,true)
    return value
  }
  async function readInvite(){
    const owner=scope(),token=inviteToken.value.trim(),revision=++previewRevision
    preview.value=null;reviewed=''
    if(!token)throw Error('请先填写入职邀请码。')
    const current=await api.call<S['InvitePreview']>('/staff-invitations/preview','POST',{invite_token:token})
    if(revision!==previewRevision||scope()!==owner||inviteToken.value.trim()!==token)return
    if(!current?.store_id||!current.store_name?.trim()||!current.store_address?.trim()||!(current.verified_mobile?.trim() || current.phone_status==='self_reported' && current.contact_mobile?.trim()))
      throw Error('邀请信息不完整，请重新查看。')
    preview.value=current;reviewed=token
    if(!inviteName.value.trim()&&current.staff_display_name)inviteName.value=current.staff_display_name
  }
  async function join(){
    if(!reviewed||!preview.value||reviewed!==inviteToken.value.trim()||!inviteName.value.trim())throw new Error('请先查看邀请并填写本人称呼。')
    await change('/staff-invitations/accept','POST',{invite_token:reviewed,staff_display_name:inviteName.value.trim()})
    inviteToken.value='';clearPreview();await api.boot()
  }
  async function register(){
    await change('/owner/store','POST',{store_name:storeName.value.trim(),store_address:storeAddress.value.trim()})
    storeName.value='';storeAddress.value='';await api.boot()
  }
  async function createInvite(){
    const owner=scope(),created=await change<S['StaffInvite']>('/owner/staff-invitations','POST')
    if(scope()===owner)invitation.value=created
  }
  async function loadTeam(){
    const owner=scope(),rows=await api.all<S['StaffDirectoryEntry']>('/owner/staff')
    if(scope()===owner)team.value=rows
  }
  async function changeMember(row:S['StaffDirectoryEntry'],action:'disable'|'restore'|'remove'){
    await change('/owner/staff/'+row.staff_id+'/'+action,'POST',{row_version:row.row_version})
    await loadTeam()
  }
  async function rename(){
    const member=api.context.value?.staff_context
    if(!member?.row_version)return
    const name=newName.value.trim()
    if(!name||Array.from(name).length>64)throw Error(nameValidation)
    const changed=await change<S['Member']>('/staff/me/display-name','PATCH',{row_version:member.row_version,staff_display_name:name})
    if(api.context.value?.staff_context!==member)return
    if(changed?.staff_id!==member.staff_id||changed.role_key!==member.role_key||changed.staff_status!=='active'||changed.staff_display_name!==name||typeof changed.row_version!=='string'||!/^[1-9][0-9]*$/.test(changed.row_version))throw Error('称呼回执尚未核实，请重新查看本人资料，不要重复提交。')
    member.staff_display_name=changed.staff_display_name;member.row_version=changed.row_version;newName.value=''
  }
  async function loadHours(){
    const owner=scope(),current=await api.call<S['BusinessSettings']>('/owner/business-settings')
    if(scope()===owner)hours.value=current
  }
  async function saveHours(weekly:S['WeeklyWindow'][],closures:S['ClosureWindow'][]){
    if(!hours.value)return
    const owner=scope()
    const current=await change<S['BusinessSettings']>('/owner/business-settings','PUT',{
      store_business_settings_version:hours.value.store_business_settings_version,
      store_business_hours:weekly,store_temporary_closures:closures
    })
    if(scope()===owner)hours.value=current
  }
  async function addWindow(){
    if(!hours.value)return
    await saveHours([...hours.value.store_business_hours,{weekday:weekday.value,local_start:from.value,local_end:to.value}],hours.value.store_temporary_closures)
  }
  async function addClosure(){
    if(!hours.value || !closedDay.value)throw new Error('请选择临休日期。')
    const day=closedDay.value
    await saveHours(hours.value.store_business_hours,[...hours.value.store_temporary_closures,{
      starts_at:day+'T'+closedFrom.value+':00+08:00',ends_at:(closedEndDay.value || day)+'T'+closedTo.value+':00+08:00'
    }])
  }
  async function removeWindow(index:number,closure:boolean){
    if(!hours.value)return
    await saveHours(hours.value.store_business_hours.filter((_,i)=>closure||i!==index),
      hours.value.store_temporary_closures.filter((_,i)=>!closure||i!==index))
  }
  async function loadItems(){
    const owner=scope(),rows=await api.all<S['ServiceItem']>('/staff/service-items')
    if(scope()===owner)items.value=rows
  }
  function edit(row:S['ServiceItem']|null){
    item.value=row;itemName.value=row?.service_item_name || '';itemPrice.value=row?.reference_price || ''
    category.value=row?categories.indexOf(row.business_item_category):0
    itemDescription.value=row?.service_item_description || ''
  }
  async function saveItem(){
    const [yuan,cents='']=itemPrice.value.trim().split('.')
    if(!/^(0|[1-9][0-9]{0,16})(\.[0-9]{1,2})?$/.test(itemPrice.value.trim()))throw new Error('请填写正确的参考价格。')
    const body={business_item_category:categories[category.value],service_item_name:itemName.value.trim(),
      reference_price:yuan+'.'+cents.padEnd(2,'0'),...(itemDescription.value.trim()?{service_item_description:itemDescription.value.trim()}:{})}
    if(item.value)await change('/owner/service-items/'+item.value.service_item_id,'PUT',{
      ...body,service_item_description:itemDescription.value.trim() || null,service_item_version:item.value.service_item_version
    })
    else await change('/owner/service-items','POST',body)
    edit(null);await loadItems()
  }
  async function toggleItem(row:S['ServiceItem']){
    await change('/owner/service-items/'+row.service_item_id+(row.service_item_enabled?'/disable':'/restore'),
      'POST',{service_item_version:row.service_item_version});edit(null);await loadItems()
  }
  let lookupRevision=0,detailRevision=0
  const searchedTerm=ref<string|null>(null),directoryLoading=ref(false),directoryError=ref('')
  watch(query,()=>{lookupRevision++;customers.value=[];searchedTerm.value=null;directoryLoading.value=false;directoryError.value=''},{flush:'sync'})
  async function findCustomers(){
    const owner=staffIdentity(),turn=++lookupRevision
    const term=query.value.trim(),current=()=>turn===lookupRevision&&staffIdentity()===owner&&query.value.trim()===term
    directoryLoading.value=true;directoryError.value=''
    try{const rows=await api.all<S['StoreCustomer']>('/staff/customers'+(term?'?query='+encodeURIComponent(term):''))
     if(current()){customers.value=rows;searchedTerm.value=term}
    }catch{if(current()){customers.value=[];searchedTerm.value=null;directoryError.value='本店顾客暂时无法读取，请重新查询。'}}
    finally{if(current())directoryLoading.value=false}
  }
  async function openCustomer(id:string){
    const owner=staffIdentity(),turn=++detailRevision,current=await api.call<S['StoreCustomer']>('/staff/customers/'+id)
    if(staffIdentity()!==owner||turn!==detailRevision)return
    if(!current||current.customer_id!==id||!Array.isArray(current.pets))throw Error('返回的不是刚才选择的本店顾客，请重新查询。')
    customer.value=current;selectedPets.value=[];matches.value=[];matchReady.value=false
    const now=displayTime(new Date().toISOString())
    arrivalDay.value=now.slice(0,10);arrivalTime.value=now.slice(11,16)
  }
  function closeCustomer(){detailRevision++;customer.value=null;selectedPets.value=[];matches.value=[];matchReady.value=false;petName.value='';petBreed.value='';petType.value=0}
  async function saveCustomer(){
    if(!customerName.value.trim()||!phone.value.trim()&&!wechat.value.trim()){localDirectoryIssue='contact';throw Error(contactNeeded)}
    const row=await change<S['StoreCustomer']>('/staff/customers','POST',{customer_name:customerName.value.trim(),
      ...(phone.value.trim()?{customer_contact_mobile:phone.value.trim()}:{}),
      ...(wechat.value.trim()?{customer_contact_wechat:wechat.value.trim()}:{})})
    customerName.value='';phone.value='';wechat.value='';await openCustomer(row.customer_id);await findCustomers()
  }
  async function savePet(){
    const current=customer.value
    if(!current)return
    if(!petName.value.trim()||!petBreed.value.trim()){localDirectoryIssue='pet';throw Error(petNeeded)}
    await change('/staff/customers/'+current.customer_id+'/pets','POST',{
      pet_name:petName.value.trim(),pet_type:['dog','cat','other'][petType.value],pet_breed:petBreed.value.trim()
    })
    petName.value='';petBreed.value='';await openCustomer(current.customer_id)
  }
  async function lookupAppointment(){
    const current=customer.value,owner=staffIdentity(),revision=++matchRevision
    matchReady.value=false;matches.value=[]
    if(!current || !selectedPets.value.length || !arrivalDay.value || !arrivalTime.value)
      throw new Error('请选择本次到店的宠物和时间。')
    const result=await api.call<S['MatchAppointmentHint']>('/staff/appointments/match','POST',{customer_id:current.customer_id,
      pet_ids:[...selectedPets.value],arrival_at:arrivalDay.value+'T'+arrivalTime.value+':00+08:00'})
    if(staffIdentity()===owner && matchRevision===revision && customer.value===current){matches.value=result.items;matchReady.value=true}
  }
  let deskRevision=0
function staffCredential(){try{return uni.getStorageSync('newpet:staff:token')||''}catch{return ''}}
  const staffIdentity=()=>[scope(),staffCredential(),api.context.value?.staff_context?.staff_id,api.context.value?.staff_context?.role_key].join(':')
  let matchRevision=0
  watch([staffIdentity,()=>customer.value?.customer_id,()=>selectedPets.value.join(':'),arrivalDay,arrivalTime],()=>{
    matchRevision++;matches.value=[];matchReady.value=false
  },{flush:'sync'})
  async function loadDesk(){
    if(!api.context.value?.staff_context || api.phase.value!=='ready')return
    const owner=staffIdentity(),revision=++deskRevision
    const snapshot=await api.call<S['Workbench']>('/staff/workbench')
    if(revision===deskRevision && staffIdentity()===owner && api.phase.value==='ready')desk.value=snapshot
  }
  function reset(){
    lookupRevision++;detailRevision++;searchedTerm.value=null;directoryError.value='';directoryLoading.value=false;deskRevision++;generation++;busy.value=false;error.value='';invitation.value=null;clearPreview();team.value=[];hours.value=null
    storeName.value='';storeAddress.value='';customerName.value='';phone.value='';wechat.value=''
    petName.value='';petBreed.value='';petType.value=0;arrivalDay.value='';arrivalTime.value=''
    weekday.value=1;from.value='09:00';to.value='20:00';closedDay.value='';closedEndDay.value='';closedFrom.value='09:00';closedTo.value='20:00'
    items.value=[];customers.value=[];customer.value=null;desk.value=null;inviteToken.value=''
    selectedPets.value=[];matches.value=[];matchReady.value=false;edit(null);newName.value='';query.value=''
  }
  return {busy,error,run,reset,inviteToken,inviteName,storeName,storeAddress,invitation,preview,register,join,readInvite,
    createInvite,team,loadTeam,changeMember,newName,rename,hours,loadHours,weekday,from,to,closedDay,closedEndDay,closedFrom,closedTo,
    addWindow,addClosure,removeWindow,items,item,itemName,itemPrice,itemDescription,category,loadItems,edit,saveItem,toggleItem,
    query,customers,customer,customerName,phone,wechat,petName,petBreed,petType,searchedTerm,directoryLoading,directoryError,closeCustomer,findCustomers,openCustomer,saveCustomer,savePet,
    arrivalDay,arrivalTime,selectedPets,matches,matchReady,lookupAppointment,desk,loadDesk}
}
