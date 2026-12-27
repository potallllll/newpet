<template src="../../../shared/login.html"></template>
<script setup lang="ts">
const props=defineProps<{phase:string,message:string,busy:boolean,prompt:number,cancelPending:boolean,compact?:boolean}>()
const emit=defineEmits(['login','phone','retry','rebind','cancel-rebind','logout','account'])
// The keyed component captures the session's prompt generation. A late native
// event from the component that belonged to a spent credential cannot act on
// the current account, even if the next account also needs a phone binding.
const initialPrompt=props.prompt
function nativePhone(event:{detail?:{code?:string,errMsg?:string}}){
  emit('phone',event.detail?.code,event.detail?.errMsg,initialPrompt)
}
</script>
<style src="../../../shared/k2.css"></style>
