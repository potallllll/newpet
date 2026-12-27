<template>
  <view class="shop-panel np-widget fd-shop">
    <view class="fd-navtitle"><button class="secondary np-action np-secondary fd-back" :class="{'fd-off':view!=='catalog'}" aria-label="返回门店" @click="emit('close')"><view class="np-glyph np-i-back"/><text class="fd-sr">返回门店</text></button><button v-if="view!=='catalog'" class="fd-back" :disabled="busy" aria-label="返回上一层" @click="backProduct"><view class="np-glyph np-i-back"/></button><text>{{reviewing?'核对购买需求':view==='catalog'?'本店商品':view==='product'?'商品详情':view==='cart'?'购物车':view==='orders'?'我的商品订单':'购买需求详情'}}</text><button class="secondary np-action np-secondary fd-shop-orders" :class="{'fd-off':view!=='catalog'}" :disabled="saving || !signedIn" @click="w.showOrders()">我的商品订单</button></view>
    <text v-if="!signedIn" class="shop-muted np-note">可直接浏览。登录并验证手机号后可加购、提交需求和查看原单。</text>
    <text v-if="loading" class="shop-muted np-loading np-note">正在读取，请稍候…</text>
    <text v-if="saving" class="shop-muted np-loading np-note">正在提交，请勿重复操作…</text>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text>
    <text v-if="notice" class="shop-result np-success">{{notice}}</text>
    <view v-if="pending && signedIn">
      <text class="shop-muted np-note">上一次提交结果还未确认。请核实原请求，不要重复下单。</text>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.retrySubmission()">核实上次提交</button>
    </view>

    <view v-if="pendingAdd && signedIn">
      <text class="shop-muted np-note">上一次加购结果未确认。</text>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.retryAdd()">核实上次加购</button>
    </view>
    <template v-if="view==='catalog'">
      <view class="fd-card fd-searchcard"><text class="fd-field-label">商品搜索</text>
      <input aria-label="搜索本店商品" class="np-field" v-model="query" maxlength="128" placeholder="搜索本店商品" @confirm="w.showProducts()"/>
      <view class="shop-actions">
        <button class="secondary np-action np-secondary" :disabled="saving" @click="w.showProducts()">搜索／刷新</button>
        <button class="secondary np-action np-secondary" :disabled="saving" @click="toggleRecommended">{{recommended?'显示全部':'只看本店推荐'}}</button>
      </view>
      </view>
      <button v-if="category" class="secondary np-action np-secondary" :disabled="saving" @click="w.clearCategory()">取消「{{categoryTitle}}」同分类筛选</button>
      <view class="fd-card fd-shop-list" :class="{'fd-off':!catalog.length}"><view v-for="p in catalog" :key="p.product_id" class="shop-row fd-merch">
        <view class="fd-merch-thumb" aria-hidden="true"><image v-if="mediaURLs[p.product_id]" :key="mediaURLs[p.product_id]" :src="mediaURLs[p.product_id]" :data-source="mediaURLs[p.product_id]" mode="aspectFill" @error="dropFailed(p.product_id,$event)"/><view v-else class="np-glyph np-i-bag"/></view>
        <view class="fd-grow"><view class="fd-between"><text class="fd-menu-name">{{p.product_name}}</text><text class="fd-price">¥{{p.sale_price}}</text></view>
        <text class="fd-muted">{{p.sku_spec_values?.label||'单品'}} · {{availability(p.inventory_status)}}</text><text v-if="p.is_recommended" class="fd-flag hint">本店推荐</text></view>
        <button class="secondary np-action np-secondary np-inline fd-icon-open" size="mini" aria-label="商品详情" @click="w.openProduct(p.product_id)"><view class="np-glyph np-i-right"/><text class="fd-sr">商品详情</text></button>
      </view></view>
      <text v-if="loaded && !catalog.length" class="shop-muted np-note">没有匹配的在售商品。</text>
    </template>

    <template v-if="view==='product' && product">
      <view class="fd-card fd-product-hero" :class="{'fd-off':reviewing}"><view class="fd-product-image"><image v-if="mediaURLs[product.product_id]" :key="mediaURLs[product.product_id]" :src="mediaURLs[product.product_id]" :data-source="mediaURLs[product.product_id]" mode="aspectFit" @error="dropFailed(product.product_id,$event)"/><view v-else class="fd-image-empty"><view class="np-glyph np-i-bag"/><text>暂无可用商品图片</text></view></view>
        <view class="fd-between"><text class="fd-detail-title">{{product.product_name}}</text><text class="fd-price">¥{{product.sale_price}}</text></view>
        <text class="fd-muted">{{availability(product.inventory_status)}}{{product.sku_spec_values?' · '+product.sku_spec_values.label:''}}</text>
        <view v-if="product.product_description" class="shop-description">{{product.product_description}}</view></view>
      <button class="secondary np-action np-secondary" :class="{'fd-off':reviewing}" :disabled="saving" @click="w.sameCategory()">浏览同分类商品</button>
      <template v-if="signedIn && product.inventory_status==='available'">
        <view class="fd-card" :class="{'fd-off':reviewing}"><text class="fd-field-label">购买数量</text>
        <input aria-label="数量（正整数）" class="np-field" v-model="quantity" type="number" :disabled="busy" placeholder="数量（正整数）"/>
        <button class="secondary np-action np-secondary" :disabled="busy || !!pendingAdd" @click="w.addToCart(product.sku_id,quantity)">加入购物车</button>
        <textarea aria-label="购买需求备注（选填）" class="np-field np-area" v-model="directNote" maxlength="500" :disabled="busy" placeholder="购买需求备注（选填）"/>
        <button class="fd-card-button fd-primary" :disabled="busy || !!pending" @click="beginReview('direct')">核对购买需求</button></view>
        <view v-if="reviewing==='direct'" class="fd-card fd-review"><text class="fd-menu-name">{{product.product_name}}</text><text class="fd-muted">请求数量 {{quantity}} · 商品现价 ¥{{product.sale_price}}</text><text v-if="directNote" class="fd-note">{{directNote}}</text><text class="fd-note">仅向本店提交需求，门店确认商品及数量后处理；这里不付款。</text></view>
        <button class="np-action np-primary" :class="{'fd-off':reviewing!=='direct'}" :disabled="busy || !!pending" @click="w.submitDirect()">直接提交购买需求</button>
      </template>
      <text class="shop-muted np-note">不在线收款，商品及数量由门店确认。</text>
    </template>

    <template v-if="view==='cart' && cart">
      <view class="fd-card" :class="{'fd-off':reviewing}">
      <view class="shop-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view>本店购物车</view>
      <view v-for="row in lines" :key="row.sku_id" class="shop-row">
        <view>{{w.bySku(row.sku_id)?.product_name || '暂不可用商品'}}</view>
        <view v-if="w.bySku(row.sku_id)?.sku_spec_values">{{w.bySku(row.sku_id)?.sku_spec_values?.label}}</view>
        <view v-if="w.bySku(row.sku_id)">¥{{w.bySku(row.sku_id)?.sale_price}} · {{availability(w.bySku(row.sku_id)?.inventory_status)}}</view>
        <input aria-label="购买数量" class="np-field" v-model="row.quantity" :disabled="busy" placeholder="购买数量" type="number"/>
        <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.drop(row.sku_id)">移除</button>
      </view>
      <text v-if="!lines.length" class="shop-muted np-note">购物车暂时没有商品。</text>
      <textarea aria-label="向门店补充说明（选填）" class="np-field np-area" v-model="cartNote" maxlength="500" :disabled="busy" placeholder="向门店补充说明（选填）"/>
      <button class="secondary np-action np-secondary" :disabled="busy || !!pendingAdd" @click="w.saveCart()">保存购物车</button>
      <button class="fd-card-button fd-primary" :disabled="busy || !!pending || !lines.length" @click="beginReview('cart')">核对购物车需求</button></view>
      <view v-if="reviewing==='cart'" class="fd-card fd-review"><text class="fd-menu-name">本店购买清单</text><view class="fd-between fd-itemfact" v-for="item in lines" :key="item.sku_id"><view class="fd-grow"><text>{{w.bySku(item.sku_id)?.product_name || '暂不可用商品'}}</text><text class="fd-muted">数量 {{item.quantity}}</text></view><text class="fd-price">{{w.bySku(item.sku_id)?'¥'+w.bySku(item.sku_id)?.sale_price:'门店核实'}}</text></view><text v-if="cartNote" class="fd-note">{{cartNote}}</text><text class="fd-note">请核对本店商品和数量，无线上付款。</text></view>
      <button class="np-action np-primary" :class="{'fd-off':reviewing!=='cart'}" :disabled="busy || !lines.length || !!pending || !!pendingAdd" @click="w.submitCart()">提交购买需求</button>
      <text class="shop-muted np-note">同一次提交形成一张原单，不扣库存或付款。</text>
    </template>

    <template v-if="view==='orders'">
      <view class="shop-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-receipt"/></view>我的商品订单</view>
      <button v-for="row in orders" :key="row.order_id" class="secondary np-action np-secondary" @click="w.openOrder(row.order_id)">
        {{displayTime(row.created_at)}} · {{productStatus[row.customer_visible_status]}}
        <view>原单 {{row.order_id}} · {{productPayment[row.payment_status]}}</view>
      </button>
      <text v-if="loaded && !orders.length" class="shop-muted np-empty np-note">本店暂无商品订单。</text>
    </template>

    <template v-if="view==='order' && order">
      <view class="shop-title np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-receipt"/></view>商品原单 {{order.order.order_id}} · {{productStatus[order.order.customer_visible_status]}}</view>
      <view v-for="row in order.items" :key="row.order_item_id" class="shop-row">
        <view>{{row.item_name}} · 原申请 {{row.requested_quantity}}</view>
        <view v-if="row.confirmed_quantity!==null">门店确认 {{row.confirmed_quantity}}{{row.confirmed_quantity===0?'（已移除）':''}}</view>
      </view>
      <view>{{productPayment[order.order.payment_status]}}</view>
      <view>最终应收 {{order.order.final_receivable_amount===null?'待确认':'¥'+order.order.final_receivable_amount}} · 已登记实收 ¥{{order.order.paid_amount}}</view>
      <view v-if="order.order.refund_amount!=='0.00'">已确认退款 ¥{{order.order.refund_amount}}</view>
      <view v-for="s in order.settlements" :key="s.settlement_id" class="shop-row">
        原结算单 {{s.settlement_id}} · {{productPayment[s.payment_status]}}
        <view v-if="s.settled_at">记账时间 {{displayTime(s.settled_at)}}</view>
      </view>
      <text v-if="order.order.customer_visible_status==='completed'" class="shop-muted np-note">交易已完成不代表已经领走商品。</text>
      <button class="secondary np-action np-secondary" @click="w.openOrder(order.order.order_id)">刷新原单</button>
    </template>
    <text v-if="reviewError" role="alert" class="np-feedback">{{reviewError}}</text><view class="fd-shop-nav" :class="{'fd-off':reviewing}">
      <button class="secondary np-action np-secondary" :class="{'fd-off':view==='catalog'}" :disabled="saving" @click="w.showProducts()">商品列表</button>
      <button class="secondary np-action np-secondary" :disabled="saving || !signedIn" @click="w.showCart()">购物车{{cartSize ? '（'+cartSize+' 种）' : ''}}</button>

    </view>
  </view>
