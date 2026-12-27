<template>
  <view class="card np-widget np-card">
    <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-coupon"/></view>优惠券管理</view>
    <view>调整模板只影响以后发出的券，顾客已领券的条件不变。</view>
    <picker class="np-field np-picker" :range="filterLabels" :value="filters.indexOf(filter)" :disabled="busy||!!pending" @change="changeFilter(filters[Number($event.detail.value)])">显示：{{filterLabels[filters.indexOf(filter)]}}</picker>
    <button class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="list.load()">刷新模板</button>
    <text class="np-loading" v-if="loading">正在读取模板…</text>
    <text aria-live="polite" v-if="listError" class="notice np-feedback">{{listError}}</text>
    <text v-if="loaded&&!rows.length&&!listError">此状态下没有模板</text>
    <view v-for="row in rows" :key="row.coupon_template_id" class="coupon-line">
      <view>{{row.coupon_name}} · {{row.coupon_enabled?'已启用':'已停用'}}</view>
      <view>{{kindNames[row.terms.coupon_type]}} · {{termsLabel(row.terms)}} · {{row.terms.validity_days}} 天有效</view>
      <view v-if="row.coupon_note">店内备注：{{row.coupon_note}}</view>
      <button size="mini" class="secondary np-action np-secondary np-inline" :disabled="busy||!!pending" @click="edit(row)">编辑</button>
      <button size="mini" class="secondary np-action np-secondary np-inline" :disabled="busy||!!pending" @click="toggle(row)">{{row.coupon_enabled?'停用':'恢复'}}</button>
    </view>
    <button v-if="next" class="secondary np-action np-secondary" :disabled="loading" @click="list.load(true)">更多模板</button>
    <button class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="newForm()">新增券模板</button>
    <view v-if="showForm">
      <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-coupon"/></view>{{editing?'编辑券模板':'新建券模板（默认启用）'}}</view>
      <input aria-label="券名称" class="np-field" v-model="form.name" :disabled="busy||!!pending" maxlength="100" placeholder="券名称"/>
      <picker class="np-field np-picker" :range="typeLabels" :disabled="busy||!!pending" :value="kinds.indexOf(form.type)" @change="form.type=kinds[Number($event.detail.value)]">类型：{{kindNames[form.type]}}</picker>
      <input aria-label="减免金额（元）" class="np-field" v-if="form.type!=='percentage_discount'" v-model="form.amount" type="digit" :disabled="busy||!!pending" placeholder="减免金额（元）"/>
      <input aria-label="折扣比例，如 0.9 表示九折" class="np-field" v-else v-model="form.rate" type="digit" :disabled="busy||!!pending" placeholder="折扣比例，如 0.9 表示九折"/>
      <input class="np-field" v-model="form.minimum" type="digit" :disabled="busy||!!pending" :placeholder="form.type==='full_reduction'?'使用门槛金额（必填）':'使用门槛金额（选填）'"/>
      <input aria-label="最高减免金额（选填）" class="np-field" v-if="form.type==='percentage_discount'" v-model="form.cap" type="digit" :disabled="busy||!!pending" placeholder="最高减免金额（选填）"/>
      <view>适用范围</view>
      <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy||!!pending" @click="form.businesses=[...categories]">全部消费</button>
      <checkbox-group @change="form.businesses=$event.detail.value"><label v-for="cat in categories" :key="cat"><checkbox :value="cat" :checked="form.businesses.includes(cat)" :disabled="busy||!!pending"/>{{scopeNames[cat]}}</label></checkbox-group>
      <input aria-label="限定服务项目 ID（选填，以逗号分隔）" class="np-field" v-model="form.serviceIds" :disabled="busy||!!pending" maxlength="-1" placeholder="限定服务项目 ID（选填，以逗号分隔）"/>
      <input aria-label="限定商品 SKU ID（选填，以逗号分隔）" class="np-field" v-model="form.skuIds" :disabled="busy||!!pending" maxlength="-1" placeholder="限定商品 SKU ID（选填，以逗号分隔）"/>
      <input aria-label="领取后有效天数" class="np-field" v-model="form.days" type="number" :disabled="busy||!!pending" placeholder="领取后有效天数"/>
      <textarea aria-label="店内备注（选填，顾客不可见）" class="np-field np-area" v-model="form.note" maxlength="500" :disabled="busy||!!pending" placeholder="店内备注（选填，顾客不可见）"/>
      <button class="np-action np-primary" :disabled="busy||!!pending" @click="save()">保存模板</button>
      <button class="secondary np-action np-secondary" :disabled="busy||!!pending" @click="showForm=false">取消编辑</button>
    </view>
    <button class="np-action np-primary" v-if="pending" :disabled="busy" @click="retry()">核实上次{{pending.description}}</button>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text><text v-if="notice">{{notice}}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,onMounted} from 'vue'
