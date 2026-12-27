<template>
  <view class="stock-panel np-widget fd-stock-pages">
    <view class="fd-navtitle"><button class="fd-back" aria-label="返回业务" :class="{'fd-off':inner}" @click="emit('close')"><view class="np-glyph np-i-back"/></button><button v-if="inner" class="fd-back" aria-label="返回库存上一级" :disabled="busy" @click="backStock"><view class="np-glyph np-i-back"/></button><text>{{stockTitle}}</text></view>
    <view class="stock-nav fd-seg fd-stock-nav" :class="{'fd-off':inner}">
      <button class="secondary np-action np-secondary fd-seg-btn" :class="{'fd-on':view==='products'}" @click="w.showProducts()">商品</button>
      <button class="secondary np-action np-secondary fd-seg-btn" :class="{'fd-on':view==='categories'}" @click="w.showCategories()">商品分类</button>
      <button class="secondary np-action np-secondary fd-seg-btn" @click="w.start()">{{activeId?'继续本机草稿':'商品入库'}}</button>
      <button class="secondary np-action np-secondary fd-seg-btn" :class="{'fd-on':view==='history'}" @click="w.showHistory()">入库记录</button>
    </view>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{adjustment?'上次保存未成功：':''}}{{error}}</text><text v-if="note" class="success np-success">{{note}}</text>
    <text v-if="busy" class="muted np-loading np-note">正在读取或保存，请稍候…</text>
    <template v-if="view==='categories'">
      <view class="fd-section-line" :class="{'fd-off':editingCategory}"><text class="fd-section-name">本店商品分类</text></view>
      <button class="secondary np-action np-secondary fd-card-button" :class="{'fd-off':editingCategory}" :disabled="busy" @click="w.editCategory()">新增分类</button>
      <view v-for="c in categories" :key="c.product_category_id" class="stock-record fd-card" :class="{'fd-off':editingCategory}">
        <view>{{c.product_category_name}}　<text class="muted np-note">排序 {{c.product_category_sort_order}}</text></view>
        <text v-if="c.product_category_is_fallback" class="muted np-note">系统兜底分类，不能改名或删除</text>
        <view v-else class="actions"><button class="secondary np-action np-secondary" :disabled="busy" @click="w.editCategory(c)">编辑</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.removeCategory(c)">删除</button></view>
      </view>
      <view v-if="editingCategory" class="stock-form fd-card">
        <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-box"/></view>{{categoryForm.id?'编辑分类':'新增分类'}}</view>
        <text class="fd-field-label">分类名称</text><input aria-label="分类名称" class="np-field" v-model="categoryForm.name" :disabled="busy" maxlength="64" placeholder="分类名称"/>
        <text class="fd-field-label">排序</text><input aria-label="排序整数" class="np-field" v-model="categoryForm.sort" :disabled="busy" placeholder="排序整数"/>
        <view class="actions"><button class="stock-primary np-action np-primary" :disabled="busy" @click="w.saveCategory()">保存分类</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="editingCategory=false">收起</button></view>
      </view>
    </template>
    <template v-if="view==='products'">
      <view :class="{'fd-off':inner}"><view class="fd-between fd-section-line"><text class="fd-section-name">本店单 SKU 商品</text><button class="fd-text-link" @click="filters=!filters">{{filters?'收起筛选':'搜索与筛选'}}</button></view><view class="fd-card" :class="{'fd-off':!filters}">
      <input aria-label="搜索商品名称或条码" class="np-field" v-model="query" placeholder="搜索商品名称或条码" maxlength="128" @confirm="w.showProducts()"/>
      <picker class="np-field np-picker" :range="statusLabels" :value="statusIndex" @change="setStatus">状态　{{statusLabels[statusIndex]}}</picker>
      <picker class="np-field np-picker" :range="groupNames" :value="groupIndex" @change="setGroup">分类　{{groupNames[groupIndex]}}</picker>
      <button class="secondary np-action np-secondary" @click="w.showProducts()">查询／刷新</button></view>
        <button class="secondary np-action np-secondary fd-text-link" :disabled="busy" @click="w.editProduct()">新增商品</button></view>
      <view v-if="editing" class="stock-form fd-card">
        <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>{{productForm.id?'编辑商品资料':'新增单 SKU 商品'}}</view>
        <text class="muted np-note">{{productForm.id?'本表单不改变库存、预占和历史记录。':'新商品初始库存为 0，请在商品入库登记实际到货。'}}</text>
        <StockProductFields :form="productForm" :categories="categories" :disabled="busy"/>
        <view class="actions"><button class="stock-primary np-action np-primary" :disabled="busy" @click="w.saveProduct()">保存商品</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="editing=false">收起</button></view>
      </view>
      <text v-if="!busy && !visible.length && !error" class="muted np-note">没有匹配的商品</text>
      <view v-for="p in visible" :key="p.sku_id" class="stock-record fd-card fd-stock-record" :class="{'fd-off':editing || (selectedSku && selectedSku!==p.sku_id) || (adjustment && adjustment.row.sku_id!==p.sku_id)}">
        <view class="fd-between fd-stock-product"><view class="fd-svc-thumb"><view class="np-glyph np-i-box"/></view><view class="fd-grow"><text class="fd-menu-name">{{p.product_name}}</text><text class="fd-muted">{{p.sku_spec_values?.label || '无规格'}} · {{p.product_enabled?'已上架':'已下架'}} · ¥{{p.sale_price}}</text></view><text class="fd-flag" :class="p.inventory_status==='out_of_stock'?'hint':'go'">{{p.inventory_status==='out_of_stock'?'缺货':'有货'}}</text></view>
        <view class="fd-stock-qty"><view class="fd-between"><text>总库存</text><text>{{p.on_hand_inventory_qty}}</text></view><view class="fd-between"><text>预占</text><text>{{p.reserved_inventory_qty}}</text></view><view class="fd-between"><text>可用</text><text>{{p.available_inventory_qty}}</text></view></view>
        <button class="fd-card-button" :class="{'fd-off':inner}" :aria-label="'查看商品资料：'+p.product_name" @click="selectedSku=p.sku_id">查看商品资料</button>
        <view class="fd-stock-actions" :class="{'fd-off':selectedSku!==p.sku_id||!!adjustment}"><text class="fd-muted">分类：{{categories.find(c=>c.product_category_id===p.product_category_id)?.product_category_name || '本店分类'}}。改资料和盘点不改历史交易。</text><button class="secondary np-action np-secondary" :disabled="busy" @click="w.editProduct(p)">编辑／上下架</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.beginAdjust(p)">修改库存</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.removeProduct(p)">删除误建商品</button></view>
        <view v-if="adjustment?.row.sku_id===p.sku_id" class="stock-form">
          <view class="stock-title np-heading">盘点纠错 · {{p.product_name}}</view>
          <text class="muted np-note">只填正确的当前总库存，不改预占或原入库单。当前预占 {{adjustment.row.reserved_inventory_qty}}。</text>
          <text class="fd-field-label">盘点后的总库存</text><input aria-label="正确的当前总库存" class="np-field" v-model="adjustment.quantity" :disabled="busy" type="number" placeholder="正确的当前总库存"/>
          <text class="fd-field-label">调整说明（选填）</text><input aria-label="纠错说明（选填）" class="np-field" v-model="adjustment.reason" maxlength="255" :disabled="busy" placeholder="纠错说明（选填）"/>
          <view class="fd-between" v-if="adjustFacts"><text>{{adjustFacts.ok?'调整后可用':'当前数量不可保存'}}</text><text>{{adjustFacts.text}}</text></view><button class="np-action np-primary" :disabled="busy" @click="w.adjustInventory()">保存库存纠错</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="adjustment=null">收起</button>
        </view>
      </view>
    </template>
    <template v-if="view==='intake'">
      <view class="fd-card" :class="{'fd-off':!!review || !!detail}"><text class="fd-section-name">手动入库</text></view>
      <text class="muted np-note" :class="{'fd-off':!!detail}">{{w.localDraftNotice}}</text>
      <template v-if="draft">
        <view class="fd-card fd-stock-intake" :class="{'fd-off':!!review}"><text class="fd-muted">原草稿 {{draft.stock_intake_id}} · 编辑未过账</text><text class="fd-field-label">商品</text>
        <input aria-label="筛选待入库的商品名称或规格" class="np-field" v-model="lookup" placeholder="筛选待入库的商品名称或规格"/>
        <picker class="np-field np-picker" :range="choiceLabels" :disabled="busy || !filteredChoices.length" :value="-1" @change="addChoice">＋ 选择已有商品（{{filteredChoices.length}} 项）</picker>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="w.addNew()">＋ 到货的是新商品</button>
        <view v-for="(line,i) in lines" :key="line.key" class="stock-record">
          <view class="stock-title np-heading">第 {{i+1}} 行 · {{line.kind==='new'?'随本单新建商品':line.title}}</view>
          <StockProductFields v-if="line.kind==='new'" :form="line.product" :categories="categories" :disabled="busy"/>
          <text class="fd-field-label">实际到货数量</text><input aria-label="本次增加数量（正整数）" class="np-field" v-model="line.qty" type="number" :disabled="busy" placeholder="本次增加数量（正整数）"/>
          <text class="fd-field-label">进货单价（元，选填）</text><input aria-label="进货单价（元，选填）" class="np-field" v-model="line.cost" type="digit" :disabled="busy" placeholder="进货单价（元，选填）"/>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.dropLine(line.key)">移除此行</button>
        </view>
        <text v-if="!lines.length" class="muted np-note">请先添加实际到货的商品。</text>
        <button class="fd-card-button fd-primary" :disabled="busy || !lines.length" @click="w.prepareReview()">核对实际到货</button></view>
        <view v-if="review" class="fd-card fd-stock-review"><text class="fd-section-name">进货单 {{draft.stock_intake_id}}</text><view v-for="(line,i) in review.rows" :key="i" class="fd-stock-qty"><text class="fd-menu-name">{{line.name}}</text><view class="fd-between"><text>本次到货</text><text>{{line.qty}} 件</text></view><view class="fd-between"><text>进货单价</text><text>{{line.cost===undefined?'未填写':'¥'+line.cost}}</text></view></view><text class="fd-muted">核对不会增加库存；确认过账后保留这张原单。</text></view>
        <button class="np-action np-primary fd-stock-commit" :class="{'fd-off':!review}" :disabled="busy || !lines.length" @click="w.post()">确认入库 · {{lines.length}} 行</button>
      </template>
    </template>
    <template v-if="view==='history' && !detail">
      <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-box"/></view>最近 15 天已过账入库单</view>
      <text v-if="!busy && !error && !history.length" class="muted np-empty np-note">暂无已入库记录</text>
      <button v-for="r in history" :key="r.stock_intake_id" class="secondary np-action np-secondary" @click="w.openHistory(r.stock_intake_id)">
        {{r.stock_intake_posted_at?displayTime(r.stock_intake_posted_at):''}} · {{r.stock_intake_method==='manual'?'人工入库':'拍照入库'}}
        <view>单号 {{r.stock_intake_id}}　{{r.items.length}} 行</view>
      </button>
    </template>
    <view v-if="detail" class="stock-record fd-card">
      <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-box"/></view>{{detail.stock_intake_status==='posted'?'已入库 · 只读记录':'入库单记录'}}</view>
      <view>单号 {{detail.stock_intake_id}}</view>
      <view v-if="detail.stock_intake_posted_at">过账时间　{{displayTime(detail.stock_intake_posted_at)}}</view>
      <view v-for="(row,i) in detail.items" :key="i" class="stock-record">
        <view>第 {{i+1}} 行 · {{lineName(row)}}</view>
        <view>入库数量 {{row.stock_intake_quantity}}　进货单价 {{row.purchase_unit_price===undefined?'未填写':'¥'+row.purchase_unit_price}}</view>
      </view>
      <button class="secondary np-action np-secondary" @click="w.showProducts()">查看最新库存</button>
      <button class="secondary np-action np-secondary" @click="w.showHistory()">返回入库记录</button>
    </view>
  </view>
