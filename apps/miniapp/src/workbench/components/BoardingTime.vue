<template>
  <view class="row np-widget np-row fd-clock">
    <text class="fd-field-label">{{label}}（北京时间）</text><view class="fd-clock-grid">
    <picker class="np-field np-picker" mode="date" :value="day" @change="setDay($event.detail.value)">日期　{{day || '请选择'}}</picker>
    <picker class="np-field np-picker" mode="time" :value="minutes" @change="setTime($event.detail.value)">时分　{{minutes || '请选择'}}</picker>
    <picker class="np-field np-picker" :range="seconds" :value="second" @change="setSecond(Number($event.detail.value))">秒　{{seconds[second]}}</picker>
    </view>
  </view>
</template>
<script setup lang="ts">
import {computed} from 'vue'
const props=defineProps<{label:string,modelValue:string}>()
const emit=defineEmits<{(e:'update:modelValue',value:string):void}>()
const day=computed(()=>props.modelValue.slice(0,10)), minutes=computed(()=>props.modelValue.slice(11,16))
const second=computed(()=>Number(props.modelValue.slice(17,19)) || 0)
const seconds=Array.from({length:60},(_,i)=>String(i).padStart(2,'0'))
function setDay(d:string){emit('update:modelValue',d+' '+(minutes.value || '00:00')+':'+seconds[second.value])}
function setTime(t:string){if(!day.value){uni.showToast({title:'请先选日期',icon:'none'});return}emit('update:modelValue',day.value+' '+t+':'+seconds[second.value])}
function setSecond(s:number){if(!day.value || !minutes.value)return;emit('update:modelValue',day.value+' '+minutes.value+':'+seconds[s])}
</script>
