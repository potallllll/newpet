<template>
  <view class="np-widget">
    <text class="fd-field-label">商品名称</text><input aria-label="商品名称（必填）" class="np-field" v-model="f.name" maxlength="128" placeholder="商品名称（必填）" :disabled="disabled"/>
    <picker class="np-field np-picker" :range="categories" range-key="product_category_name" :value="index" :disabled="disabled" @change="choose">
      分类　{{categories[index]?.product_category_name || '请选择本店分类'}}
    </picker>
    <text class="fd-field-label">单一规格（选填）</text><input aria-label="单一规格，如 500g（选填）" class="np-field" v-model="f.spec" maxlength="128" placeholder="单一规格，如 500g（选填）" :disabled="disabled"/>
    <text class="fd-field-label">售价（元）</text><input aria-label="售价（元，必填）" class="np-field" v-model="f.price" type="digit" placeholder="售价（元，必填）" :disabled="disabled"/>
    <text class="fd-field-label">商品介绍（选填）</text><textarea aria-label="商品介绍（选填）" class="np-field np-area" v-model="f.description" maxlength="2000" placeholder="商品介绍（选填）" :disabled="disabled"/>
    <view class="row np-row"><switch :checked="f.enabled" :disabled="disabled" @change="f.enabled=switchValue($event,f.enabled)"/> 上架</view>
    <view class="row np-row"><switch :checked="f.recommended" :disabled="disabled" @change="f.recommended=switchValue($event,f.recommended)"/> 推荐展示</view>
    <view class="row np-row"><switch :checked="f.feed" :disabled="disabled" @change="f.feed=switchValue($event,f.feed)"/> 可选作寄养加餐</view>
  </view>
</template>
<script setup lang="ts">
import {switchValue} from './input-event'
import {computed} from 'vue'
import type {Category,ProductForm} from './stock-form'
const props=defineProps<{form:ProductForm,categories:Category[],disabled:boolean}>()
const f=computed(()=>props.form)
const index=computed(()=>props.categories.findIndex(c=>c.product_category_id===f.value.category))
function choose(e:{detail:{value:string|number}}){const c=props.categories[Number(e.detail.value)];if(c)f.value.category=c.product_category_id}
</script>
