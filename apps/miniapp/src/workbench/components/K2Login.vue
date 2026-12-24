<template src="../../../../shared/login.html"></template>
<script setup lang="ts">
defineProps<{phase:string,message:string}>()
defineEmits(['login','phone','retry','rebind'])
</script>