</template>
<script setup lang="ts">
import {ref,computed,watch} from 'vue'
import {integer} from '../../../../../shared/product-sales'
import type {StockWork} from './stock'
import type {Intake} from './stock-form'
import {displayTime} from '../../../../../shared/k2'
import StockProductFields from './StockProductFields.vue'
const props=defineProps<{work:StockWork}>(),emit=defineEmits<{(e:'close'):void}>()
const w={...props.work,post:props.work.postReviewed}
const {view,busy,error,note,categories,visible,query,enabled,byCategory,editing,editingCategory,
  productForm,categoryForm,choices,draft,activeId,lines,history,detail,adjustment,review}=w
const filters=ref(false),selectedSku=ref('')
const inner=computed(()=>!!(selectedSku.value||editing.value||editingCategory.value||adjustment.value||detail.value||view.value==='intake'))
const stockTitle=computed(()=>review.value?'核对进货':detail.value?'入库原单':adjustment.value?'库存调整':editing.value?(productForm.value.id?'编辑商品':'新增商品'):selectedSku.value?'商品资料':editingCategory.value?'编辑分类':view.value==='intake'?'手动入库':view.value==='history'?'入库记录':view.value==='categories'?'商品与分类':'商品与库存')
const adjustFacts=computed(()=>{const a=adjustment.value;if(!a)return null
 try{const n=integer(a.quantity,0),reserved=a.row.reserved_inventory_qty;return n<reserved?{ok:false,text:'小于预占 '+reserved+' 件'}:{ok:true,text:(n-reserved)+' 件'}}catch{return {ok:false,text:'请填写非负整数'}}})
