<template>
  <view class="screen np-widget np-shell fd-staff fd-entry"><K2Login :key="authPrompt" :phase="phase" :message="message" :busy="authBusy || busy" :prompt="authPrompt" :cancel-pending="api.cancelPending.value"
    @login="login" @phone="phone" @enter-phone="api.enterPhone" @retry="boot" @rebind="rebind" @cancel-rebind="api.cancelRebind" @logout="signOut"/>
    <view class="fd-navtitle"><button class="fd-back" aria-label="返回顾客端" @click="home"><view class="np-glyph np-i-back" aria-hidden="true"/></button><text>{{context?.staff_context?'门店身份':entryMode==='join'?'加入门店':'开设门店'}}</text></view>
    <view v-if="phase==='ready' && !context?.staff_context" class="fd-entry-choice">
      <view v-if="context?.phone_status==='self_reported'" class="fd-card"><text class="fd-muted">本人手机号尚未核验，仅作联系方式；开设新店或确认有效邀请后，才可取得相应门店身份。</text></view>
      <view class="fd-seg"><button class="fd-seg-btn" :class="{'fd-on':entryMode==='join'}" :disabled="busy" @click="entryMode='join'">受邀加入</button><button class="fd-seg-btn" :class="{'fd-on':entryMode==='register'}" :disabled="busy" @click="entryMode='register'">开设门店</button></view>
      <view :class="{'fd-off':entryMode!=='join'}"><view class="fd-section-line"><text class="fd-section-name">入职邀请</text></view>
        <view class="fd-card" :class="{'fd-off':!!preview}"><text class="fd-field-label">邀请码</text>
          <input aria-label="填写入职邀请码" class="np-field" password v-model="inviteToken" maxlength="512" placeholder="输入门店提供的邀请码"/>
          <button class="fd-card-button" :disabled="busy" @click="team.run(team.readInvite)">查看邀请</button>
        </view>
        <view v-if="preview" class="fd-card fd-invite-review"><view class="fd-between"><text class="fd-service-name">{{preview.store_name}}</text><text class="fd-flag wait">待本人确认</text></view><text class="fd-muted">{{preview.store_address}}</text>
          <view class="fd-facts"><view v-if="preview.staff_display_name" class="fd-between"><text>本人在本店的曾用称呼</text><text>{{preview.staff_display_name}}</text></view><view class="fd-between"><text>加入身份</text><text>店员</text></view>
            <view class="fd-between"><text>{{preview.phone_status==='self_reported'?'本人录入号码（未验证）':'本人认证号码'}}</text><button class="fd-private-phone" aria-label="切换本人号码显示" @click="revealPhone=!revealPhone">{{revealPhone?(preview.verified_mobile ?? preview.contact_mobile ?? ''):masked(preview.verified_mobile ?? preview.contact_mobile ?? '')}}</button></view>
            <view class="fd-between"><text>截止时间</text><text>{{displayTime(preview.staff_invitation_expires_at)}}</text></view></view>
          <button class="fd-private-phone" @click="inviteToken=''">换一个邀请码</button><text class="fd-field-label">本人称呼</text><input aria-label="填写本人称呼" class="np-field" v-model="inviteName" placeholder="填写本人称呼"/>
          <button class="fd-card-button fd-primary" :disabled="busy" @click="team.run(team.join)">确认加入</button>
        </view>
        <view class="fd-card"><text class="fd-section-name">当前情况</text><text class="fd-muted">查看邀请不会成为店员。请先核对门店和本人号码，再确认加入。</text></view>
      </view>
      <view :class="{'fd-off':entryMode!=='register'}"><view class="fd-section-line"><text class="fd-section-name">开设新店</text></view><view class="fd-card">
        <text class="fd-field-label">门店名称</text><input aria-label="门店名称" class="np-field" v-model="storeName" placeholder="填写真实门店名称"/>
        <text class="fd-field-label">经营地址</text><input aria-label="门店地址" class="np-field" v-model="storeAddress" placeholder="填写门店实际经营地址"/>
        <button class="fd-card-button fd-primary" :disabled="busy" @click="team.run(team.register)">创建门店</button></view>
        <view class="fd-card"><text class="fd-section-name">提交前核对</text><text class="fd-muted">请核对门店名称、地址与当前账号。加入已有门店应使用门店员工邀请。</text></view>
      </view>
    </view>
    <view v-if="context?.staff_context" class="fd-card fd-entry-status"><text class="fd-service-name">已有有效门店身份</text><text class="fd-muted">返回顾客端，从“我的”进入门店工作台。</text></view><text v-if="error" class="fd-notice fd-error" role="alert">{{error}}</text>
    <button v-if="phase==='ready'" class="secondary np-action np-secondary np-alert-action" @click="signOut">退出登录</button>
  </view>
</template>
<script setup lang="ts">
import {ref,watch} from 'vue'
import {onLoad,onShow,onUnload} from '@dcloudio/uni-app'
import {miniapp,displayTime} from '../../../../../shared/k2'
import {management} from '../index/management'
import K2Login from '../../../components/K2Login.vue'
const api=miniapp('customer'),{phase,context,message,authPrompt,authBusy,login,phone,rebind,boot}=api
const entryMode=ref<'join'|'register'>('join')
const revealPhone=ref(false)
function masked(s:string){const cn=/^(\+86)?(1\d{10})$/.exec(s.trim());return cn?(cn[1]?'+86 ':'')+cn[2].slice(0,3)+' **** '+cn[2].slice(-4):s.length>=7?'**** '+s.slice(-4):'未提供'}
const team=management(api),{inviteToken,inviteName,storeName,storeAddress,preview,busy,error}=team
watch([()=>context.value?.platform_user_id,()=>preview.value,entryMode],()=>{revealPhone.value=false},{flush:'sync'})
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