</template>

<script setup lang="ts">
import {ref,watch} from 'vue'
import type {CustomerProducts} from './products'
import {productStatus,productPayment,integer} from '../../../../shared/product-sales'
import {displayTime} from '../../../../shared/k2'
const props=defineProps<{work:CustomerProducts}>(),emit=defineEmits<{(e:'close'):void}>()
const w=props.work
const {view,loading,saving,busy,error,notice,catalog,product,query,category,categoryTitle,recommended,loaded,
  cart,cartSize,lines,cartNote,quantity,directNote,orders,order,signedIn,pending,pendingAdd,mediaURLs}=w
const reviewing=ref<''|'cart'|'direct'>(''),reviewError=ref('')
watch([view,signedIn,()=>cart.value?.cart_id,()=>product.value?.product_id],()=>{reviewing.value='';reviewError.value=''})
function beginReview(from:'cart'|'direct'){
 if(busy.value||pending.value||pendingAdd.value||!signedIn.value)return
 reviewError.value=''
 try{if(from==='cart'){if(!lines.value.length)throw Error('购物车暂时没有商品。');for(const row of lines.value)integer(row.quantity)}else if(product.value?.inventory_status==='available')integer(quantity.value);else return
  reviewing.value=from
  if(typeof uni.pageScrollTo==='function')uni.pageScrollTo({scrollTop:0,duration:0,fail:()=>{}})
 }catch{reviewError.value='请先核对商品和购买数量。'}
}
function backProduct(){if(reviewing.value){reviewing.value='';reviewError.value='';return}if(view.value==='order')return w.showOrders();return w.showProducts()}
const availability=(status?:'out_of_stock'|'available')=>status==='available'?'有货':'暂时无货'
function dropFailed(id:string,event:Event){const el=event.currentTarget as {dataset?:{source?:string}}|null;w.dropMedia(id,el?.dataset?.source)}
function toggleRecommended(){recommended.value=!recommended.value;return w.showProducts()}
</script>

<style scoped>
.shop-title{font-size:32rpx;font-weight:600;margin:16rpx 0}.shop-row{padding:16rpx 0;border-bottom:1rpx solid var(--np-color-border-subtle)}
.shop-row .secondary{display:block;margin:10rpx 0 2rpx}.shop-result,.shop-muted{display:block;margin:12rpx 0;color:var(--np-color-text-secondary)}
.shop-description{white-space:pre-wrap;overflow-wrap:anywhere}.shop-actions{display:flex;flex-wrap:wrap;gap:8rpx}
.shop-actions .secondary{margin:6rpx 0;flex:1 0 40%;font-size:28rpx}
</style>
