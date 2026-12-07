<template src="../../../shared/message-center.html"></template>
<script setup lang="ts">
import {watch} from 'vue'
import type {Inbox} from '../../../shared/messages'
import {displayTime} from '../../../shared/k2'
const props=defineProps<{inbox:Inbox}>()
const w=props.inbox
const {rows,opened,unread,priority,busy,error,next,loaded,visible,unreadCount}=w
watch(w.scope,()=>w.count(),{immediate:true})
const priorities=['','important','normal'] as const,priorityNames=['全部级别','重要通知','普通通知']
async function confirmAll(){if((await uni.showModal({title:'将当前可见范围内的未读消息标为已读？'})).confirm)await w.markAll()}
</script>