watch([view,visible],()=>{if(view.value!=='products'||!visible.value.some(p=>p.sku_id===selectedSku.value))selectedSku.value=''},{flush:'sync'})
function backStock(){
 if(busy.value)return
 if(review.value){w.cancelReview();return}
 if(adjustment.value){adjustment.value=null;return}
 if(editing.value){editing.value=false;return}
 if(editingCategory.value){editingCategory.value=false;return}
 if(selectedSku.value){selectedSku.value='';return}
 if(detail.value){void w.showHistory();return}
 if(view.value==='intake'){void w.showProducts();return}
 emit('close')
}
const lookup=ref(''),statusValues=['true','false',''] as const,statusLabels=['已上架','已下架','全部']
const statusIndex=computed(()=>statusValues.indexOf(enabled.value))
const groupNames=computed(()=>['全部分类',...categories.value.map(c=>c.product_category_name)])
const groupIndex=computed(()=>Math.max(0,categories.value.findIndex(c=>c.product_category_id===byCategory.value)+1))
const filteredChoices=computed(()=>{const q=lookup.value.trim().toLowerCase()
  return choices.value.filter(p=>!q || (p.product_name+' '+(p.sku_spec_values?.label??'')).toLowerCase().includes(q))})
const choiceLabels=computed(()=>filteredChoices.value.map(p=>p.product_name+(p.sku_spec_values?' · '+p.sku_spec_values.label:'')+'　#'+p.sku_id))
type Pick={detail:{value:string|number}}
function setStatus(e:Pick){enabled.value=statusValues[Number(e.detail.value)]||'';w.showProducts()}
function setGroup(e:Pick){byCategory.value=categories.value[Number(e.detail.value)-1]?.product_category_id??''}
function addChoice(e:Pick){const p=filteredChoices.value[Number(e.detail.value)];if(p)w.addExisting(p)}
function lineName(row:Intake['items'][number]){if('new_product' in row)return row.new_product.product_name+(row.new_product.sku_spec_values?' · '+row.new_product.sku_spec_values.label:'');return 'SKU '+row.sku_id}
</script>
<style scoped>
.stock-title{font-size:34rpx;font-weight:600;margin:18rpx 0 12rpx}.stock-record{padding:18rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}
.muted{color:var(--np-color-text-secondary);font-size:28rpx;display:block;padding:8rpx 0}.success{color:var(--np-color-status-success-ink);margin:16rpx 0}
.stock-nav,.actions{display:flex;flex-wrap:wrap;gap:8rpx}.stock-nav .secondary,.actions .secondary,.actions .stock-primary{margin:6rpx 0;flex:1 0 40%;font-size:28rpx}
.stock-form{background:var(--np-color-surface-subtle);padding:16rpx;border-radius:14rpx;margin:16rpx 0}
</style>
