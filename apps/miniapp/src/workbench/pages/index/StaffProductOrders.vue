<template>
  <view id="staff-product-order" class="product-panel np-widget fd-product-pages">
    <view class="fd-navtitle"><button class="fd-back" :class="{'fd-off':nested}" aria-label="返回业务" @click="emit('close')"><view class="np-glyph np-i-back"/></button><button v-if="nested" class="fd-back" :disabled="busy" aria-label="返回商品上一级" @click="backProduct"><view class="np-glyph np-i-back"/></button><text>{{productPageTitle}}</text></view>
    <view class="product-actions fd-queue-main" :class="{'fd-off':nested}">
      <button class="secondary np-action np-secondary" :disabled="saving" @click="w.load()">商品需求</button>
      <button class="secondary np-action np-secondary" :disabled="saving" @click="w.showCounter()">柜台开单</button>
    </view>
    <text v-if="loading" class="muted np-loading np-note">正在读取，请稍候…</text>
    <text v-if="saving" class="muted np-loading np-note">正在提交，请勿重复操作…</text>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <text v-if="notice" class="result">{{notice}}</text>
    <view v-if="pendingCounter" class="product-block">
      <text class="muted np-note">上一次柜台开单结果未确认；请先核实原请求，不要重复开单。</text>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.retryCounter()">核实上次柜台开单</button>
    </view>
    <view v-if="pendingReturn" class="product-block">
      <text class="muted np-note">原单 {{pendingReturn.id}} 的退货登记结果未确认；请先核实原请求。</text>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.retryReturn()">核实上次退货</button>
    </view>
    <template v-if="view!=='detail'">
      <button class="fd-text-link" @click="lookupOpen=!lookupOpen">{{lookupOpen?'收起顾客筛选':selectedCustomer?'已选 '+selectedCustomer.customer_name:(view==='counter'?'选择本店顾客（选填）':'按顾客筛选')}}</button>
      <view class="product-block fd-card" :class="{'fd-off':!lookupOpen}">
        <view class="product-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view>{{view==='counter'?'选择顾客（选填）':'按本店顾客手机号筛选'}}</view>
        <view v-if="selectedCustomer">
          已选　{{selectedCustomer.customer_name}} · {{selectedCustomer.customer_contact_mobile}}
          <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.clearCustomer()">{{view==='counter'?'改为匿名':'清除顾客筛选'}}</button>
        </view>
        <input aria-label="完整手机号（不支持微信号）" class="np-field" v-model="phone" :disabled="busy" maxlength="24" placeholder="完整手机号（不支持微信号）" @confirm="w.searchCustomers()"/>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="w.searchCustomers()">查找本店顾客</button>
        <view v-for="c in customers" :key="c.customer_id" class="product-block">
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.selectCustomer(c)">选择 {{c.customer_name}} · {{c.customer_contact_mobile}}</button>
        </view>
        <text v-if="searched && !customers.length" class="muted np-note">没有匹配这个手机号的本店顾客。</text>
      </view>
    </template>

    <template v-if="view==='queue'">
      <button class="fd-text-link" @click="queueFilters=!queueFilters">{{queueFilters?'收起搜索':'搜索原单或商品'}}</button>
      <view class="fd-card" :class="{'fd-off':!queueFilters}">
      <input aria-label="筛选原单号" class="np-field" v-model="orderNumber" maxlength="20" placeholder="筛选原单号"/>
      <input aria-label="筛选原单商品名" class="np-field" v-model="productName" maxlength="128" placeholder="筛选原单商品名"/>
      </view><view class="fd-seg fd-product-tabs">
        <button class="np-action np-primary fd-seg-btn" v-for="tab in tabs" :key="tab.key" :class="group===tab.key?'active':'secondary'" @click="group=tab.key">
          {{tab.label}}（{{groups[tab.key].length}}）
        </button>
      </view>
      <text v-if="loaded && !groups[group].length" class="muted np-note">此组暂无匹配记录。</text>
      <view v-for="r in groups[group]" :key="r.order.order_id" class="product-block fd-card fd-product-queue-row">
        <view class="fd-between"><text class="fd-menu-name">{{r.items.map(i=>i.item_name).join('、')}}</text><text class="fd-flag wait">{{productStatus[r.order.customer_visible_status]}}</text></view><text class="fd-muted">原单 {{r.order.order_id}}</text>
        <text v-if="productScenario(r)">{{productScenario(r)}}</text>
        <view>{{displayTime(r.order.created_at)}} · {{r.items.map(i=>i.item_name).join('、')}}</view>
        <view v-if="group==='due'">保留截止　{{r.order_hold_expires_at ? displayTime(r.order_hold_expires_at) : '不自动取消'}}</view>
        <view>{{productPayment[r.order.payment_status]}} · 应收 {{r.order.final_receivable_amount===null?'待确认':'¥'+r.order.final_receivable_amount}}</view>
        <button class="secondary np-action np-secondary" :disabled="saving" @click="w.openOrder(r.order.order_id)">打开原单</button>
      </view>
    </template>

    <template v-if="view==='counter'"><view class="fd-card fd-counter"><text class="fd-section-name">本次柜台商品</text>
      <view class="product-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-quick"/></view>柜台开单</view>
      <text v-if="!selectedCustomer" class="muted np-note">未选择顾客时按匿名开单，不创建虚假顾客。</text>
      <input aria-label="搜索本店上架商品" class="np-field" v-model="skuQuery" maxlength="128" placeholder="搜索本店上架商品"/>
      <picker class="np-field np-picker" :range="skuLabels" :value="0" :disabled="busy || !available.length" @change="pickSku">选择柜台商品 · {{available.length}} 种</picker>
      <view v-for="line in counterLines" :key="line.id" class="product-block">
        <view>{{line.name}}</view>
        <text class="fd-field-label">购买数量</text><input aria-label="购买数量（正整数）" class="np-field" v-model="line.quantity" type="number" :disabled="busy" placeholder="购买数量（正整数）"/>
        <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.dropCounterSku(line.id)">移除</button>
      </view>
      <text class="fd-field-label">核对最终应收（元）</text><input aria-label="核对最终应收（元）" class="np-field" v-model="counterAmount" :disabled="busy" type="digit" maxlength="20" placeholder="核对最终应收（元）"/>
      <text class="muted np-note">柜台先开单并预占，不记收款；从同一原单结算后才出库。</text>
      <button class="np-action np-primary" :disabled="busy || !counterLines.length || !!pendingCounter" @click="w.createCounter()">确认柜台开单</button></view>
    </template>

    <template v-if="view==='detail' && order">
      <view class="fd-card fd-product-origin"><view class="fd-between"><text class="fd-menu-name">{{order.items.map(i=>i.item_name).join('、')}}</text><text class="fd-flag wait">{{productStatus[order.order.customer_visible_status]}}</text></view><text class="fd-muted">商品原单 {{order.order.order_id}}</text>
      <text v-if="productScenario(order)">{{productScenario(order)}}</text>
      <view v-if="order.order.customer_visible_status==='pending_settlement'">保留截止　{{order.order_hold_expires_at?displayTime(order.order_hold_expires_at):'不自动取消'}}</view>
      <view>最终应收 {{order.order.final_receivable_amount===null?'待确认':'¥'+order.order.final_receivable_amount}} · 已登记实收 ¥{{order.order.paid_amount}}</view>
      <view>{{productPayment[order.order.payment_status]}}</view></view>
      <view :class="{'fd-off':!!edit||cancelling||!!returnForm}"><view v-for="line in order.items" :key="line.order_item_id" class="product-block">
        <view>{{line.item_name}} · 原申请 {{line.requested_quantity}} · 确认 {{line.confirmed_quantity??'待确认'}}</view>
        <view>原单商品单价 ¥{{line.item_original_unit_price}}</view>
        <button v-if="isCompleted && line.confirmed_quantity && line.sku_id" class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy || !!pendingReturn"
          @click="w.beginReturn(line.order_item_id)">登记此商品实际退货</button>
      </view>
      <view class="product-actions">
        <button v-if="order.order.customer_visible_status==='pending'" class="secondary np-action np-secondary" :disabled="busy" @click="w.beginConfirm()">核对并确认需求</button>
        <button v-if="isUnsettled" class="secondary np-action np-secondary" :disabled="busy" @click="w.beginEdit()">改单／移除商品</button>
        <button v-if="isUnsettled" class="secondary np-action np-secondary" :disabled="busy" @click="cancelling=!cancelling">取消原单</button>
        <button v-if="order.order.customer_visible_status==='pending_settlement' || isCompleted" class="secondary np-action np-secondary"
          :disabled="busy || !!edit || cancelling || !!returnForm" @click="emit('pay',order.order.order_id)">打开原单收款／免单</button>
        <button class="secondary np-action np-secondary" :disabled="saving" @click="w.openOrder(order.order.order_id)">刷新原单</button>
      </view>
      </view><view v-if="edit" class="product-form fd-card fd-confirm-products">
        <view class="product-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>{{edit.mode==='confirm'?'确认需求并预占':'修改本单商品与数量'}}</view>
        <picker class="np-field np-picker" v-if="edit.mode==='confirm'" :range="attributionLabels" :value="attributionIndex"
          :disabled="busy || !attribution.length" @change="pickAttribution">
          业绩归属　{{attributionLabels[attributionIndex]}}
        </picker>
        <text v-if="edit.mode==='confirm' && attribution.length===1" class="muted np-note">要归属其他员工，请由该员工确认本人，或让有权查看名单的老板办理。</text>
        <view v-for="i in edit.items" :key="i.id" class="product-block">
          <view class="fd-between"><text class="fd-menu-name">{{i.name}}</text><text class="fd-flag">原申请 {{i.requested}}</text></view><text class="fd-muted">最多保留原单 {{i.max}} 件{{edit.mode==='confirm'?' · '+(lineAvailability[i.id]===undefined?'可售待核对':'最近读取可售 '+lineAvailability[i.id]+' 件'):''}}</text><text class="fd-field-label">本次确认数量</text>
          <view class="fd-qty-adjust"><button class="fd-count" :aria-label="'减少确认数量：'+i.name" :disabled="busy || qtyStep(i,-1)===null" @click="adjustQty(i,-1)">−</button><input aria-label="确认数量，0 表示移除" class="np-field" v-model="i.quantity" :disabled="busy" type="number" placeholder="确认数量，0 表示移除"/><button class="fd-count" :aria-label="'增加确认数量：'+i.name" :disabled="busy || qtyStep(i,1)===null" @click="adjustQty(i,1)">＋</button></view>
        </view>
        <text v-if="edit.mode==='confirm'" class="fd-muted">按原单价试算：{{editSubtotal===null?'待核对':'¥'+editSubtotal}}；不代表收款。</text>
        <text v-if="edit.mode==='confirm' || order.order.customer_visible_status==='pending_settlement'" class="fd-field-label">核对最终应收（元）</text><input class="np-field" v-if="edit.mode==='confirm' || order.order.customer_visible_status==='pending_settlement'" v-model="edit.amount" :disabled="busy" type="digit" maxlength="20" :placeholder="edit.mode==='confirm'?'核对最终应收（元）':'更改最终应收（选填，留空沿原单规则）'"/>
        <text class="fd-field-label">说明（选填）</text><textarea aria-label="操作说明（选填）" class="np-field np-area" v-model="edit.reason" :disabled="busy" maxlength="255" placeholder="操作说明（选填）"/>
        <text class="muted np-note">{{edit.mode==='confirm'?'确认只预占库存，不等于收款或成交。':'归零所有明细会取消原单；保留截止不延长。'}}</text>
        <button class="np-action np-primary" v-if="edit.mode==='confirm'" :disabled="busy" @click="w.confirm()">确认并预占</button>
        <button class="np-action np-primary" v-else :disabled="busy" @click="w.saveEdit()">保存原单修改</button>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="w.abandonEdit()">收起表单</button>
      </view>
      <view v-if="cancelling && isUnsettled" class="product-form">
        <text class="muted np-note">确认取消此原单？已预占的商品会释放，不会生成付款或出库。</text>
        <textarea aria-label="取消说明（选填）" class="np-field np-area" v-model="cancelReason" :disabled="busy" maxlength="255" placeholder="取消说明（选填）"/>
        <button class="np-action np-primary" :disabled="busy" @click="w.cancelOrder()">确认取消原单</button>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="cancelling=false">返回核对</button>
      </view>
      <view v-if="returnForm" class="product-form fd-card fd-product-return"><text class="fd-muted">原单已确认数量 {{order.items.find(i=>i.order_item_id===returnForm?.id)?.confirmed_quantity ?? '待核对'}}。原单实际可退上限由服务端校验。</text>
        <view class="product-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>实际退货 · {{returnForm.label}}</view>
        <text class="fd-field-label">实际收到退回</text><input aria-label="本次实际退回数量" class="np-field" v-model="returnForm.returned" :disabled="busy" type="number" placeholder="本次实际退回数量"/>
        <text class="fd-field-label">其中可再售 · 不可再售不入库</text><input aria-label="其中可再售数量，可填 0" class="np-field" v-model="returnForm.resale" :disabled="busy" type="number" placeholder="其中可再售数量，可填 0"/>
        <picker class="np-field np-picker" mode="date" :value="returnForm.day" :disabled="busy" @change="returnForm.day=$event.detail.value">接收日期（北京时间） {{returnForm.day}}</picker>
        <picker class="np-field np-picker" mode="time" :value="returnForm.time" :disabled="busy" @change="returnForm.time=$event.detail.value">接收时间 {{returnForm.time}}</picker>
        <text class="muted np-note">只回补可再售库存；本操作不退款。</text>
        <button class="np-action np-primary" :disabled="busy || !!pendingReturn" @click="w.saveReturn()">登记已收到退货</button>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="returnForm=null">收起表单</button>
      </view>
      <view v-if="returnReceipt" class="result">退货单 {{returnReceipt.product_return_id}} · 实退 {{returnReceipt.returned_qty}} · 入库 {{returnReceipt.resale_qty}}</view>
    </template>
  </view>
