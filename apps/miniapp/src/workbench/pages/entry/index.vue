<template>
  <view class="screen np-widget np-shell fd-staff fd-entry"><K2Login :key="authPrompt" :phase="phase" :message="message" :busy="authBusy || busy" :prompt="authPrompt" :cancel-pending="api.cancelPending.value"
    @login="login" @phone="phone" @retry="boot" @rebind="rebind" @cancel-rebind="api.cancelRebind" @logout="signOut"/>
    <view v-if="phase==='ready' && !context?.staff_context" class="fd-entry-choice"><view class="fd-work-head"><view><text class="fd-eyebrow">顾客身份 · 门店入职或开设</text><text class="fd-big-title">门店身份</text></view></view>
      <view class="fd-seg"><button class="fd-seg-btn" :class="{'fd-on':entryMode==='join'}" :disabled="busy" @click="entryMode='join'">受邀加入</button><button class="fd-seg-btn" :class="{'fd-on':entryMode==='register'}" :disabled="busy" @click="entryMode='register'">开设门店</button></view>
      <view class="fd-card" :class="{'fd-off':entryMode!=='join'}">
      <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-userplus"/></view>加入门店</view>
      <input aria-label="填写入职邀请码" class="np-field" v-model="inviteToken" maxlength="512" placeholder="填写入职邀请码"/>
      <button class="np-action np-primary" :disabled="busy" @click="team.run(team.readInvite)">查看邀请</button>
      <view v-if="preview">{{preview.store_name}} · {{preview.store_address}}<view>本人认证手机号：{{preview.verified_mobile}}</view>
        <input aria-label="填写本人称呼" class="np-field" v-model="inviteName" placeholder="填写本人称呼"/><button class="np-action np-primary" :disabled="busy" @click="team.run(team.join)">确认加入</button></view>
      </view><view class="fd-card" :class="{'fd-off':entryMode!=='register'}">
      <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view>开设门店</view><input aria-label="门店名称" class="np-field" v-model="storeName" placeholder="门店名称"/><input aria-label="门店地址" class="np-field" v-model="storeAddress" placeholder="门店地址"/>
      <button class="np-action np-primary" :disabled="busy" @click="team.run(team.register)">创建门店</button>
      </view></view>
    <text v-if="context?.staff_context">你已有有效门店身份，可从顾客端“我的”进入工作台。</text><text>{{error}}</text>
    <button v-if="phase==='ready'" class="secondary np-action np-secondary np-alert-action" @click="signOut">退出登录</button>
    <button class="secondary np-action np-secondary np-link-row" @click="home"><view class="np-glyph np-i-user" aria-hidden="true"/>返回顾客端</button>
  </view>
</template>
<script setup lang="ts">
import {ref,watch} from 'vue'
import {onLoad,onShow,onUnload} from '@dcloudio/uni-app'
import {miniapp} from '../../../../../shared/k2'
import {management} from '../index/management'
import K2Login from '../../../components/K2Login.vue'
const api=miniapp('customer'),{phase,context,message,authPrompt,authBusy,login,phone,rebind,boot}=api
const entryMode=ref<'join'|'register'>('join')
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