import {useCouponPage,useCouponWrite,useLifetime,staffScope,scopeNames,kindNames,termsLabel} from './coupon-tools'
import type {Api,S} from './coupon-tools'
const props=defineProps<{api:Api,store:string}>()
type Template=S['CouponTemplate'];type Kind=S['CouponTerms']['coupon_type'];type Cat=S['BusinessCategory']
const initial=staffScope(props.api,props.store,true),current=useLifetime(()=>!!initial&&initial===staffScope(props.api,props.store,true))
const filter=ref<'active'|'disabled'|'all'>('all'),filters=['all','active','disabled'] as const,filterLabels=['全部','启用','停用']
const categories=Object.keys(scopeNames) as Cat[],kinds=Object.keys(kindNames) as Kind[],typeLabels=kinds.map(k=>kindNames[k])
const list=useCouponPage<Template>(props.api,()=>'/staff/coupon-templates?template_state='+filter.value,current)
const {rows,next,loaded,busy:loading,error:listError}=list
const op=useCouponWrite(props.api,initial+':owner-templates',current),{pending,error,notice}=op
const confirming=ref(false),busy=computed(()=>confirming.value||op.busy.value)
const editing=ref<Template|null>(null),showForm=ref(false)
const fresh=()=>({name:'',type:'full_reduction' as Kind,amount:'',rate:'',minimum:'',cap:'',days:'',businesses:[...categories],serviceIds:'',skuIds:'',note:'',enabled:true})
const form=ref(fresh())
async function changeFilter(value:typeof filters[number]){if(!current()||pending.value||busy.value||!filters.includes(value))return;filter.value=value;await list.load()}
function newForm(){if(!current()||pending.value||busy.value)return;error.value='';notice.value='';editing.value=null;form.value=fresh();showForm.value=true}
function edit(row:Template){
  if(!current()||pending.value||busy.value)return
  const t=row.terms;editing.value=row;showForm.value=true;error.value='';notice.value=''
  form.value={name:row.coupon_name,type:t.coupon_type,amount:t.discount_amount||'',rate:t.discount_rate||'',minimum:t.minimum_spend||'',cap:t.max_discount_amount||'',
    days:String(t.validity_days),businesses:[...t.applicable_scope.business_types],serviceIds:(t.applicable_scope.service_item_ids||[]).join(','),skuIds:(t.applicable_scope.sku_ids||[]).join(','),note:row.coupon_note||'',enabled:row.coupon_enabled}
}
function ids(raw:string){if(!raw.trim())return []
  const a=raw.trim().split(/[，,\s]+/);if(a.length>100||new Set(a).size!==a.length||a.some(id=>!/^[1-9]\d{0,19}$/.test(id)||(id.length===20&&id>'18446744073709551615')))throw Error('项目或 SKU ID 须为本店不重复的有效 ID，每类最多 100 项。')
  return a
}
function amount(raw:string,positive:boolean){
  if(!/^(0|[1-9]\d{0,16})(\.\d{1,2})?$/.test(raw)||positive&&!/[1-9]/.test(raw))throw Error(positive?'金额须大于零，最多两位小数。':'门槛不能为负，最多两位小数。')
  const [a,b='']=raw.split('.');return a+'.'+b.padEnd(2,'0')
}
function payload():S['CouponTemplateInput']{
  const f=form.value,name=f.name.trim(),days=Number(f.days),svc=ids(f.serviceIds),skus=ids(f.skuIds)
  if(!name||!Number.isInteger(days)||days<1||days>2147483647)throw Error('请填写券名称及正整数有效天数。')
  if(!f.businesses.length||new Set(f.businesses).size!==f.businesses.length||f.businesses.some(c=>!categories.includes(c)))throw Error('请至少选择一种适用业务。')
  const terms:S['CouponTemplateTerms']={coupon_type:f.type,applicable_scope:{business_types:[...f.businesses],...(svc.length?{service_item_ids:svc}:{}),...(skus.length?{sku_ids:skus}:{})},validity_days:days}
  if(f.type==='percentage_discount'){
    if(!/^0\.(?=[0-9]{0,3}[1-9])[0-9]{1,4}(?![\s\S])/.test(f.rate))throw Error('折扣比例须大于 0、小于 1，最多四位小数，例如 0.9。')
    terms.discount_rate=f.rate;if(f.cap)terms.max_discount_amount=amount(f.cap,true)
  }else terms.discount_amount=amount(f.amount,true)
  if(f.type==='full_reduction'||f.minimum)terms.minimum_spend=amount(f.minimum,f.type==='full_reduction')
  return {coupon_name:name,terms,coupon_note:f.note.trim()||null}
}
const base='/owner/coupon-templates'
async function done(){showForm.value=false;editing.value=null;await list.load()}
async function retry(){await op.retry(done)}
async function save(){
  if(!current()||busy.value||pending.value||!showForm.value)return
  error.value='';notice.value=''
  try{const input=payload(),r=editing.value
    if(r)await op.start(base+'/'+r.coupon_template_id,'PUT',{...input,row_version:r.row_version,coupon_enabled:r.coupon_enabled},'修改模板',done)
    else await op.start(base,'POST',input,'新增模板',done)
  }catch(e){if(current())error.value=(e as Error).message}
}
async function toggle(row:Template){
  if(!current()||busy.value||pending.value)return
  const verb=row.coupon_enabled?'停用':'恢复'
  confirming.value=true
  try{
    const result=await uni.showModal({title:verb+'券模板',content:verb+'「'+row.coupon_name+'」？已发券不受影响。'})
    if(!result.confirm||!current())return
    await op.start(base+'/'+row.coupon_template_id,'PUT',{row_version:row.row_version,coupon_name:row.coupon_name,terms:row.terms,coupon_note:row.coupon_note??null,coupon_enabled:!row.coupon_enabled},verb+'模板',done)
  }catch(e){if(current())error.value=(e as Error).message}finally{if(current())confirming.value=false}
}
onMounted(()=>list.load())
</script>
<style scoped>.coupon-line{padding:12rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}</style>