</template>
<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {productScenario,type StaffProductOrders} from './product-orders'
import {productStatus,productPayment} from '../../../../../shared/product-sales'
import {displayTime} from '../../../../../shared/k2'
const props=defineProps<{work:StaffProductOrders}>(),emit=defineEmits<{(e:'close'):void,(e:'pay',id:string):void}>()
const w=props.work
const {view,group,groups,loading,saving,busy,error,notice,loaded,phone,customers,selectedCustomer,searched,orderNumber,
  productName,order,edit,lineAvailability,attribution,cancelling,cancelReason,productChoices,counterLines,counterAmount,returnForm,returnReceipt,pendingCounter,pendingReturn}=w
const queueFilters=ref(false),lookupOpen=ref(false)
const nested=computed(()=>view.value==='detail'||view.value==='counter')
const productPageTitle=computed(()=>returnForm.value?'登记实物退回':cancelling.value?'取消原单':edit.value?.mode==='confirm'?'核对商品需求':edit.value?'修改商品明细':view.value==='counter'?'现场商品开单':view.value==='detail'?'商品原单':'商品处理')
watch([view,()=>selectedCustomer.value?.customer_id],()=>{lookupOpen.value=false;queueFilters.value=false})
function backProduct(){
 if(busy.value)return
 if(returnForm.value){returnForm.value=null;return}
 if(cancelling.value){cancelling.value=false;return}
 if(edit.value){w.abandonEdit();return}
 if(view.value==='queue'){emit('close');return}
 void w.load()
}
type CountLine={quantity:string,max:number}
function qtyStep(row:CountLine,step:-1|1){
 const q=String(row.quantity).trim();if(!/^(0|[1-9][0-9]{0,9})$/.test(q))return null
 const target=Number(q)+step
 return Number.isSafeInteger(target)&&target>=0&&target<=row.max?target:null
}
function adjustQty(row:CountLine,step:-1|1){if(busy.value)return;const next=qtyStep(row,step);if(next!==null)row.quantity=String(next)}
const editSubtotal=computed(()=>{
 const f=edit.value,o=order.value;if(!f||!o)return null;let cents=0
 for(const i of f.items){const line=o.items.find(l=>l.order_item_id===i.id),q=String(i.quantity).trim()
 if(!line||!/^(0|[1-9][0-9]{0,9})$/.test(q)||Number(q)>i.max||!/^\d+\.\d{2}$/.test(line.item_original_unit_price))return null
 const [a,b]=line.item_original_unit_price.split('.');cents+=Number(q)*(Number(a)*100+Number(b));if(!Number.isSafeInteger(cents))return null}
 return Math.floor(cents/100)+'.'+String(cents%100).padStart(2,'0')
})
const tabs=[{key:'pending',label:'待处理'},{key:'due',label:'待付款'},{key:'history',label:'历史记录'}] as const
const skuQuery=ref('')
const available=computed(()=>productChoices.value.filter(p=>!counterLines.value.some(l=>l.id===p.sku_id)&&
  (p.product_name+' '+(p.sku_spec_values?.label||'')).toLowerCase().includes(skuQuery.value.trim().toLowerCase())))
