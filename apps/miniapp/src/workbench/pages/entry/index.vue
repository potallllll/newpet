<template>
  <view class="screen"><K2Login :key="authPrompt" :phase="phase" :message="message" :busy="authBusy || busy" :prompt="authPrompt" :cancel-pending="api.cancelPending.value"
    @login="login" @phone="phone" @retry="boot" @rebind="rebind" @cancel-rebind="api.cancelRebind" @logout="signOut"/>
    <view v-if="phase==='ready' && !context?.staff_context" class="card">
      <view class="heading">加入门店</view>
      <input v-model="inviteToken" maxlength="512" placeholder="填写入职邀请码"/>
      <button :disabled="busy" @click="team.run(team.readInvite)">查看邀请</button>
      <view v-if="preview">{{preview.store_name}} · {{preview.store_address}}<view>本人认证手机号：{{preview.verified_mobile}}</view>
        <input v-model="inviteName" placeholder="填写本人称呼"/><button :disabled="busy" @click="team.run(team.join)">确认加入</button></view>
      <view class="heading">开设门店</view><input v-model="storeName" placeholder="门店名称"/><input v-model="storeAddress" placeholder="门店地址"/>
      <button :disabled="busy" @click="team.run(team.register)">创建门店</button>
    </view>
    <text v-if="context?.staff_context">你已有有效门店身份，可从顾客端“我的”进入工作台。</text><text>{{error}}</text>
    <button v-if="phase==='ready'" class="secondary" @click="signOut">退出登录</button>
    <button class="secondary" @click="home">返回顾客端</button>
  </view>
</template>
<script setup lang="ts">
import {watch} from 'vue'
import {onLoad,onShow,onUnload} from '@dcloudio/uni-app'
import {miniapp} from '../../../../../shared/k2'
import {management} from '../index/management'
import K2Login from '../../../components/K2Login.vue'
const api=miniapp('customer'),{phase,context,message,authPrompt,authBusy,login,phone,rebind,boot}=api
const team=management(api),{inviteToken,inviteName,storeName,storeAddress,preview,busy,error}=team
// Preserve the non-authorizing invitation target across revalidation, but
// never carry private enrollment or store-registration drafts into another login.
watch(phase,p=>{
  if(p==='login'){
    const target=inviteToken.value
    team.reset();inviteToken.value=target
  }
},{flush:'sync'})
async function signOut(){await team.run(async()=>{await api.logout();team.reset();home()})}
function home(){uni.reLaunch({url:'/pages/index/index'})}
onLoad(opts=>{if(/^[A-Za-z0-9_-]{43}$/.test(opts?.invite_token||''))inviteToken.value=opts!.invite_token!})
onShow(()=>boot())
onUnload(()=>{api.detach();team.reset()})
</script>
<style src="../../../../../shared/k2.css"></style>
