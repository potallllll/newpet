<template src="../../../shared/login.html"></template>
<script setup lang="ts">
import {ref,watch} from 'vue'
const mobile=ref('')
const props=defineProps<{phase:string,message:string,busy:boolean,prompt:number,cancelPending:boolean,compact?:boolean}>()
const emit=defineEmits(['login','phone','retry','rebind','cancel-rebind','logout','account','enter-phone'])
// Native mp-weixin may reuse this component when the parent key changes.
let draftPrompt=props.prompt
watch(()=>props.prompt,prompt=>{mobile.value='';draftPrompt=prompt},{flush:'sync'})
// The native input and button carry the generation of the rendered form.
// Never relabel an old input or tap with the new account's current prompt.
function renderedPrompt(event:Event):number|undefined{
  const raw=(event.currentTarget as {dataset?:{prompt?:unknown}}|null)?.dataset?.prompt
  if(typeof raw==='number' && Number.isSafeInteger(raw))return raw
  if(typeof raw==='string' && /^(0|[1-9][0-9]*)$/.test(raw) && Number.isSafeInteger(Number(raw)))return Number(raw)
}
function editMobile(event:Event){
  const prompt=renderedPrompt(event)
  if(props.busy || props.phase!=='phone' || prompt!==props.prompt)return
  const value=(event as CustomEvent<{value?:unknown}>).detail?.value ?? (event.target as HTMLInputElement|null)?.value
  if(typeof value!=='string')return
  draftPrompt=prompt;mobile.value=value
}
function submitMobile(event:Event){
  const prompt=renderedPrompt(event)
  if(!props.busy && props.phase==='phone' && prompt===props.prompt && prompt===draftPrompt)emit('enter-phone',mobile.value,prompt)
}
// The asynchronous provider callback must retain its original generation.
const initialPrompt=props.prompt
function nativePhone(event:{detail?:{code?:string,errMsg?:string}}){
  emit('phone',event.detail?.code,event.detail?.errMsg,initialPrompt)
}
</script>
<style src="../../../shared/k2.css"></style>