const skuLabels=computed(()=>['请选择商品',...available.value.map(p=>p.product_name+(p.sku_spec_values?' · '+p.sku_spec_values.label:'')
  +'　¥'+p.sale_price+'　可用 '+p.available_inventory_qty)])
const attributionLabels=computed(()=>['请选择，不默认归属',...attribution.value.map(row=>row.label)])
const attributionIndex=computed(()=>attribution.value.findIndex(x=>x.id===edit.value?.staff)+1)
const isCompleted=computed(()=>order.value?.order.customer_visible_status==='completed')
const isUnsettled=computed(()=>['pending','pending_settlement'].includes(order.value?.order.customer_visible_status||''))
type Pick={detail:{value:string|number}}
function pickSku(e:Pick){const p=available.value[Number(e.detail.value)-1];if(p)w.addCounterSku(p.sku_id)}
function pickAttribution(e:Pick){const p=attribution.value[Number(e.detail.value)-1];if(edit.value)edit.value.staff=p?.id||''}
</script>
<style scoped>
.product-title{font-size:32rpx;font-weight:600;margin:14rpx 0}.product-block{padding:14rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}
.product-form{background:var(--np-color-surface-subtle);padding:16rpx;border-radius:14rpx;margin:16rpx 0}.muted,.result{display:block;color:var(--np-color-text-secondary);margin:10rpx 0}
.product-actions{display:flex;flex-wrap:wrap;gap:8rpx}.product-actions .active,.product-actions .secondary{margin:5rpx 0;flex:1 0 42%;font-size:28rpx}
</style>
