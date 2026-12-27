<template>
  <view class="card stock-panel np-widget np-card">
    <button class="secondary np-action np-secondary" @click="emit('close')">返回业务</button>
    <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>商品管理</view>
    <view class="stock-nav">
      <button class="secondary np-action np-secondary" @click="w.showProducts()">商品</button>
      <button class="secondary np-action np-secondary" @click="w.showCategories()">商品分类</button>
      <button class="secondary np-action np-secondary" @click="w.start()">{{activeId?'继续本机草稿':'商品入库'}}</button>
      <button class="secondary np-action np-secondary" @click="w.showHistory()">入库记录</button>
    </view>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text><text v-if="note" class="success np-success">{{note}}</text>
    <text v-if="busy" class="muted np-loading np-note">正在读取或保存，请稍候…</text>
    <template v-if="view==='categories'">
      <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view>本店商品分类</view>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.editCategory()">新增分类</button>
      <view v-for="c in categories" :key="c.product_category_id" class="stock-record">
        <view>{{c.product_category_name}}　<text class="muted np-note">排序 {{c.product_category_sort_order}}</text></view>
        <text v-if="c.product_category_is_fallback" class="muted np-note">系统兜底分类，不能改名或删除</text>
        <view v-else class="actions"><button class="secondary np-action np-secondary" :disabled="busy" @click="w.editCategory(c)">编辑</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.removeCategory(c)">删除</button></view>
      </view>
      <view v-if="editingCategory" class="stock-form">
        <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-box"/></view>{{categoryForm.id?'编辑分类':'新增分类'}}</view>
        <input aria-label="分类名称" class="np-field" v-model="categoryForm.name" :disabled="busy" maxlength="64" placeholder="分类名称"/>
        <input aria-label="排序整数" class="np-field" v-model="categoryForm.sort" :disabled="busy" placeholder="排序整数"/>
        <view class="actions"><button class="stock-primary np-action np-primary" :disabled="busy" @click="w.saveCategory()">保存分类</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="editingCategory=false">收起</button></view>
      </view>
    </template>
    <template v-if="view==='products'">
      <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view>本店单 SKU 商品</view>
      <input aria-label="搜索商品名称或条码" class="np-field" v-model="query" placeholder="搜索商品名称或条码" maxlength="128" @confirm="w.showProducts()"/>
      <picker class="np-field np-picker" :range="statusLabels" :value="statusIndex" @change="setStatus">状态　{{statusLabels[statusIndex]}}</picker>
      <picker class="np-field np-picker" :range="groupNames" :value="groupIndex" @change="setGroup">分类　{{groupNames[groupIndex]}}</picker>
      <view class="actions"><button class="secondary np-action np-secondary" @click="w.showProducts()">查询／刷新</button>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="w.editProduct()">新增商品</button></view>
      <view v-if="editing" class="stock-form">
        <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>{{productForm.id?'编辑商品资料':'新增单 SKU 商品'}}</view>
        <text class="muted np-note">{{productForm.id?'本表单不改变库存、预占和历史记录。':'新商品初始库存为 0，请在商品入库登记实际到货。'}}</text>
        <StockProductFields :form="productForm" :categories="categories" :disabled="busy"/>
        <view class="actions"><button class="stock-primary np-action np-primary" :disabled="busy" @click="w.saveProduct()">保存商品</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="editing=false">收起</button></view>
      </view>
      <text v-if="!busy && !visible.length && !error" class="muted np-note">没有匹配的商品</text>
      <view v-for="p in visible" :key="p.sku_id" class="stock-record">
        <view class="stock-title np-heading">{{p.product_name}}　¥{{p.sale_price}}</view>
        <view>{{p.sku_spec_values?.label || '无规格'}} · {{p.product_enabled?'已上架':'已下架'}} · {{p.inventory_status==='out_of_stock'?'缺货':'有货'}}</view>
        <view>总库存 {{p.on_hand_inventory_qty}}　预占 {{p.reserved_inventory_qty}}　可用 {{p.available_inventory_qty}}</view>
        <view class="actions"><button class="secondary np-action np-secondary" :disabled="busy" @click="w.editProduct(p)">编辑／上下架</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.beginAdjust(p)">修改库存</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.removeProduct(p)">删除误建商品</button></view>
        <view v-if="adjustment?.row.sku_id===p.sku_id" class="stock-form">
          <view class="stock-title np-heading">盘点纠错 · {{p.product_name}}</view>
          <text class="muted np-note">只填正确的当前总库存，不改预占或原入库单。当前预占 {{adjustment.row.reserved_inventory_qty}}。</text>
          <input aria-label="正确的当前总库存" class="np-field" v-model="adjustment.quantity" :disabled="busy" type="number" placeholder="正确的当前总库存"/>
          <input aria-label="纠错说明（选填）" class="np-field" v-model="adjustment.reason" maxlength="255" :disabled="busy" placeholder="纠错说明（选填）"/>
          <button class="np-action np-primary" :disabled="busy" @click="w.adjustInventory()">保存库存纠错</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="adjustment=null">收起</button>
        </view>
      </view>
    </template>
    <template v-if="view==='intake'">
      <view class="stock-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-box"/></view>人工入库</view>
      <text class="muted np-note">{{w.localDraftNotice}}</text>
      <template v-if="draft">
        <view>草稿单号 {{draft.stock_intake_id}}</view>
        <input aria-label="筛选待入库的商品名称或规格" class="np-field" v-model="lookup" placeholder="筛选待入库的商品名称或规格"/>
        <picker class="np-field np-picker" :range="choiceLabels" :disabled="busy || !filteredChoices.length" :value="-1" @change="addChoice">＋ 选择已有商品（{{filteredChoices.length}} 项）</picker>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="w.addNew()">＋ 到货的是新商品</button>
        <view v-for="(line,i) in lines" :key="line.key" class="stock-record">
          <view class="stock-title np-heading">第 {{i+1}} 行 · {{line.kind==='new'?'随本单新建商品':line.title}}</view>
          <StockProductFields v-if="line.kind==='new'" :form="line.product" :categories="categories" :disabled="busy"/>
          <input aria-label="本次增加数量（正整数）" class="np-field" v-model="line.qty" type="number" :disabled="busy" placeholder="本次增加数量（正整数）"/>
          <input aria-label="进货单价（元，选填）" class="np-field" v-model="line.cost" type="digit" :disabled="busy" placeholder="进货单价（元，选填）"/>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="w.dropLine(line.key)">移除此行</button>
        </view>
        <text v-if="!lines.length" class="muted np-note">请先添加实际到货的商品。</text>
        <button class="np-action np-primary" :disabled="busy || !lines.length" @click="w.post()">确认入库 · {{lines.length}} 行</button>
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
    <view v-if="detail" class="stock-record">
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
import {ref,computed} from 'vue'
import type {StockWork} from './stock'
import type {Intake} from './stock-form'
import {displayTime} from '../../../../../shared/k2'
import StockProductFields from './StockProductFields.vue'
const props=defineProps<{work:StockWork}>(),emit=defineEmits<{(e:'close'):void}>()
const w=props.work
const {view,busy,error,note,categories,visible,query,enabled,byCategory,editing,editingCategory,
  productForm,categoryForm,choices,draft,activeId,lines,history,detail,adjustment}=w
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
