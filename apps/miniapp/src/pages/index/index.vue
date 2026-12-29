<template>
  <view v-if="resumeGate" class="screen newpet-customer-surface np-widget np-shell">
    <text>{{resumeGate==='checking'?'正在核验当前身份…':'暂时无法核实身份，草稿尚未提交。'}}</text>
    <button class="np-action np-primary" v-if="resumeGate==='retry'" @click="resumeVisible">重新核验</button>
  </view>
  <view v-if="!resumeGate && storeChooser" class="screen np-shell np-widget fd-customer fd-store-chooser" :class="{'fd-reduce-motion':reducedMotion}">
    <view class="fd-navtitle"><button v-if="!storeBarrier" class="fd-back" aria-label="返回原页面" :disabled="storeSelecting" @click="closeStoreChooser"><view class="np-glyph np-i-back"/></button><text>{{storeBarrier?'选择可用门店':'切换门店'}}</text></view>
    <view v-if="storeBarrier" class="fd-notice fd-neutral"><text class="fd-menu-name">{{storeBarrier==='target'?'目标门店不可用':'最近选择的门店已不可用'}}</text><text class="fd-muted">未将原业务改到其他门店。请重新选择可用门店。</text></view>
    <text class="fd-section-name">可选门店</text>
    <view v-if="storeListBusy" class="fd-muted" aria-live="polite">正在核对可用门店…</view>
    <view v-else-if="storeListError" class="fd-notice" aria-live="polite"><text>{{storeListError}}</text><button class="fd-card-button" @click="openStoreChooser">重新读取门店</button></view>
    <view v-else-if="stores.length" class="fd-card fd-list"><button v-for="s in stores" :key="s.store_id" class="fd-menurow fd-store-option" :aria-label="'选择门店：'+s.store_name" :disabled="storeSelecting" @click="pickListedStore(s.store_id)">
      <view class="np-glyph np-i-shop" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">{{s.store_name}}</text><text class="fd-muted">{{s.store_address}}</text></view><text class="fd-flag yes" v-if="shop?.store_id===s.store_id">当前门店</text><view class="np-glyph np-i-right fd-chevron" aria-hidden="true"/>
    </button></view>
    <text v-else class="np-empty">当前暂无可选门店。不展示任何门店私有资料。</text>
    <text v-if="storeSelecting" class="fd-muted" aria-live="polite">正在切换并重新核对本店资料…</text>
    <view class="fd-notice fd-neutral">切店后只看所选门店的预约、服务、订单和资产。个人宠物不会因此转给其他门店。</view>
  </view>
  <view v-show="!resumeGate" class="screen newpet-customer-surface np-widget np-shell fd-customer" :class="{'fd-off':storeChooser,'fd-me-page':activeTab==='me','fd-book-page':activeTab==='book','fd-auth-page':activeTab==='me' && phase!=='ready','fd-reduce-motion':reducedMotion}">
    <view class="np-storebar fd-head" :class="{'fd-off':productPanel || activeTab==='home' && homePane!=='overview' || activeTab==='book' && bookingPane!=='form'}">
      <view class="np-store-head">
        <view class="np-store-selector">
          <text class="np-overline fd-eyebrow">{{ activeTab==='book'?'预约门店':(shop?.store_address || '当前门店') }}</text>
          <view class="np-heading-actions" :class="{'fd-book-heading-group':activeTab==='book'}">
          <picker class="np-store-pick" :aria-label="shop?.store_name?'选择门店，当前：'+shop.store_name:'选择预约门店'" :range="stores" range-key="store_name" @change="chooseStore">
            <view class="np-store-line fd-storeline"><text class="np-store-name">{{shop?.store_name || '选择门店'}}</text><view class="np-glyph np-i-down" aria-hidden="true"/></view>
          </picker>
          <button class="fd-subtle fd-store-chooser-button" aria-label="切换门店" @click="openStoreChooser">切换门店</button>
          </view>
        </view>
        <button v-if="activeTab==='book'" class="fd-subtle" @click="openMyAppointments">我的预约</button>
        <button v-if="activeTab==='home'" class="secondary np-inbox np-action np-secondary" aria-label="消息" @click="openInbox"><view class="np-glyph np-i-bell" aria-hidden="true"/><text class="fd-bell-count" v-if="inbox.unreadCount.value">{{inbox.unreadCount.value>99?'99+':inbox.unreadCount.value}}</text></button>
      </view>
    </view>
    <view v-if="activeTab==='home' && !productPanel && homePane==='overview' && catalogReady && !shop && !storeBarrier" class="fd-card fd-nearby">
      <text class="fd-section-name">附近门店</text>
      <text class="fd-muted" aria-live="polite">{{geoNotice || (geoBusy?'正在匹配附近门店…':!stores.length?'暂无可用门店。':!geoPinsAvailable?'暂无已核验位置的门店，可手动选店。':'授权后仅在本机用一次当前位置，自动选择 5 公里内最近门店；不上传或保存你的位置。')}}</text>
      <view class="fd-nearby-actions"><button v-if="geoPinsAvailable" class="fd-card-button" :disabled="geoBusy" @click="findNearby(true)">使用当前位置选店</button><button class="fd-subtle" @click="openStoreChooser">手动选择门店</button></view>
    </view>
    <text v-if="shop && geoNotice && activeTab==='home' && !productPanel && homePane==='overview'" class="fd-muted" aria-live="polite">{{geoNotice}}</text>
    <view v-if="activeTab==='home' && !productPanel && phase!=='ready'" class="fd-section-label"><text>当前服务</text></view>
    <view v-if="activeTab==='me' && phase!=='ready'" class="fd-navtitle"><button class="fd-back" aria-label="返回公开首页" :disabled="busy || authBusy" @click="selectTab('home')"><view class="np-glyph np-i-back"/></button><text>{{phase==='phone'||phase==='rebind'?'账号与设置':'登录'}}</text></view>
    <K2Login :key="authPrompt" :phase="phase" :message="message" :busy="authBusy || busy" :prompt="authPrompt" :cancel-pending="api.cancelPending.value"
      :compact="activeTab==='home'" @login="login" @phone="phone" @enter-phone="enterPhone" @retry="refresh" @rebind="rebind"
      @cancel-rebind="api.cancelRebind" @logout="signOut" @account="openAccount"/>
    <template v-if="phase==='ready'">
      <view v-show="activeTab==='me'" class="fd-my-screens">
      <button class="fd-account-head fd-card fd-account-entry" :class="{'fd-off':minePane!=='overview'}" aria-label="账号与设置" @click="openAccount">
        <view class="fd-initial" aria-hidden="true"><view class="np-glyph np-i-user"/></view><view class="fd-grow"><text class="fd-profile-name">我的账号</text><text class="fd-muted">{{context?.staff_context?'顾客身份 · 可切换至门店工作台':context?.phone_status==='self_reported'?'顾客身份 · 手机号未验证':'顾客身份 · 已绑定手机号'}}</text></view><view class="np-glyph np-i-right fd-chevron" aria-hidden="true"/>
      </button>
      <view class="fd-navtitle" v-if="minePane!=='overview'"><button aria-label="返回上一级" class="fd-back" :class="{'fd-off':minePane==='pets'&&adding}" @click="returnMine"><view class="np-glyph np-i-back"/></button><text>{{minePane==='pets'?(adding?(editing?'编辑个人档案':'添加宠物'):petProfile?'宠物档案':'我的宠物'):minePane==='inbox'&&inbox.opened.value?'消息详情':mineLabels[minePane]}}</text></view>
      <view v-if="minePane==='account'" class="fd-account-settings fd-card fd-list">
        <view class="fd-account-fact"><view class="np-glyph np-i-user" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">微信账号</text><text class="fd-muted">已登录</text></view></view>
        <view class="fd-account-fact"><view class="np-glyph np-i-shield" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">手机号</text><text class="fd-muted">{{context?.phone_status==='self_reported'?'已录入 · 未验证':'已绑定 · 不显示号码'}}</text></view></view>
        <K2Login v-if="context?.phone_status==='self_reported'" :key="'verify:'+authPrompt" phase="verify-entered" :message="message" :busy="authBusy || busy" :prompt="authPrompt" :cancel-pending="false" @phone="api.verifyEntered"/>
        <view class="fd-account-fact"><view class="np-glyph np-i-clock" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">减少动态效果</text><text class="fd-muted">{{reducedMotion?'已开启 · 本机此账号':'跟随设备（若支持）'}}</text></view><switch class="fd-motion-switch" aria-label="减少动态效果" :checked="reducedMotion" @change="setReducedMotion"/></view>
        <text v-if="motionNotice" class="fd-muted" aria-live="polite">{{motionNotice}}</text>
      </view>
      <view v-if="minePane==='petHistory' && petProfile" class="fd-pet-history">
        <view v-if="petRecords.rows.value.length" class="fd-card fd-list">
          <button v-for="r in petRecords.rows.value" :key="r.kind+':'+r.id" class="fd-menurow fd-pet-history-row" :disabled="petOpening" @click="openPetRecord(r)">
            <view class="np-glyph" :class="r.kind==='boarding'?'np-i-bed':'np-i-bath'" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">{{petProfile.pet_name}} · {{r.title}}</text><text class="fd-muted">{{r.kind==='boarding'?'实际入住':'原单日期'}} {{localClock(r.at).slice(0,10)}} · {{r.status}}</text></view><view class="np-glyph np-i-right fd-chevron" aria-hidden="true"/>
          </button>
        </view>
        <text v-if="petRecords.busy.value || petOpening" class="fd-muted" aria-live="polite">正在核对本店记录…</text>
        <view v-else-if="petRecords.error.value || petOpenError" class="fd-notice"><text aria-live="polite">{{petRecords.error.value || petOpenError}}</text><button class="fd-card-button" @click="reloadPetHistory">重新读取记录</button></view>
        <text v-else-if="petRecords.loaded.value && !petRecords.rows.value.length" class="np-empty">{{petRecords.more.value?'当前已读原单无此宠物记录，可继续读取。':'这只宠物在本店暂无服务记录。'}}</text>
        <button v-if="petRecords.more.value" class="fd-card-button" :disabled="petRecords.busy.value || petOpening" @click="petRecords.load(true)">继续读取记录</button>
        <text v-if="petRecords.rows.value.length" class="fd-muted">仅本人本店记录；服务是否已完成以当次记录为准。</text>
      </view>
      <view :class="{'fd-off':minePane!=='inbox'}"><MessageCenter :inbox="inbox"/></view>
      <view :class="{'fd-off':minePane!=='coupons'}"><CustomerCoupons v-if="shop && context" :key="context.platform_user_id+':'+shop.store_id" :api="api" :store="shop.store_id" :active="minePane==='coupons'"/></view>
      <view :class="{'fd-off':minePane!=='overview' && minePane!=='wallet' && minePane!=='ledger'}"><CustomerWallet v-if="shop && context" :key="context.platform_user_id+':'+shop.store_id" :api="api" :store="shop.store_id" @order="walletOrder" :summary-only="minePane==='overview'" @open-wallet="minePane='wallet'" :ledger-only="minePane==='ledger'" @open-ledger="minePane='ledger'" @open-coupons="couponReturn='wallet';minePane='coupons'"/></view>
      <view v-if="minePane==='overview'" class="fd-list fd-card"><button class="fd-menurow" :aria-label="entry.title" v-for="entry in myEntries" :key="entry.id" @click="openMineSection(entry.id)"><view :class="'np-glyph np-i-'+entry.icon" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">{{entry.title}}</text><text v-if="entry.id==='pets' && petReadState==='ready'" class="fd-muted">{{pets.length}} 只</text></view><text v-if="entry.id==='inbox' && inbox.unreadCount.value" class="fd-flag wait">{{inbox.unreadCount.value}} 条未读</text><view class="np-glyph np-i-right fd-chevron"/></button></view>
      <view class="card np-identity-card np-card fd-card fd-identity-switch" :class="{'fd-off':minePane!=='overview'}">

        <button v-if="context?.staff_context" class="secondary np-link-row np-action np-secondary" :disabled="busy || authBusy || switchingWorkbench" @click="enterWorkbench"><view class="np-glyph np-i-brief" aria-hidden="true"/>{{switchingWorkbench?'正在切换至门店工作台…':busy || authBusy?'正在核对当前身份与资料…':'进入门店工作台'}}</button>
        <view v-else-if="context?.phone_status==='self_reported'" class="fd-muted">加入或开设门店前须先核验手机号。</view>
        <button v-else class="secondary np-link-row np-action np-secondary" @click="onboarding()"><view class="np-glyph np-i-userplus" aria-hidden="true"/>加入或开设门店</button>
      </view>
      <view class="fd-pets-surface" :class="{'fd-off':minePane!=='pets'}">
        <view class="fd-pet-list-shell" :class="{'fd-off':adding, 'fd-card fd-list':!petProfile}">
          <view v-for="pet in pets" :key="pet.pet_id" class="fd-owned-pet">
            <button class="fd-pet-record fd-entire-pet" :class="{'fd-off':!!petProfile}" :aria-label="'查看宠物档案：'+pet.pet_name" @click="openPetProfile(pet)"><view class="fd-initial"><image v-if="avatarURLs[pet.pet_id]" :key="avatarURLs[pet.pet_id]" :src="avatarURLs[pet.pet_id]" :data-source="avatarURLs[pet.pet_id]" mode="aspectFill" @error="dropPetFrame(pet.pet_id,$event)"/><text v-else>{{pet.pet_name.slice(0,1)}}</text></view><view class="fd-grow"><text class="fd-menu-name">{{pet.pet_name}}</text><text class="fd-muted">{{petListFacts(pet)}}</text></view><view class="np-glyph np-i-right fd-chevron" aria-hidden="true"/></button>
            <view class="fd-pet-panels" :class="{'fd-off':petProfile?.pet_id!==pet.pet_id}">
              <view class="fd-card fd-personal-profile"><view class="fd-pet-record"><view class="fd-initial fd-profile-thumb"><image v-if="petProfile?.pet_id===pet.pet_id && avatarURLs[pet.pet_id]" :key="avatarURLs[pet.pet_id]" :src="avatarURLs[pet.pet_id]" :data-source="avatarURLs[pet.pet_id]" mode="aspectFill" @error="dropPetFrame(pet.pet_id,$event)"/><text v-else>{{pet.pet_name.slice(0,1)}}</text></view><view class="fd-grow"><text class="fd-service-name">{{pet.pet_name}}</text><text class="fd-muted">{{speciesName[pet.pet_type]}} · {{pet.pet_breed || '未填写品种'}}</text></view></view>
                <view class="fd-facts"><view class="fd-between"><text>性别</text><text>{{pet.pet_sex || '未填写'}}</text></view><view class="fd-between"><text>年龄</text><text>{{petAge(pet.pet_birth_date) || '未提供有效生日'}}</text></view><view v-if="pet.pet_birth_date" class="fd-between"><text>出生日期</text><text>{{pet.pet_birth_date}}</text></view></view>
              </view>
              <view class="fd-card fd-list fd-profile-menu">
                <button class="secondary np-action np-secondary np-inline fd-menurow" size="mini" @click="editPet(pet)"><view class="np-glyph np-i-user"/><view class="fd-grow"><text class="fd-menu-name">编辑个人档案</text><text class="fd-muted">本人可维护的基本资料</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
                <view class="fd-pet-info-row"><view class="np-glyph np-i-bath"/><view class="fd-grow"><text class="fd-menu-name">护理档案</text><text class="fd-muted">长期护理档案尚未开放</text></view></view>
                <button class="fd-menurow" @click="openMineSection('boarding')"><view class="np-glyph np-i-bed"/><view class="fd-grow"><text class="fd-menu-name">本店寄养记录</text><text class="fd-muted">按当次入住查看；不改长期寄养资料</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
                <view class="fd-pet-info-row"><view class="np-glyph np-i-bowl"/><view class="fd-grow"><text class="fd-menu-name">当前食用食品</text><text class="fd-muted">食品品牌维护尚未开放</text></view></view>
                <button class="fd-menurow" @click="openPetHistory(pet.pet_id)"><view class="np-glyph np-i-receipt"/><view class="fd-grow"><text class="fd-menu-name">服务记录</text><text class="fd-muted">查看这只宠物在本店的真实记录</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
                <button v-if="photoScope?.pet===pet.pet_id" class="secondary np-action np-secondary np-inline fd-menurow" size="mini" @click="toggleAlbum(pet.pet_id)"><view class="np-glyph np-i-photo"/><view class="fd-grow"><text class="fd-menu-name">{{albumPet===pet.pet_id?'收起本次服务照片':'本次服务照片'}}</text><text class="fd-muted">仅当前已核对的本店本人记录</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
                <view v-else class="fd-pet-info-row"><view class="np-glyph np-i-photo"/><view class="fd-grow"><text class="fd-menu-name">服务相册</text><text class="fd-muted">请先查看本人本店的具体服务结果</text></view></view>
                <view class="fd-pet-info-row"><view class="np-glyph np-i-lock"/><view class="fd-grow"><text class="fd-menu-name">跨店服务信息共享</text><text class="fd-muted">未开放，不向其他门店共享资料</text></view></view>
              </view>
            </view>
          </view>
          <text class="np-empty" v-if="petReadState==='ready' && !pets.length">还没有宠物，添加后就能建立个人档案。</text>
        </view>
        <ServicePhotos v-if="albumPet && photoScope && ownResult" :key="'album:'+photoEpoch" :row="ownResult" :scope="photoScope" :current="currentPhoto" mode="album"/>
        <view class="fd-fixed-pet-add" :class="{'fd-off':!!petProfile||adding}"><button class="secondary np-action np-secondary fd-pet-add fd-primary" aria-label="新增宠物" @click="adding=!adding">＋ 添加宠物</button></view>
        <view v-if="adding" id="newpet-personal-pet-editor" class="fd-card fd-pet-editor">
          <text v-if="bookingPetOrigin" class="np-note">保存宠物后会返回预约，已填写的预约内容会保留。</text>
          <view v-if="editing" class="fd-pet-record"><view class="fd-initial">{{editing.pet_name.slice(0,1)}}</view><view class="fd-grow"><text class="fd-service-name">{{editing.pet_name}}</text><text class="fd-muted">本人宠物 · 编辑个人档案</text></view></view>
          <text class="fd-field-label">昵称</text>
          <input aria-label="宠物昵称" class="np-field" v-model="petName" placeholder="宠物昵称" maxlength="64"/>
          <text class="fd-field-label">类型</text><picker class="np-field np-picker" :range="['狗','猫','其他']" @change="petType=['dog','cat','other'][$event.detail.value]">{{ speciesName[petType] }}</picker>
          <text class="fd-field-label">品种（选填）</text><input aria-label="品种（选填）" class="np-field" v-model="breed" placeholder="品种（选填）" maxlength="64"/>
          <view class="fd-extra-pet" v-if="editing"><text class="fd-field-label">性别（选填）</text><input class="np-field" aria-label="宠物性别" v-model="petSex" maxlength="24" placeholder="未填写"/>
            <text class="fd-field-label">出生日期（选填）</text><picker mode="date" class="np-field np-picker" aria-label="选择宠物出生日期" :value="petBirth" @change="petBirth=$event.detail.value">{{petBirth || '选择日期'}}</picker><button v-if="petBirth" class="fd-text-link" @click="petBirth=''">清除出生日期</button>
          </view>
          <text class="fd-muted fd-profile-foot">{{editing?'个人资料可修改，门店服务记录不会被改写。':'先保存基本信息，其他资料稍后可在宠物档案完善。'}}</text>
          <view class="fd-profile-actions"><button class="np-action np-primary fd-card-button fd-primary" :disabled="busy" @click="savePet">保存宠物</button></view>
          <button class="fd-back fd-pet-form-back" aria-label="返回并放弃本次填写" :disabled="busy" @click="resetPetForm"><view class="np-glyph np-i-back"/></button>
        </view>
      </view>
      </view>
      <view v-show="activeTab==='book'">
      <view class="fd-navtitle" v-if="bookingPane==='appointments'"><button aria-label="返回预约" class="fd-back" @click="bookingPane='form'"><view class="np-glyph np-i-back"/></button><text>我的预约</text></view>
      <text v-if="!shop" class="np-note">请先在页面顶部选择门店，读取门店后再预约。</text>
      <view v-if="shop && bookingPane==='unavailable'" class="fd-no-booking">
        <view class="fd-navtitle"><button class="fd-back" aria-label="返回当前门店首页" @click="selectTab('home')"><view class="np-glyph np-i-back"/></button><text>当前门店</text></view>
        <view class="fd-card fd-no-booking-main"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-shop"/></view><text class="fd-section-name">本店暂无可预约的洗护或美容项目</text><text class="fd-muted">{{shop.store_name}} · 仍可核对本店现有订单和预约。</text><button class="fd-card-button fd-primary" @click="openStoreChooser">切换门店</button></view>
        <view class="fd-no-booking-links"><button class="fd-subtle" @click="openMyOrders">查看本店订单</button><button class="fd-subtle" @click="openMyAppointments">查看本店预约</button><button class="fd-subtle" @click="bookingPane='form'">其他预约类型</button></view>
      </view>
      <view v-if="shop" id="newpet-booking-form" class="fd-book-form" :class="{'fd-off':bookingPane!=='form'}">

        <view aria-live="polite" v-if="submittedId && !busy" class="notice np-feedback">
          <template v-if="appointment?.appointment_id===submittedId">
            <view v-if="submittedPending">预约申请已提交，等待门店确认；实际到店时间以门店确认结果为准</view>
            <view v-else>原申请当前状态：{{statusLabel(appointment.appointment_status)}}</view><button class="fd-card-button" @click="openBookingDetail">查看预约详情</button>
          </template>
          <view v-else-if="detailRetry">预约申请已提交，暂时无法读取这笔预约的状态。请核对原申请，不要重复提交。</view>
        </view>
        <view aria-live="polite" v-if="detailRetry && !busy" class="notice np-feedback">
          <view v-if="!submittedId">暂时无法核对这笔预约的状态。请重新查看原预约。</view>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="reopenAppointment">重新查看这笔预约</button>
        </view>
        <view v-if="appointmentPending" id="appointment-recovery">
          <view>这次预约的提交结果待核对</view>
          <view>先查看本店预约。列表里暂时没看到，不能说明没有提交成功。</view>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="loadOwnAppointments()">查看本店预约核对</button>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="retryAppointment">按原申请重试</button>
          <view>重试只会发送原申请。如果仍无法核对，请联系门店，不要重新填写提交。</view>
        </view>
        <template v-else>
          <view class="fd-section-label"><text>为谁预约</text><button class="fd-subtle" @click="goAddFromBooking">添加宠物</button></view>
          <text v-if="petReadState==='idle' || petReadState==='loading'" class="np-loading" role="status">正在读取你的宠物档案…</text>
          <view v-if="petReadState==='failed'" class="np-booking-pet-state">
            <text class="np-feedback" role="status">宠物档案读取失败，请重新加载后再选择。</text>
            <button class="secondary np-action np-secondary" :disabled="busy" @click="retryBookingPets">重新加载宠物</button>
          </view>
          <view v-if="petReadState==='ready' && !pets.length" class="np-booking-pet-state">
            <text class="np-empty">还没有添加宠物，请先添加宠物。</text>
            <button class="np-action np-primary" :disabled="busy" @click="openBookingPetForm">添加宠物后继续预约</button>
          </view>
          <text v-if="petReadState==='ready' && pets.length && !chosen.length" class="fd-muted">请选择本次预约的宠物。</text>
          <text v-if="petReadState==='ready' && chosen.length>1" class="np-note">已选择 {{chosen.length}} 只宠物，将一起提交。</text>
          <checkbox-group class="fd-pets" @change="selected=$event.detail.value">
            <label v-for="pet in pets" :key="pet.pet_id" class="fd-pet-tile" :class="{'fd-picked':selected.includes(pet.pet_id)}"><checkbox class="fd-native-check" :value="pet.pet_id" :checked="selected.includes(pet.pet_id)"/><view class="fd-pet-avatar"><image v-if="avatarURLs[pet.pet_id]" :key="avatarURLs[pet.pet_id]" :src="avatarURLs[pet.pet_id]" :data-source="avatarURLs[pet.pet_id]" mode="aspectFill" @error="dropPetFrame(pet.pet_id,$event)"/><text v-else>{{pet.pet_name.slice(0,1)}}</text></view><text class="fd-petname">{{pet.pet_name}}</text><text class="fd-petcheck">{{selected.includes(pet.pet_id)?'已选':'选择'}}</text></label>
          </checkbox-group>
          <view class="fd-section-label"><text>服务项目</text><picker class="fd-more-type" aria-label="选择服务类型" :range="['洗护','美容','寄养']" @change="setType">更多类型</picker></view>
          <view class="fd-card fd-book-service">
            <view class="fd-seg"><button v-for="(label,idx) in ['洗护','美容','寄养']" :key="label" class="fd-seg-btn" :class="{'fd-on':types[kind]===label}" :aria-pressed="types[kind]===label" @click="setType({detail:{value:idx}})">{{label}}</button></view>
            <text v-if="!chosen.length" class="fd-muted fd-service-hint">选择宠物后可查看本店项目及参考价。</text>

          <template v-if="kind!=='boarding'">
            <text v-if="chosen.length && !options.length" class="np-note">本店暂无可预约的{{types[kind]}}项目，请切换预约类型或门店。</text>
            <picker class="np-field np-picker" v-for="pet in chosen" :key="pet.pet_id" :range="options" range-key="service_item_name" @change="choices[pet.pet_id]=options[$event.detail.value]?.service_item_id">
              {{ pet.pet_name }} · {{ serviceLabel(pet.pet_id) }}
            </picker>
          </template>
          </view>
          <view class="fd-section-label"><text>{{kind==='boarding'?'期望入住时间':'期望到店时间'}}</text></view>
          <view class="fd-card fd-time-card"><view class="fd-gridform"><view><text class="fd-field-label">日期</text><picker class="np-field np-picker" mode="date" aria-label="到店日期" :value="day" @change="day=$event.detail.value">{{ day || '请选择日期' }}</picker></view>
          <view><text class="fd-field-label">时间</text><picker class="np-field np-picker" mode="time" aria-label="到店时间" :value="time" @change="time=$event.detail.value">{{ time || '请选择时间' }}</picker></view></view><text class="fd-muted fd-hours-note">{{bookingHours}}</text>
          </view>
          <template v-if="kind==='boarding'">
            <picker class="np-field np-picker" mode="date" :value="endDay" @change="endDay=$event.detail.value">离店日期　{{ endDay || '请选择' }}</picker>
            <picker class="np-field np-picker" mode="time" :value="endTime" @change="endTime=$event.detail.value">离店时间　{{ endTime || '请选择' }}</picker>
          </template>
          <button class="fd-subtle fd-note-trigger" @click="bookingNoteOpen=!bookingNoteOpen">{{bookingNoteOpen?'收起特殊要求':note?'查看已填特殊要求':'添加特殊要求（选填）'}}</button>
          <textarea aria-label="本次特殊要求（选填）" class="np-field np-area" :class="{'fd-off':!bookingNoteOpen}" v-model="note" maxlength="500" placeholder="本次特殊要求（选填）"/>
          <text v-if="bookingTried && bookingFieldIssue" class="np-feedback" role="status">{{bookingFieldIssue}}</text>
          <text v-if="bookingServerErrorHere" id="newpet-booking-server-feedback" class="np-feedback" role="status">{{error}}</text>
          <text class="fd-muted fd-book-foot">提交后由门店人工确认，不收订金。</text><button class="np-action np-primary" :disabled="busy" @click="submit">提交给门店确认</button>
        </template>
      </view>
      <view v-if="shop" class="fd-appt-list" :class="{'fd-off':bookingPane!=='appointments'}">
        <view class="fd-section-line"><text class="fd-section-name">本店预约</text><button class="fd-message-link" aria-label="查看本店预约" @click="loadOwnAppointments()">刷新</button></view>
        <text aria-live="polite" v-if="apptListError" class="notice np-feedback">{{apptListError}}</text>
        <button v-for="row in ownAppointments" :key="row.appointment_id" class="fd-appt-row fd-card" @click="readBack(row.appointment_id)">
          <view class="fd-between"><text class="fd-menu-name">{{row.items.map(i=>petLabel(i.pet_id)).join('、')}} · {{types[row.appointment_type]}}</text><text class="fd-flag" :class="row.appointment_status==='confirmed'?'go':'wait'">{{statusLabel(row.appointment_status)}}</text></view><text class="fd-detail-title">{{displayTime(row.confirmed_start_at || row.requested_start_at)}}</text><text class="fd-muted">{{row.confirmed_start_at?'已确认到店':'期望到店'}} · {{shop.store_name}}</text><text class="fd-outline-label">查看预约</text>
        </button>
        <button class="secondary np-action np-secondary" v-if="apptCursor" @click="loadOwnAppointments(true)">更多预约</button>
      </view>
      <view v-if="bookingPane==='detail'" class="fd-navtitle"><button class="fd-back" :aria-label="showReschedule||cancelReview?'返回预约详情':'返回我的预约'" @click="leaveOwnVisit"><view class="np-glyph np-i-back"/></button><text>{{cancelReview?'终止预约':showReschedule?'改期建议':'预约详情'}}</text></view>
      <view id="own-appointment" v-if="appointment" class="fd-booking-detail" :class="{'fd-off':bookingPane!=='detail'}">
        <view v-if="cancelReview" class="fd-card fd-cancel-summary"><text class="fd-detail-title">{{displayTime(appointment.confirmed_start_at || appointment.requested_start_at)}}</text><text class="fd-muted">{{appointment.items.map(i=>petLabel(i.pet_id)).join('、')}} · {{types[appointment.appointment_type]}}</text><view class="fd-cancel-warning"><text aria-hidden="true">ⓘ</text><text>此操作会结束整笔预约及改期提议。</text></view></view>
        <view class="fd-card" :class="{'fd-off':showReschedule||cancelReview}"><view class="fd-between"><text class="fd-menu-name">{{appointment.items.map(i=>petLabel(i.pet_id)).join('、')}}</text><text class="fd-flag wait">{{statusLabel(appointment.appointment_status)}}</text></view>
        <text class="fd-muted">{{appointment.confirmed_start_at?'当前确认到店时间':'期望到店时间'}}</text><text class="fd-detail-title">{{displayTime(appointment.confirmed_start_at || appointment.requested_start_at)}}</text>
        <view class="fd-facts"><view class="fd-between"><text>门店</text><text>{{shop?.store_name}}</text></view><view class="fd-between"><text>项目</text><text>{{types[appointment.appointment_type]}}</text></view><view class="fd-between"><text>预约号</text><text>{{appointment.appointment_id}}</text></view></view>
        <view v-if="appointment.appointment_cancel_reason==='no_show'">未到店</view>
        <view v-if="appointment.store_response_reason">门店说明　{{appointment.store_response_reason}}</view>
        <view v-if="appointment.active_proposal">
          <view>建议到店　{{displayTime(appointment.active_proposal.requested_start_at)}}</view>
          <view>回应截止　{{displayTime(appointment.active_proposal.reschedule_proposal_expires_at)}}</view>
          <view v-if="appointment.active_proposal.boarding_checkout_at">建议离店　{{displayTime(appointment.active_proposal.boarding_checkout_at)}}</view>
          <view v-for="pet in appointment.active_proposal.items" :key="pet.pet_id" class="row np-row">
            {{pets.find(row=>row.pet_id===pet.pet_id)?.pet_name || '宠物 '+pet.pet_id}} · {{pet.service_item_id ? services.find(row=>row.service_item_id===pet.service_item_id)?.service_item_name || '项目 '+pet.service_item_id : '寄养'}}
          </view>
          <view v-if="appointment.active_proposal.store_response_reason">{{appointment.active_proposal.store_response_reason}}</view>
          <template v-if="appointment.active_proposal.reschedule_proposed_by_actor_type==='staff'">
            <button class="np-action np-primary" :disabled="changeBusy" @click="appointmentAction('accept')">接受新时间</button>
            <button class="secondary np-action np-secondary" :disabled="changeBusy" @click="appointmentAction('decline')">保留原预约</button>
          </template>
          <button v-else class="secondary np-action np-secondary" :disabled="changeBusy" @click="appointmentAction('withdraw')">撤回申请</button>
        </view>
        </view><view v-if="apptEditable" class="fd-visit-actions">
          <button v-if="!appointment.active_proposal" class="secondary np-action np-secondary fd-card-button" :class="{'fd-off':showReschedule||cancelReview}" @click="beginReschedule">{{showReschedule?'收起改期':'修改预约'}}</button>
          <button class="secondary np-action np-secondary np-alert-action fd-card-button" :class="{'fd-off':showReschedule||cancelReview}" :disabled="changeBusy" @click="beginCancelReview">取消预约</button>
          <view class="fd-visit-bar fd-visit-choice" :class="{'fd-off':!cancelReview}"><button class="np-action np-secondary fd-card-button" :disabled="changeBusy" @click="leaveOwnVisit">再想想</button><button class="np-action fd-cancel-commit" :disabled="changeBusy" @click="cancelAppointment">确认取消</button></view>
          <template v-if="showReschedule"><view class="fd-card fd-reschedule-form">
            <text class="fd-section-name">当前时间 · {{displayTime(appointment.confirmed_start_at || appointment.requested_start_at)}}</text>
            <view class="fd-visit-clocks"><view><text class="fd-field-label">新到店日期</text><picker class="np-field np-picker" mode="date" :value="changeDay" @change="changeDay=$event.detail.value" aria-label="新到店日期">{{changeDay || '请选择'}}</picker></view><view><text class="fd-field-label">新到店时间</text><picker class="np-field np-picker" mode="time" :value="changeTime" @change="changeTime=$event.detail.value" aria-label="新到店时间">{{changeTime || '请选择'}}</picker></view></view>
            <template v-if="appointment.appointment_type==='boarding'">
            <view class="fd-visit-clocks"><view><text class="fd-field-label">新离店日期</text><picker class="np-field np-picker" mode="date" :value="changeEndDay" @change="changeEndDay=$event.detail.value" aria-label="新离店日期">{{changeEndDay || '请选择'}}</picker></view><view><text class="fd-field-label">新离店时间</text><picker class="np-field np-picker" mode="time" :value="changeEndTime" @change="changeEndTime=$event.detail.value" aria-label="新离店时间">{{changeEndTime || '请选择'}}</picker></view></view>
            </template>
            <checkbox-group @change="replacePets=$event.detail.value.includes('yes')">
              <label class="fd-change-pets" :class="{'fd-pet-checked':replacePets}"><checkbox class="fd-source-check" value="yes" :checked="replacePets"/><text class="fd-check-sign" aria-hidden="true">{{replacePets?'✓':''}}</text><text>同时调整宠物或项目</text></label>
            </checkbox-group>
            <template v-if="replacePets">
              <checkbox-group @change="changePets=$event.detail.value">
                <label v-for="pet in pets" :key="pet.pet_id" class="row np-row"><checkbox :value="pet.pet_id" :checked="changePets.includes(pet.pet_id)"/>{{pet.pet_name}}</label>
              </checkbox-group>
              <picker class="np-field np-picker" v-for="pet in revisedPets" :key="pet.pet_id" v-show="appointment.appointment_type!=='boarding'"
                :range="revisionServices" range-key="service_item_name" @change="changeItems[pet.pet_id]=revisionServices[$event.detail.value]?.service_item_id">
                {{pet.pet_name}} · {{revisionLabel(pet.pet_id)}}
              </picker>
            </template>
            <text v-if="bookingHoursHint" class="fd-muted fd-form-foot">{{bookingHoursHint}}</text>
            <view class="fd-visit-bar"><button class="np-action np-primary fd-card-button fd-primary" :disabled="changeBusy" @click="appointmentAction('reschedule-proposals')">提交修改</button></view>
          </view><view class="fd-visit-rule"><view class="np-glyph np-i-alert" aria-hidden="true"/><text class="fd-rule-text">{{appointment.confirmed_start_at?'双方确认后才切换已确认时间；请在原预约和建议时间较早者的 6 小时前办理。':'未确认申请修改后仍待门店确认，不表示已经占用时段。'}}</text></view></template>
        </view>
        <text aria-live="polite" v-if="changeError" class="notice np-feedback">{{changeError}}</text>
        <button class="secondary np-action np-secondary" v-for="(id,index) in linkedServices" :key="id" :class="{'fd-off':cancelReview}" @click="readService(appointment.store_id,id)">查看服务{{ linkedServices.length>1?' '+(index+1):'' }}</button>
        <button class="secondary np-action np-secondary" :class="{'fd-off':showReschedule||cancelReview}" @click="readBack()">查看最新状态</button>
      </view>
      </view>
      <view v-show="activeTab==='home' && !productPanel">
      <view class="fd-navtitle" v-if="homePane!=='overview'"><button class="fd-back" :aria-label="homePane==='boarding'&&snackFocused&&!snacks.pending.value?'返回寄养详情':homePane==='boarding'&&backToBoardingList?'返回我的寄养记录':homePane==='boarding-list'&&backToBoardingList?'返回我的':petDetailReturn?'返回此宠物服务记录':'返回首页'" :disabled="homePane==='boarding'&&snackFocused&&snacks.busy.value" @click="closeHomePane"><view class="np-glyph np-i-back"/></button><text>{{homePane==='all'?'当前服务':homePane==='service'?(ownResult?.service_customer_status==='completed'?'本次服务结果':'服务详情'):snackFocused?'寄养加餐':homePane==='boarding'?'寄养详情':'寄养记录'}}</text></view>
      <view v-if="homePane==='overview'||homePane==='all'" class="fd-current" :class="{'fd-current-all':homePane==='all'}">
        <view class="fd-section-label"><text v-if="homePane!=='all'">当前服务</text><button class="fd-subtle" @click="openMyOrders">我的订单</button></view>
        <view v-for="row in displayCurrent" :key="row.key" class="fd-card fd-service-card">
          <view v-if="row.kind==='appointment'" class="fd-between"><text class="fd-service-name">{{row.title}}</text><text class="fd-flag wait">{{row.status}}</text></view>
          <view v-if="row.kind==='appointment'"><text class="fd-menu-name">{{row.summary}}</text><text class="fd-muted">{{row.appointmentNote}}</text></view>
          <view v-else class="fd-service-title"><view class="fd-service-avatar"><image v-if="avatarURLs[row.pet]" :key="avatarURLs[row.pet]" :src="avatarURLs[row.pet]" :data-source="avatarURLs[row.pet]" mode="aspectFill" @error="dropPetFrame(row.pet,$event)"/><view v-else class="fd-monogram"><text>{{petLabel(row.pet).slice(0,1)}}</text></view></view>
            <view class="fd-grow"><text class="fd-service-name">{{row.title}}</text><view class="fd-flags"><text :class="'fd-flag '+row.tone">{{row.status}}</text></view><text class="fd-muted">{{row.summary}}</text></view></view>
          <view class="fd-card-actions"><button v-if="row.done && !deferredCards.includes(row.key)" class="fd-subtle" @click="feed.defer(row.key)">稍后查看</button><button class="fd-card-button" :class="{'fd-primary':row.done||row.kind==='appointment'}" @click="openCurrent(row)">{{row.action}}</button></view>
          <view v-if="row.activity" class="fd-activity"><view class="np-glyph np-i-clock"/><text>{{row.activity}}</text></view><view v-if="row.count!==undefined" class="fd-between"><text class="fd-muted">今日动态 {{row.count}} 条</text><text v-if="row.media" class="fd-flag hint">有照片</text></view>
        </view>
        <view v-if="feedError" class="fd-card fd-state"><text class="fd-service-name">当前服务暂时无法读取</text><text class="fd-muted">{{feedError}} 已有订单不会因此改变。</text><button class="fd-card-button" @click="loadCurrent">重新读取</button></view>
        <text v-else-if="feedBusy" class="fd-muted">正在读取本店当前服务…</text>
        <view v-else-if="feedReady && !feedRows.length && !feedMore" class="fd-card fd-state"><view class="np-glyph np-i-paw"/><text class="fd-service-name">本店暂无当前服务</text><text class="fd-muted">预约确认、洗护进度和在店照护会在这里更新。</text><button class="fd-card-button fd-primary" @click="selectTab('book')">去预约</button></view>
        <button v-if="!feedBusy && !feedError && (feedMore || homePane!=='all' && feedRows.length>3)" class="fd-subtle fd-all" @click="showAllCurrent">{{homePane==='all'?'继续读取服务':'查看全部当前服务'}}</button>
      </view>
      <view id="own-service" v-if="ownResult" class="card np-card fd-card fd-public-result" :class="{'fd-off':homePane!=='service'}">
        <view class="fd-result-hero fd-record-tile"><view class="fd-between"><view class="fd-service-avatar"><image v-if="avatarURLs[ownResult.pet_id]" :key="avatarURLs[ownResult.pet_id]" :src="avatarURLs[ownResult.pet_id]" :data-source="avatarURLs[ownResult.pet_id]" mode="aspectFill" @error="dropPetFrame(ownResult.pet_id,$event)"/><view v-else class="fd-monogram">{{petLabel(ownResult.pet_id).slice(0,1)}}</view></view><text class="fd-flag" :class="ownResult.service_customer_status==='completed'?'yes':'go'">{{resultStatus[ownResult.service_customer_status]}}</text></view>
          <text class="fd-detail-title">{{petLabel(ownResult.pet_id)}} · {{ownResult.service_type==='wash'?'洗护':ownResult.service_type==='groom'?'美容':'护理'}}</text><text class="fd-muted">{{shop?.store_name}} · 原单 {{ownResult.order_id}}</text></view>
        <ServicePhotos v-if="photoScope && !albumPet" :key="'result:'+photoEpoch" :row="ownResult" :scope="photoScope" :current="currentPhoto" mode="result"/>
        <template v-else-if="ownResult.service_customer_status==='in_progress' || (ownResult.service_customer_status==='completed' && ownResult.service_type==='other')">
          <view v-for="photo in ownResult.media" :key="photo.comparison_group+photo.media_stage">{{partNames[photo.comparison_group]}} · {{photo.media_stage==='before'?'洗前':'洗后'}}照片已记录</view>
        </template>
        <view v-if="ownResult.service_summary" class="fd-result-note"><text class="fd-section-name">本次服务小结</text><text>{{ownResult.service_summary}}</text></view>
        <button v-if="viewAckFailed" class="secondary np-action np-secondary" @click="acknowledgeResult()">重试确认已查看</button>
        <button v-if="resultStore" class="secondary np-action np-secondary" @click="openBill(resultStore,ownResult.order_id)">查看服务原单</button>
        <button v-if="resultStore" class="fd-text-link" @click="openResultPet">查看本次服务的宠物档案</button>
      </view>
      <view v-if="shop" class="fd-own-stay-pages" :class="{'fd-off':homePane!=='boarding' && homePane!=='boarding-list'}">
        <view :class="{'fd-off':homePane!=='boarding-list'}">
        <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bed"/></view>我的寄养 · {{shop.store_name}}</view>
        <button class="secondary np-action np-secondary" @click="boarding.list()">查看本店寄养记录</button>
        <button v-for="r in boardingRows" :key="r.boarding_id" class="secondary np-action np-secondary fd-card fd-stay-history-row" :aria-label="'查看寄养：'+petLabel(r.pet_id)" @click="boarding.open(r.boarding_id)">
          <view class="fd-between"><text class="fd-menu-name">{{petLabel(r.pet_id)}}</text><text class="fd-flag">{{stayStatus[r.boarding_status]}}</text></view><text class="fd-muted">实际入住 {{displayTime(r.check_in_at)}}</text>
        </button>
        <button v-for="id in snackRecovery" :key="'snack-'+id" class="secondary np-action np-secondary" @click="boarding.open(id)">
          查看待核实的加餐购买需求 · 寄养记录 #{{id}}
        </button>
        <text class="np-empty" v-if="boardingLoaded && !boardingLoading && !boardingRows.length">本店暂无寄养记录</text>
        <button v-if="boardingNext" class="secondary np-action np-secondary" @click="boarding.list(true)">更多寄养</button>
        </view>
        <template v-if="ownStay"><view :class="{'fd-off':homePane!=='boarding'}">
          <view id="own-stay" class="fd-card fd-result-hero" :class="{'fd-off':snackFocused}"><view class="fd-between"><view class="fd-service-avatar"><image v-if="avatarURLs[ownStay.pet_id]" :key="avatarURLs[ownStay.pet_id]" :src="avatarURLs[ownStay.pet_id]" :data-source="avatarURLs[ownStay.pet_id]" mode="aspectFill" @error="dropPetFrame(ownStay.pet_id,$event)"/><view v-else class="fd-monogram">{{petLabel(ownStay.pet_id).slice(0,1)}}</view></view><text class="fd-flag" :class="ownStay.boarding_status==='boarding'?'go':'hint'">{{stayStatus[ownStay.boarding_status]}}</text></view>
            <text class="fd-detail-title">{{petLabel(ownStay.pet_id)}} · 寄养动态</text>
            <view class="fd-facts"><view class="fd-between"><text>实际入住</text><text>{{localClock(ownStay.check_in_at)}}</text></view>
            <view class="fd-between"><text>预计离店</text><text>{{localClock(ownStay.expected_checkout_at)}}</text></view>
            <view class="fd-between"><text>今日公开动态</text><text>{{todayCareCount}} 条</text></view>
            <view class="fd-between"><text>本次日价</text><text>{{stayRate?'¥'+stayRate:'待核对'}}</text></view>
            <view class="fd-between" v-if="ownStay.actual_checkout_at"><text>实际离店</text><text>{{localClock(ownStay.actual_checkout_at)}} · {{ownStay.boarding_billable_nights}} 晚</text></view></view></view>
          <view class="fd-card fd-snack-pet" v-if="snackFocused"><view class="fd-initial"><text>{{petLabel(ownStay.pet_id).slice(0,1)}}</text></view><view><text class="fd-section-name">{{petLabel(ownStay.pet_id)}}</text><text class="fd-muted">{{stayPetFacts || shop.store_name}} · 本次寄养</text></view></view>
          <BoardingSnacks :work="snacks" @order="snackOrder" @refresh="boarding.open(ownStay.boarding_id)"/>
          <view :class="{'fd-off':snackFocused}"><text class="fd-section-name">照护时间轴</text><text class="fd-muted">仅显示本次寄养已公开的实际记录。</text>
          <view class="fd-timeline-sort"><view v-for="event in ownStay.care_timeline" :key="event.boarding_event_id" class="fd-card fd-stay-event" :style="{order:careOrder.get(event.boarding_event_id)??0}">
            <view class="fd-between"><text class="fd-muted">{{localClock(event.occurred_at).slice(0,16)}}</text><text class="fd-flag" v-if="careOrder.get(event.boarding_event_id)===0">最近记录</text></view><text class="fd-menu-name">{{careNames[event.boarding_event_type]}}</text>
            <view v-if="event.boarding_event_content">{{event.boarding_event_content}}</view>
            <button v-for="(img,i) in event.boarding_event_media_refs" :key="img" class="secondary np-action np-secondary np-inline" size="mini" @click="boarding.preview(img)">查看照护图片 {{i+1}}</button>
          </view>
          </view><text class="np-empty" v-if="!ownStay.care_timeline.length">暂无可见照护动态</text>
          <view v-if="staySiblings.length" class="fd-card fd-list"><text class="fd-section-name">同单其他宠物</text><button v-for="other in staySiblings" :key="other.boarding_id" class="fd-menurow" :aria-label="'查看同单宠物：'+petLabel(other.pet_id)" @click="openSibling(other.boarding_id)"><view class="fd-initial">{{petLabel(other.pet_id).slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{petLabel(other.pet_id)}}</text><text class="fd-muted">{{stayStatus[other.boarding_status]}}</text></view><view class="np-glyph np-i-right"/></button></view>
          <button class="secondary np-action np-secondary" @click="openBill(shop.store_id,ownStay.order_id)">查看寄养原单及各批收款</button></view>
        </view></template>
        <text aria-live="polite" v-if="boardingError" class="notice np-feedback">{{boardingError}}</text>
      </view>
      </view>
      <view v-show="activeTab==='me'">
      <view :class="{'fd-off':minePane!=='history'}"><CustomerHistory v-if="shop && context" :work="history"/></view>
      <view v-if="shop" class="fd-own-orders" :class="{'fd-off':minePane!=='orders'}">
        <view class="fd-seg fd-orders-seg"><button class="fd-seg-btn" v-for="seg in ownOrderSegments" :key="seg.key" :class="{'fd-on':orderKind===seg.key}" @click="orderKind=seg.key">{{seg.label}}</button></view>
        <view class="fd-card fd-list fd-orders-list" :class="{'fd-off':!shownBills.length}">
        <button v-for="row in billRows" :key="row.order_id" class="secondary np-action np-secondary fd-menurow fd-own-order-row" :class="{'fd-off':!includeBill(row)}" @click="openBill(row.store_id,row.order_id)">
          <view class="np-glyph" :class="row.order_type==='product'?'np-i-bag':row.order_type==='boarding'?'np-i-bed':'np-i-bath'"/><view class="fd-grow"><text class="fd-menu-name">{{billNames[row.order_id] || orderTypeName(row.order_type)}}</text>
          <text class="fd-muted">{{displayTime(row.created_at)}} · {{orderLabels[row.customer_visible_status]}}</text><text class="fd-muted">{{row.payment_status==='unpaid'?(row.final_receivable_amount===null?'应收待核对':'应收 ¥'+row.final_receivable_amount):(payLabels[row.payment_status]+' · 实收 ¥'+row.paid_amount)}}</text></view><view class="np-glyph np-i-right fd-chevron"/>
        </button></view>
        <text aria-live="polite" v-if="billListError" class="notice np-feedback">{{billListError}}</text>
        <view class="np-empty" v-if="billsLoaded && !billRows.length">暂无订单</view>
        <view class="fd-notice fd-neutral" v-if="billsLoaded && billRows.length && !shownBills.length && !billListError">{{billCursor?'当前已加载记录没有此类型，可继续读取。':'本店暂无此类订单。'}}</view>
        <button v-if="billCursor" class="secondary np-action np-secondary" @click="loadBills(true)">更多订单</button>
        <button class="secondary np-action np-secondary np-link-row fd-orders-refresh" @click="loadBills()"><view class="np-glyph np-i-shop" aria-hidden="true"/>查看本店订单</button>
        <button class="fd-text-link" @click="minePane='history'">查看本店消费历史</button>
      </view>
      <view id="own-bill" v-if="ownBill" class="card np-card fd-order-detail" :class="{'fd-off':minePane!=='bill'}">
        <text class="fd-detail-title">{{orderTitle(ownBill)}}</text><view class="fd-between"><text class="fd-muted">本店原单 · {{ownBill.order.order_id}}</text><text class="fd-flag wait">{{orderLabels[ownBill.order.customer_visible_status]}}</text></view>
        <view class="fd-due-total"><text>最终应收</text><text class="fd-money">{{ownBill.order.final_receivable_amount!==null?'¥'+ownBill.order.final_receivable_amount:'待确认'}}</text></view>
        <view class="fd-facts"><view class="fd-between"><text>原应收</text><text>{{ownBill.order.original_receivable_amount!==null?'¥'+ownBill.order.original_receivable_amount:'待确认'}}</text></view><view class="fd-between"><text>{{payLabels[ownBill.order.payment_status]}}</text><text>实收 ¥{{ownBill.order.paid_amount}}</text></view></view>
        <view v-for="item in ownBill.items" :key="item.order_item_id" class="fd-between fd-itemfact"><text>{{item.item_name}}</text><text>× {{item.confirmed_quantity ?? item.requested_quantity}}</text></view>
        <view v-for="b in ownBill.settlements" :key="b.settlement_id" class="row np-row">
          <view>{{ownBill.order.order_type==='boarding'?'离店批次 '+b.settlement_id:'整单结算'}} · {{payLabels[b.payment_status]}}</view>
          <view v-if="b.original_receivable_amount!==null && b.original_receivable_amount!==b.final_receivable_amount">原应收 ¥{{b.original_receivable_amount}}</view>
          <view>最终应收 {{b.final_receivable_amount===null?'待确认':'¥'+b.final_receivable_amount}} · 实收 ¥{{b.paid_amount}}</view>
          <view v-if="b.refund_amount!=='0.00'">本批已退 ¥{{b.refund_amount}}</view>
          <view v-if="b.settled_at">结算时间 {{displayTime(b.settled_at)}}</view>
        </view>
        <view v-if="ownBill.order.refund_amount!=='0.00'">已退 ¥{{ownBill.order.refund_amount}}</view>
        <button v-for="(id,index) in billServices" :key="id" class="secondary np-action np-secondary"
          @click="readService(ownBill.order.store_id,id)">查看服务{{billServices.length>1?' '+(index+1):''}}</button>
        <button class="secondary np-action np-secondary" @click="openBill(ownBill.order.store_id,ownBill.order.order_id)">刷新原单</button>
      </view>
      <button class="secondary np-action np-secondary np-alert-action fd-signout" :class="{'fd-off':minePane!=='overview' && minePane!=='account'}" @click="signOut">退出登录</button>
      </view>
    </template>
    <text aria-live="polite" class="notice np-feedback" v-if="error && !bookingServerErrorHere">{{ error }}</text>
    <view v-if="shop && !productPanel" v-show="activeTab==='home'" class="fd-recommended" :class="{'fd-off':homePane!=='overview'}">
      <view class="fd-section-label"><text>本店推荐</text></view><view class="fd-product-strip">
      <button v-for="p in shopRecommendations" :key="p.product_id" class="secondary np-action np-secondary np-merch-row" :disabled="shopNavigationBusy" @click="showProducts(p.product_id)">
        <view class="np-merch-icon" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>
        <view class="np-merch-copy"><text class="np-merch-name">{{p.product_name}}</text><text class="np-merch-meta">{{p.inventory_status==='available'?'有货':'暂时无货'}}</text></view>
        <text class="np-price">¥{{p.sale_price}}</text>
      </button>
      </view><button class="secondary np-action np-secondary np-link-row" :disabled="shopNavigationBusy" @click="showProducts()"><view class="np-glyph np-i-shop" aria-hidden="true"/>{{shopNavigationBusy?'正在核对当前门店…':'查看本店商品'}}</button>
    </view>
    <view v-show="activeTab==='home'"><CustomerProducts class="fd-product-component" v-if="shop && productPanel" :work="products" :shop-name="shop.store_name" @close="exitProducts"/></view>
    <view class="fd-foot-tools" :class="{'fd-off':productPanel || activeTab==='me' || homePane!=='overview' || activeTab==='book'&&bookingPane!=='form'}">
      <view class="np-store-tools">
        <button v-if="openHours" class="secondary np-quiet np-action np-secondary" @click="showHours=!showHours">{{showHours?'收起营业时间':'查看营业时间'}}</button>
        <button class="secondary np-quiet np-action np-secondary" @click="refresh"><view class="np-glyph np-i-reset np-small-glyph" aria-hidden="true"/>刷新</button>
      </view>
      <view v-if="showHours && openHours">
        <view v-for="row in openHours.store_business_hours" :key="row.weekday+row.local_start">周{{'一二三四五六日'[row.weekday-1]}}　{{row.local_start}}–{{row.local_end}}</view>
        <view v-if="!openHours.store_business_hours.length">门店尚未设置营业时段</view>
        <view v-for="row in openHours.store_temporary_closures" :key="row.starts_at">临休　{{displayTime(row.starts_at)}} 至 {{displayTime(row.ends_at)}}</view>
      </view>

    </view>
    <view class="customer-nav" aria-label="顾客端一级导航" :class="{'fd-off':productPanel || activeTab==='me' && phase!=='ready' || phase==='ready' && (activeTab==='home' && homePane!=='overview' || activeTab==='me' && minePane!=='overview' || activeTab==='book' && bookingPane!=='form')}">
      <button v-for="nav in customerTabs" :key="nav.key" class="customer-nav-button np-action" :class="{selected:activeTab===nav.key}" :aria-label="nav.label" @click="selectTab(nav.key)" :aria-current="activeTab===nav.key?'page':undefined"><view class="fd-nav-glyph"><view class="np-glyph np-nav-icon" :class="'np-i-'+nav.icon" aria-hidden="true"/></view><text class="np-nav-label">{{nav.label}}</text></button>
    </view>
  </view>
</template>
<script setup lang="ts">
import {usePageRenderTick} from '../../../../shared/page-render-tick'
import {ref,computed,watch,getCurrentScope,onScopeDispose} from 'vue'
import {launchTarget,messageQuery,type LaunchTarget} from '../../../../shared/launch-target'
import {onShow,onLoad,onHide,onUnload} from '@dcloudio/uni-app'
import type {components} from '../../api-types'
import {currentResultState} from './current-result-state'
import {petHistory,type PetHistoryRow} from './pet-history'
import {scopedThumbnails,type ThumbnailSubject} from './published-thumbnails'
import {currentServices,type ServiceCard} from './current-services'
import {appointmentActions} from '../../../../shared/appointment-actions'
import {appointmentSubmission,readableAppointment,readableAppointmentList} from './appointment-submit'
import K2Login from '../../components/K2Login.vue'
import {ownBoarding} from './boarding'
import BoardingSnacks from './BoardingSnacks.vue'
import {boardingSnacks} from './boarding-snacks'
import CustomerProducts from './CustomerProducts.vue'
import {customerProducts} from './products'
import {careNames,localClock} from '../../../../shared/boarding-clock'
import {focusOpened as focusVerifiedTarget,messageInbox} from '../../../../shared/messages'
import MessageCenter from '../../components/MessageCenter.vue'
import CustomerHistory from './CustomerHistory.vue'
import ServicePhotos from './ServicePhotos.vue'
import {validPoint,locateStore} from '../../../../shared/nearby-store'
import {isId,isWashResult} from './service-photos'
import type {PhotoScope,PhotoSlot} from './service-photos'
import {readableOrder,readableOrderRow} from './customer-records'
import {orderPetTitle} from '../../../../shared/order-pet-title'
import {customerRecordList} from './customer-record-list'
import {customerHistory} from './consumption-history'
import CustomerWallet from './CustomerWallet.vue'
import CustomerCoupons from './CustomerCoupons.vue'
import {miniapp,actionKey,displayTime,statusLabel} from '../../../../shared/k2'
type S=components['schemas']
const nextTick=usePageRenderTick()
const customerTabs=[{key:'book',label:'预约',icon:'calendar'},{key:'home',label:'首页',icon:'home'},{key:'me',label:'我的',icon:'user'}] as const
type CustomerTab=typeof customerTabs[number]['key']
const activeTab=ref<CustomerTab>('home')
const mineLabels={overview:'我的',account:'账号与设置',pets:'我的宠物',wallet:'我的钱包',ledger:'余额明细',orders:'我的订单',petHistory:'服务记录',history:'本店消费历史',bill:'原单详情',boarding:'我的寄养记录',inbox:'消息',coupons:'我的优惠券'} as const
type MinePane=keyof typeof mineLabels
const minePane=ref<MinePane>('overview'),homePane=ref<'overview'|'all'|'service'|'boarding'|'boarding-list'>('overview'),bookingPane=ref<'form'|'appointments'|'detail'|'unavailable'>('form')
const myEntries=[{id:'pets',title:'我的宠物',icon:'paw'},{id:'wallet',title:'我的钱包',icon:'wallet'},{id:'coupons',title:'我的优惠券',icon:'coupon'},{id:'orders',title:'我的订单',icon:'receipt'},{id:'boarding',title:'我的寄养记录',icon:'bed'},{id:'inbox',title:'消息',icon:'bell'}] as const
const bookingNoteOpen=ref(false)
const bookingPetOrigin=ref<{user:string,store:string}|null>(null)
let waitingForInbox=false
type PublicTarget={store:string,product?:string}
let publicReturn:PublicTarget|null=null, publicRevision=0
function clearPublicReturn(){publicReturn=null;publicRevision++}
let navigationEpoch=0
function selectTab(tab:CustomerTab){
  ++navigationEpoch
  cancelNearby()
  if(tab!=='me')bookingPetOrigin.value=null
  if(tab==='me'&&activeTab.value==='home'&&phase.value!=='ready')rememberPublicReturn()
  if(tab!=='me'){waitingForInbox=false;clearPublicReturn()}
  activeTab.value=tab
  if(tab==='me')minePane.value='overview'
  if(tab==='home'){homePane.value='overview';if(phase.value==='ready')void loadCurrent()}
  if(tab==='book')bookingPane.value=phase.value==='ready'&&shop.value&&!services.value.length&&!appointmentPending.value?'unavailable':'form'
}
const api=miniapp('customer')
const {context,phase,message,authBusy,authPrompt}=api
const reducedMotion=ref(false),motionNotice=ref('')
const focusOpened=(ok:boolean,section:string,still:()=>boolean)=>focusVerifiedTarget(ok,section,still,reducedMotion.value)
function motionKey(){const id=context.value?.platform_user_id;return phase.value==='ready'&&isId(id)?'newpet:customer:reduce-motion:'+id:''}
watch(motionKey,key=>{motionNotice.value='';try{reducedMotion.value=!!key&&uni.getStorageSync(key)==='reduce'}catch{reducedMotion.value=false}},{flush:'sync'})
function setReducedMotion(event:unknown){
 const key=motionKey(),value=(event as {detail?:{value?:unknown}}|null)?.detail?.value
 if(!key||activeTab.value!=='me'||minePane.value!=='account'||typeof value!=='boolean')return
 motionNotice.value=''
 try{if(value)uni.setStorageSync(key,'reduce');else uni.removeStorageSync(key);reducedMotion.value=value}
 catch{motionNotice.value='本机未能保存，请重试。'}
}
const openHours=ref<S['BusinessHours']|null>(null),showHours=ref(false)
const change=appointmentActions(api,'customer')
const {busy:changeBusy,error:changeError,day:changeDay,time:changeTime,endDay:changeEndDay,endTime:changeEndTime}=change
const bookingHoursHint=computed(()=>{
 if(!openHours.value||!/^\d{4}-\d{2}-\d{2}$/.test(changeDay.value))return ''
 const day=new Date(changeDay.value+'T12:00:00Z').getUTCDay()||7
 const ranges=openHours.value.store_business_hours.filter(r=>r.weekday===day).map(r=>r.local_start+'–'+r.local_end)
 if(!ranges.length)return '门店未登记该日营业时段。'
 return '该日登记时段 '+ranges.join('、')+'；临时休业以门店实际设置为准。'
})
const cancelReview=ref(false)
let cancelReviewCurrent:(()=>boolean)|undefined
const showReschedule=ref(false),replacePets=ref(false),changePets=ref<string[]>([]),changeItems=ref<Record<string,string>>({})
const ownAppointments=ref<S['AppointmentSummary'][] >([]),apptCursor=ref<string|null>(null)
const editing=ref<S['OwnerPet']|null>(null)
const apptListError=ref('')
let apptSeq=0

const stores=ref<S['StoreBrief'][] >([]),shop=ref<S['StoreBrief'] | null>(null)
const pets=ref<S['OwnerPet'][] >([]),services=ref<S['PublicServiceItem'][] >([])
const petReadStatus=ref<'idle'|'loading'|'ready'|'failed'>('idle'),petReadFor=ref(''),bookingTried=ref(false)
const petReadState=computed(()=>phase.value==='ready' && petReadFor.value && context.value?.platform_user_id===petReadFor.value ? petReadStatus.value : 'idle')
let petReadSeq=0
const appointment=ref<S['CustomerAppointmentDetail']|null>(null)
const linkedServices=ref<string[]>([])
const ownResult=ref<S['CustomerService']|null>(null)
const resultStore=ref('')
const ownBill=ref<S['CustomerOrder']|null>(null)
const billServices=ref<string[]>([])
const currentStore=()=>shop.value?.store_id || ''
const bills=customerRecordList<S['OrderListRow']>(api,currentStore,store=>'/customer/stores/'+store+'/orders',
  readableOrderRow,r=>r.order_id,'订单')
const {rows:billRows,next:billCursor,loaded:billsLoaded,error:billListError}=bills
const ownOrderSegments=[{key:'all',label:'全部'},{key:'service',label:'服务'},{key:'product',label:'商品'}] as const
const orderKind=ref<'all'|'service'|'product'>('all'),billNames=ref<Record<string,string>>({})
const includeBill=(r:S['OrderListRow'])=>orderKind.value==='all'||(r.order_type==='product')===(orderKind.value==='product')
const shownBills=computed(()=>billRows.value.filter(includeBill))
const orderTypeName=(k:S['OrderListRow']['order_type'])=>({wash_groom:'洗护 / 美容',independent_care:'护理',boarding:'寄养',product:'商品'})[k]
function orderTitle(fact:S['CustomerOrder']){
 const label=orderTypeName(fact.order.order_type)
 if(fact.order.order_type==='product'){const i=fact.items[0];return i?i.item_name+(fact.items.length>1?' 等 '+fact.items.length+' 项':' × '+(i.confirmed_quantity??i.requested_quantity)):label}
 const petNames=orderPetTitle(fact.items.map(i=>i.pet_id),pets.value)
 const names=[...new Set(fact.items.filter(i=>!!i.service_item_id).map(i=>i.item_name))]
 const serviceTitle=fact.order.order_type==='boarding'||!names.length?label:names[0]+(names.length>1?' 等 '+names.length+' 项':'')
 return petNames?petNames+' · '+serviceTitle:serviceTitle
}
let billHeaderEpoch=0
async function loadBills(more=false){
 const viewer=context.value,actor=viewer?.platform_user_id,store=currentStore(),token=customerToken()
 const seq=++billHeaderEpoch;if(!more)billNames.value={}
 await bills.list(more)
 // The list projection deliberately has no pet name. Resolve displayed names from
 // an authorized original-order GET, never by parsing an order ID or matching another store.
 const live=()=>seq===billHeaderEpoch && phase.value==='ready' && minePane.value==='orders' && activeTab.value==='me' && context.value===viewer && !!token && customerToken()===token && currentStore()===store
 if(!actor||!store||!live()||billListError.value)return
 const pending=billRows.value.filter(r=>!billNames.value[r.order_id]).slice(-20)
 async function worker(){
  for(;pending.length&&live();){
   const r=pending.shift();if(!r)return
   try{const d=await api.call<S['CustomerOrder']>('/customer/stores/'+store+'/orders/'+r.order_id)
    if(live()&&readableOrder(d,store,r.order_id)&&d.order.order_type===r.order_type)billNames.value={...billNames.value,[r.order_id]:orderTitle(d)}
   }catch{/* Optional names may be unavailable. Keep the authorized summary, not fake zero facts. */}
  }
 }
 void Promise.all([worker(),worker()])
}
watch([context,currentStore],([c,store],[old,previous])=>{billHeaderEpoch++;billNames.value={};if(c?.platform_user_id!==old?.platform_user_id||store!==previous)orderKind.value='all'},{flush:'sync'})
const booking=appointmentSubmission(api,currentStore),appointmentPending=booking.pending
async function openInbox(){selectTab('me');minePane.value='inbox';clearPublicReturn();waitingForInbox=phase.value!=='ready';if(!waitingForInbox)await inbox.list()}
function walletOrder(id:string){const store=currentStore();if(store)void openBill(store,id)}
const products=customerProducts(api,currentStore),productPanel=ref(false)
watch(products.publicNavigation,clearPublicReturn,{flush:'sync'})
const shopRecommendations=ref<S['ProductPublic'][] >([])
let recommendationsSeq=0
async function recommend(id:string){
  const seq=++recommendationsSeq
  shopRecommendations.value=[]
  if(!id)return
  try{
    const row=await api.call<S['ProductPublicList']>('/stores/'+id+'/products?recommended=true&limit=6','GET',undefined,undefined,'')
    if(seq===recommendationsSeq && currentStore()===id)shopRecommendations.value=row.items
  }catch{/* Optional recommendations must not prevent opening the catalogue. */}
}
async function showProducts(productId?:string,restoring=false){
  if(!currentStore()||(!restoring&&shopNavigationBusy.value))return
  productPanel.value=true
  if(productId)await products.openProduct(productId,restoring)
  else await products.showProducts(restoring)
}
function closeProducts(){productPanel.value=false;products.close()}
function exitProducts(){clearPublicReturn();closeProducts()}
function visiblePublicTarget():PublicTarget|null{
  if(activeTab.value!=='home'||!productPanel.value||!currentStore())return null
  return {store:currentStore(),product:products.view.value==='product'&&isId(products.requestedProduct.value)?products.requestedProduct.value:undefined}
}
function rememberPublicReturn(){
  // Only a public navigation target, not a user's private cart, quantity,
  // note or a pending purchase. Explicit browsing changes clear this intent.
  if(!publicReturn)publicReturn=visiblePublicTarget()
}
function openAccount(){selectTab('me');if(phase.value==='ready')minePane.value='account'}
async function restorePublicReturn(expected:PublicTarget|null,revision:number){
  if(!expected || publicReturn!==expected || revision!==publicRevision || phase.value!=='ready' ||
      expected.store!==currentStore())return false
  // Consume the intent before navigating; the detail endpoint still checks
  // current product visibility and exact store. Never invoke a purchase here.
  selectTab('home')
  await showProducts(expected.product,true)
  return true
}
watch(currentStore,id=>{void recommend(id)},{flush:'sync'})
const boarding=ownBoarding(api,currentStore)
const {rows:boardingRows,row:ownStay,next:boardingNext,error:boardingError,loaded:boardingLoaded,loading:boardingLoading}=boarding
const snacks=boardingSnacks(api,currentStore,()=>ownStay.value)
const {recoveryIds:snackRecovery}=snacks
function snackOrder(id:string){if(currentStore())return openBill(currentStore(),id)}
const stayStatus={boarding:'寄养中',pending_settlement:'待结算',completed:'已完成',cancelled:'已取消'}
const stayRate=ref(''),careDay=ref(localClock().slice(0,10))
const snackFocused=computed(()=>!!(ownStay.value&&(snacks.mode.value||snacks.pending.value)))
const stayPetFacts=computed(()=>{const p=pets.value.find(p=>p.pet_id===ownStay.value?.pet_id);return p?petListFacts(p):''})
const todayCareCount=computed(()=>ownStay.value?.care_timeline.filter(e=>localClock(e.occurred_at).slice(0,10)===careDay.value).length||0)
const careOrder=computed(()=>new Map([...(ownStay.value?.care_timeline||[])].sort((a,b)=>Date.parse(b.occurred_at)-Date.parse(a.occurred_at)||b.boarding_event_id.length-a.boarding_event_id.length||b.boarding_event_id.localeCompare(a.boarding_event_id)).map((e,i)=>[e.boarding_event_id,i])))
const staySiblings=computed(()=>{const r=ownStay.value;return r?boardingRows.value.filter(v=>v.order_id===r.order_id&&v.boarding_id!==r.boarding_id&&v.pet_id!==r.pet_id):[]})
async function openSibling(id:string){if(staySiblings.value.some(s=>s.boarding_id===id)&&!snackFocused.value){petDetailReturn.value=null;await boarding.open(id)}}
let stayPriceRead=0
watch([ownStay,currentStore,api.context],async ([stay,store,subject])=>{
 const generation=++stayPriceRead;stayRate.value='';careDay.value=localClock().slice(0,10)
 if(!stay||!store||!subject)return
 if(!boardingLoaded.value&&!boardingLoading.value)void boarding.list()
 try{const bill=await api.call<S['CustomerOrder']>('/customer/stores/'+store+'/orders/'+stay.order_id)
  if(generation!==stayPriceRead||ownStay.value!==stay||subject!==api.context.value||store!==currentStore()||!readableOrder(bill,store,stay.order_id)||bill.order.order_type!=='boarding')return
  const lines=bill.items.filter(i=>i.pet_id===stay.pet_id&&i.sku_id===null&&i.service_item_id===null)
  if(lines.length===1)stayRate.value=lines[0].item_original_unit_price
 }catch{/* No unique, current, authorized daily price: leave the amount unknown. */}
},{flush:'sync'})
const petLabel=(id:string)=>pets.value.find(p=>p.pet_id===id)?.pet_name || '宠物 '+id
const inbox=messageInbox(api,currentStore,async (t,current)=>{
  if(t.store_id!==currentStore())return false
  if(t.kind==='boarding'){
    const opened=await boarding.open(t.boarding_id,current)
    if(opened&&current()){productPanel.value=false;selectTab('home');backToBoardingList.value=false;homePane.value='boarding'}
    return focusOpened(opened,'own-stay',()=>current()&&ownStay.value?.boarding_id===t.boarding_id)
  }
  if(t.kind==='order')return focusOpened(await openBill(t.store_id,t.order_id,current),'own-bill',
    ()=>current()&&ownBill.value?.order.order_id===t.order_id)
  if(t.kind==='service'){await readService(t.store_id,t.service_record_id);return focusOpened(ownResult.value?.service_record_id===t.service_record_id && resultStore.value===t.store_id,'own-service',current)}
  const opened=!!await readBack(t.appointment_id)
  if(opened&&current()){selectTab('book');bookingPane.value='detail'}
  return focusOpened(opened,'own-appointment',current)
})
const orderLabels={pending:'待处理',in_progress:'进行中',pending_settlement:'待结算',completed:'已完成',cancelled:'已取消',interrupted:'服务异常，已终止'}
const payLabels={unpaid:'未收款',paid:'已收款',waived:'已免单',partially_refunded:'部分退款',refunded:'已退款'}
let billRequest=0,fromHistory=false
const history=customerHistory(api,currentStore,async(store,id,current)=>{
  const opened=await openBill(store,id,current,true)
  return focusOpened(opened,'own-bill',()=>current()&&ownBill.value?.order.order_id===id)
},()=>{if(fromHistory){billRequest++;fromHistory=false;ownBill.value=null;billServices.value=[]}})
function clearBills(){
  bills.reset();billRequest++;fromHistory=false;ownBill.value=null;billServices.value=[]
}
async function openBill(store:string,id:string,current:()=>boolean=()=>true,historyLink=false){
  const viewer=context.value
  if(!current()||phase.value!=='ready'||!isId(viewer?.platform_user_id)||!isId(store)||currentStore()!==store||!isId(id))return false
  if(petDetailReturn.value?.order!==id)petDetailReturn.value=null
  const seq=++billRequest
  fromHistory=historyLink;ownBill.value=null;billServices.value=[]
  if(!historyLink)error.value=''
  const active=()=>seq===billRequest&&context.value===viewer&&phase.value==='ready'&&currentStore()===store&&current()
  try{
    const prefix='/customer/stores/'+store
    const {data,ids}=await api.detailWithServices<S['CustomerOrder']>(prefix+'/orders/'+id,prefix)
    if(!active())return false
    if(!readableOrder(data,store,id))throw Error('Unexpected order')
    ownBill.value=data;billServices.value=ids;selectTab('me');minePane.value='bill';return true
  }catch{if(active()&&!historyLink)error.value='暂时无法核对这笔原订单，请重试。'}
  return false
}
const resultStatus={pending:'待开始',in_progress:'服务中',completed:'已完成',cancelled:'服务异常，已终止',interrupted:'服务异常，已终止'}
const partNames={skin:'皮肤',ears:'耳朵',eyes:'眼睛',mouth:'口腔',nails:'趾甲',coat:'被毛',full_body:'全身'}
let target:{store:string,id:string}|null=null
let workbenchTarget=false, messageTarget:Extract<LaunchTarget,{kind:'message'}>|null=null
async function resumeWorkbench(){
  if(phase.value!=='ready')return
  if(workbenchTarget){
    workbenchTarget=false
    if(context.value?.staff_context)await enterWorkbench()
    else {messageTarget=null;closeProducts();selectTab('home');error.value='当前账号没有有效门店任职，已返回顾客首页。'}
  }else if(messageTarget && !messageTarget.workbench){
    const t=messageTarget;messageTarget=null
    if(t.store&&t.store!==currentStore()||!await inbox.openReference(t.id))error.value='消息已失效或不可访问，请在消息列表核对。'
  }else if(waitingForInbox && activeTab.value==='me'){waitingForInbox=false;await inbox.list()}
}
function onboarding(token=''){cancelNearby();uni.reLaunch({url:'/workbench/pages/entry/index'+(token?'?invite_token='+encodeURIComponent(token):'')})}
const switchingWorkbench=ref(false)
async function enterWorkbench(){
  // Never queue a role change for an identity that may change while loading.
  if(busy.value || authBusy.value || switchingWorkbench.value || phase.value!=='ready' || !context.value?.staff_context)return
  const t=messageTarget?.workbench?messageTarget:null
  cancelNearby();switchingWorkbench.value=true
  try{await safe(async()=>{await api.rotate('staff');messageTarget=null;await uni.reLaunch({url:'/workbench/pages/index/index'+(t?'?'+messageQuery(t):'')})})}
  finally{switchingWorkbench.value=false}
}
onLoad((options:any)=>{
  const t=launchTarget(options)
  if(t?.kind==='invite'){onboarding(t.token);return}
  if(t?.kind==='workbench')workbenchTarget=true
  if(t?.kind==='message'){messageTarget=t;workbenchTarget=t.workbench}
  if(t?.kind==='service')target={store:t.store,id:t.id}
  if(t?.kind==='workbench'||t?.kind==='message'||t?.kind==='service')selectTab('me')
})
let serviceRead=0,resultToken='',pageVisible=true
const photoEpoch=ref(0),albumPet=ref('')
const customerToken=()=>{
  try{return uni.getStorageSync('newpet:customer:token')||''}catch{return ''}
}
// The customer app may receive an employment hint. It is not a staff credential
// or a store selector. Never consume the staff-only projection for a private result.
function serviceViewerKey(){
  const user=context.value,staff=user?.staff_context
  if(!user || !isId(user.platform_user_id))return ''
  if(user.entry_mode==='customer')return staff===null?user.platform_user_id:''
  if(user.entry_mode!=='staff'||!isId(staff?.staff_id)||!isId(staff.store_id)||
    !['merchant_owner','store_staff'].includes(staff.role_key)||'row_version' in staff||'staff_display_name' in staff)return ''
  return [user.platform_user_id,staff.store_id,staff.staff_id,staff.role_key].join(':')
}
const feedIdentity=()=>pageVisible && phase.value==='ready' && petReadState.value==='ready' && serviceViewerKey() && currentStore() && customerToken()
  ?{user:context.value!.platform_user_id,store:currentStore(),token:customerToken()}:null
const feed=currentServices(api,feedIdentity,()=>pets.value)
const {rows:feedRows,busy:feedBusy,error:feedError,more:feedMore,ready:feedReady,deferred:deferredCards}=feed
const displayCurrent=computed(()=>homePane.value==='all'?feedRows.value:feedRows.value.slice(0,3))
const avatars=scopedThumbnails(),avatarURLs=avatars.urls
function dropPetFrame(id:string,event:Event){const el=event.currentTarget as {dataset?:{source?:string}}|null;avatars.drop(id,el?.dataset?.source)}
async function resolveAvatars(){
 const s=feedIdentity();if(!s){avatars.reset();return}
 const refs:ThumbnailSubject[]=pets.value.filter(p=>isId(p.pet_avatar)).map(p=>({purpose:'pet-avatar',viewer:s.user,store:s.store,resource:p.pet_id,asset:p.pet_avatar!}))
 await avatars.replace(refs,q=>{const now=feedIdentity();return !!now&&now.user===s.user&&now.store===s.store&&now.token===s.token&&pets.value.some(p=>p.pet_id===q.resource&&p.pet_avatar===q.asset)})
}
watch([currentStore,serviceViewerKey],()=>{feed.reset();avatars.reset();homePane.value='overview';minePane.value='overview'},{flush:'sync'})
watch(ownStay,row=>{if(row&&homePane.value==='boarding-list')homePane.value='boarding'},{flush:'sync'})
async function loadCurrent(){if(feedIdentity())await feed.refresh();else feed.reset()}
async function showAllCurrent(){homePane.value='all';if(feedMore.value)await feed.next()}
const backToBoardingList=ref(false)
function closeHomePane(){if(homePane.value==='boarding'&&snackFocused.value){if(snacks.busy.value)return;if(!snacks.pending.value){snacks.leaveChoice();return}}++navigationEpoch;if(restorePetHistory())return;if(homePane.value==='boarding-list'&&backToBoardingList.value){selectTab('me');minePane.value='overview';backToBoardingList.value=false;return}if(homePane.value==='boarding'&&backToBoardingList.value){homePane.value='boarding-list';return}homePane.value='overview';clearResult();void loadCurrent()}
function openMyOrders(){selectTab('me');minePane.value='orders';void loadBills()}
function openBookingDetail(){if(!appointment.value||!currentStore()||appointment.value.store_id!==currentStore())return;bookingPane.value='detail'}
function leaveOwnVisit(){if(changeBusy.value)return;if(cancelReview.value){clearCancelReview();return}if(showReschedule.value){showReschedule.value=false;changeError.value='';return}openMyAppointments()}
function openMyAppointments(){selectTab('book');bookingPane.value='appointments';void loadOwnAppointments()}
const couponReturn=ref<'overview'|'wallet'>('overview')
function returnMine(){if(minePane.value==='petHistory'){++navigationEpoch;clearPetPath();minePane.value='pets';return}if(minePane.value==='bill'&&ownBill.value?.order.order_id===petDetailReturn.value?.order&&restorePetHistory())return;if(minePane.value==='history'){minePane.value='orders';return}if(minePane.value==='bill'&&fromHistory){minePane.value='history';return}if(minePane.value==='inbox'&&inbox.opened.value){void inbox.list();return}if(minePane.value==='ledger'){minePane.value='wallet';return}if(minePane.value==='coupons'&&couponReturn.value==='wallet'){couponReturn.value='overview';minePane.value='wallet';return}if(minePane.value==='pets'&&adding.value){if(!busy.value)resetPetForm();return}if(minePane.value==='pets'&&petProfile.value){recordPetId.value='';return}if(minePane.value==='bill'){minePane.value='orders';void loadBills()}else minePane.value='overview'}
function openMineSection(id:MinePane){couponReturn.value='overview';if(id==='pets')recordPetId.value='';if(id==='boarding'){selectTab('home');backToBoardingList.value=true;homePane.value='boarding-list';void boarding.list();return}minePane.value=id;if(id==='orders')void loadBills();if(id==='inbox')void inbox.list()}
function goAddFromBooking(){if(!feedIdentity())return;resetPetForm();selectTab('me');minePane.value='pets';bookingPetOrigin.value={user:context.value!.platform_user_id,store:currentStore()};adding.value=true;scrollAfterRender('#newpet-personal-pet-editor',()=>activeTab.value==='me'&&adding.value)}
async function openCurrent(row:ServiceCard){
 const s=feedIdentity();if(!s||!feedRows.value.some(i=>i.key===row.key))return
 if(row.kind==='service'){await readService(s.store,row.id);return}
 if(row.kind==='boarding'){backToBoardingList.value=false;homePane.value='boarding';await boarding.open(row.id);return}
 selectTab('book');bookingPane.value='appointments';await readBack(row.id)
}
const photoScope=computed<PhotoScope|null>(()=>{
  const row=ownResult.value,user=context.value
  if(!isWashResult(row)||phase.value!=='ready'||!user||!serviceViewerKey()||!resultStore.value||
    resultStore.value!==currentStore()||!pets.value.some(p=>p.pet_id===row.pet_id))return null
  return {store:resultStore.value,user:user.platform_user_id,pet:row.pet_id,service:row.service_record_id,version:row.service_result_version!}
})
function currentPhoto(s:PhotoSlot){
  const scope=photoScope.value
  return !!scope&&!!resultToken&&customerToken()===resultToken&&scope.user===s.user&&scope.store===s.store&&
    scope.pet===s.pet&&scope.service===s.service&&scope.version===s.version&&
    !!ownResult.value?.media.some(m=>m.comparison_group===s.part&&m.media_stage===s.side&&m.media_asset_ref===s.asset)
}
function clearResult(){
  ++serviceRead;++photoEpoch.value;albumPet.value='';resultToken='';resultStore.value='';ownResult.value=null;viewAckFailed.value=false
}
// Explicit route to the existing owned pet profile. No media request or new
// album capability: any existing album entry still has to re-read its own parent.
function openResultPet(){
 const s=feedIdentity(),row=ownResult.value
 if(!s||!row||s.token!==resultToken||s.store!==resultStore.value||activeTab.value!=='home'||homePane.value!=='service')return
 const pet=pets.value.find(p=>p.pet_id===row.pet_id);if(!pet)return
 petDetailReturn.value=null;selectTab('me');minePane.value='pets';openPetProfile(pet)
}
function toggleAlbum(pet:string){
  const s=photoScope.value
  if(!s||s.pet!==pet)return
  if(albumPet.value===pet){albumPet.value='';return}
  void readService(s.store,s.service,pet)
}
const viewAckFailed=ref(false),viewAckKey=actionKey()
watch(serviceViewerKey,clearResult,{flush:'sync'})
async function acknowledgeResult(){
  const row=ownResult.value,store=resultStore.value, seq=serviceRead
  if(!row || row.service_customer_status!=='completed' || row.service_result_viewed===true || !row.service_result_version || !store || store!==currentStore() || !resultToken || resultToken!==customerToken())return
  const path='/customer/stores/'+store+'/service-records/'+row.service_record_id+'/viewed'
  const body={service_result_version:row.service_result_version}
  try{
    const reply=await api.call<S['Ack']>(path,'POST',body,viewAckKey([path,body]))
    if(seq===serviceRead){viewAckFailed.value=reply?.acknowledged!==true;if(!viewAckFailed.value)feed.remove('s:'+row.service_record_id)}
  }catch(e){if(seq===serviceRead)viewAckFailed.value=true}
}
async function readService(store:string,id:string,forAlbumPet?:string,expected?:{pet:string,order:string}){
  if(!expected&&!forAlbumPet&&petDetailReturn.value?.id!==id)petDetailReturn.value=null
  clearResult()
  const seq=serviceRead,user=serviceViewerKey(),token=customerToken(),nav=navigationEpoch
  const current=()=>pageVisible&&nav===navigationEpoch&&seq===serviceRead&&phase.value==='ready'&&user===serviceViewerKey()&&
    !!token&&customerToken()===token&&currentStore()===store&&(!expected||petProfile.value?.pet_id===expected.pet)
  if(!isId(store)||!isId(id)||!user||!current())return
  error.value=''
  try{
    const row=await api.call<S['CustomerService']>('/customer/stores/'+store+'/service-records/'+id)
    if(!current())return
    if(!row||row.service_record_id!==id||!isId(row.pet_id)||!isId(row.order_id)||currentResultState(row)==='invalid'||
      !Object.prototype.hasOwnProperty.call(resultStatus,row.service_customer_status)||!Array.isArray(row.media)||
      (['pending','cancelled','interrupted'].includes(row.service_customer_status)&&
        (row.media.length!==0||row.service_summary!==null||row.service_result_version!==null))||
      !pets.value.some(p=>p.pet_id===row.pet_id)||(expected&&(row.pet_id!==expected.pet||row.order_id!==expected.order))||(forAlbumPet&&(row.pet_id!==forAlbumPet||!isWashResult(row)))){
      error.value='这条服务记录暂不可查看。';return
    }
    resultToken=token;resultStore.value=store;albumPet.value=forAlbumPet||'';ownResult.value=row
    if(!forAlbumPet){productPanel.value=false;activeTab.value='home';homePane.value='service'}
    await nextTick()
    if(current()&&!forAlbumPet)await acknowledgeResult()
  }catch{if(current())error.value='这条服务记录暂不可查看，请重试。'}
}
async function openTargetService(){
  if(!pageVisible||!target||phase.value!=='ready'||currentStore()!==target.store)return
  const t=target;target=null;await readService(t.store,t.id)
}
const day=ref(''),time=ref(''),endDay=ref(''),endTime=ref(''),note=ref('')
const bookingHours=computed(()=>{
 const h=openHours.value;if(!h)return '营业时间暂未读取 · 北京时间'
 const date=day.value||localClock().slice(0,10),n=new Date(date+'T00:00:00Z').getUTCDay()
 const spans=h.store_business_hours.filter(w=>w.weekday===(n||7)).map(w=>w.local_start.slice(0,5)+' 至 '+w.local_end.slice(0,5))
 const changed=h.store_temporary_closures.some(c=>localClock(c.starts_at).slice(0,10)<=date&&localClock(c.ends_at).slice(0,10)>=date)
 return (day.value?'':'今日')+(spans.length?'营业时间 '+spans.join('、'):'未设置营业时段')+(changed?' · 当日含临时关闭，以门店核验为准':'')+' · 北京时间'
})
const petName=ref(''),petType=ref('dog'),breed=ref(''),kind=ref<S['AppointmentType']>('wash'),adding=ref(false),busy=ref(false),error=ref('')
const selected=ref<string[]>([]),choices=ref<Record<string,string>>({})
const speciesName:Record<string,string>={dog:'狗',cat:'猫',other:'其他'}
const types:Record<string,string>={wash:'洗护',groom:'美容',boarding:'寄养'}
const options=computed(()=>services.value.filter(s=>s.service_category===kind.value))
const chosen=computed(()=>pets.value.filter(p=>selected.value.includes(p.pet_id)))
const bookingFailure=ref('')
const bookingServerErrorHere=computed(()=>!!bookingFailure.value && error.value===bookingFailure.value &&
  activeTab.value==='book' && phase.value==='ready' && !!shop.value && !appointmentPending.value)
function clearBookingFailure(){
  if(bookingFailure.value && error.value===bookingFailure.value)error.value=''
  bookingFailure.value=''
}
watch([day,time,endDay,endTime,kind,selected,choices,currentStore],clearBookingFailure,{deep:true,flush:'sync'})

// Explain only the first field that prevents the original submission. Business
// hours, temporary closures, time windows and service eligibility remain authoritative on the API.
const bookingFieldIssue=computed(()=>{
  if(!shop.value)return '请先选择预约门店。'
  if(petReadState.value==='failed')return '宠物档案尚未读取成功，请重新加载宠物。'
  if(petReadState.value!=='ready')return '请等待宠物档案读取完成。'
  if(!pets.value.length)return '还没有添加宠物，请先添加宠物。'
  if(!chosen.value.length)return '请选择本次预约的宠物。'
  if(!day.value)return '请选择到店日期。'
  if(!time.value)return '请选择到店时间。'
  if(kind.value!=='boarding' && !options.value.length)return '本店暂无可预约的'+types[kind.value]+'项目，请切换预约类型或门店。'
  if(kind.value!=='boarding' && chosen.value.some(p=>!options.value.some(s=>s.service_item_id===choices.value[p.pet_id])))return '请为每只已选宠物选择服务项目。'
  if(kind.value==='boarding' && !endDay.value)return '请选择离店日期。'
  if(kind.value==='boarding' && !endTime.value)return '请选择离店时间。'
  return ''
})
const revisionServices=computed(()=>services.value.filter(s=>s.service_category===appointment.value?.appointment_type))
const revisedPets=computed(()=>pets.value.filter(p=>changePets.value.includes(p.pet_id)))
const apptEditable=computed(()=>!!appointment.value && ['pending','confirmed','awaiting_customer','awaiting_store'].includes(appointment.value.appointment_status))
function revisionLabel(id:string){
  const key=changeItems.value[id]
  return revisionServices.value.find(s=>s.service_item_id===key)?.service_item_name || (key?'保留原项目':'选择项目')
}
function beginReschedule(){
  const row=appointment.value
  if(!row)return
  showReschedule.value=!showReschedule.value
  if(showReschedule.value){
    change.setDates(row);replacePets.value=false;changePets.value=row.items.map(x=>x.pet_id)
    changeItems.value=Object.fromEntries(row.items.filter(x=>x.service_item_id).map(x=>[x.pet_id,x.service_item_id!]))
  }
}
async function appointmentAction(action:string){
  const row=appointment.value
  if(!row)return
  let items: {pet_id:string,service_item_id?:string}[]|undefined
  if(action==='reschedule-proposals' && replacePets.value){
    if(!changePets.value.length || (row.appointment_type!=='boarding' && changePets.value.some(p=>!changeItems.value[p]))){
      changeError.value='请选择宠物及对应服务项目。';return
    }
    items=changePets.value.map(p=>({pet_id:p,...(row.appointment_type==='boarding'?{}:{service_item_id:changeItems.value[p]})}))
  }
  const view=readBackSeq,user=context.value?.platform_user_id
  const sameOwner=()=>phase.value==='ready' && context.value?.platform_user_id===user && currentStore()===row.store_id
  const current=()=>view===readBackSeq && appointment.value===row && sameOwner()
  await change.submit(row,row.store_id,action,current,async()=>{
    // Optional device storage may still point at another appointment.
    await readBack(row.appointment_id)
    if(sameOwner())await loadOwnAppointments()
  },items)
}
function clearCancelReview(){cancelReviewCurrent=undefined;cancelReview.value=false}
function beginCancelReview(){
  const row=appointment.value,user=context.value?.platform_user_id,view=readBackSeq,version=row?.appointment_version
  if(!row||!user||!apptEditable.value||changeBusy.value||showReschedule.value||phase.value!=='ready'||currentStore()!==row.store_id||activeTab.value!=='book'||bookingPane.value!=='detail')return
  cancelReviewCurrent=()=>row===appointment.value && view===readBackSeq && version===row.appointment_version && phase.value==='ready' &&
    context.value?.platform_user_id===user && currentStore()===row.store_id && activeTab.value==='book' && bookingPane.value==='detail' && apptEditable.value
  cancelReview.value=true
}
watch([currentStore,phase,()=>context.value?.platform_user_id,appointment,activeTab,bookingPane],clearCancelReview,{flush:'sync'})
let pendingCancelModal:(()=>boolean)|undefined
async function cancelAppointment(){
  const row=appointment.value,review=cancelReviewCurrent
  if(!row || !review || !cancelReview.value || !review() || changeBusy.value || pendingCancelModal===review)return
  pendingCancelModal=review
  try{
    const decision=await uni.showModal({title:'取消这笔预约？',content:displayTime(row.confirmed_start_at||row.requested_start_at)+' · '+row.items.map(i=>petLabel(i.pet_id)).join('、')+'。取消后原预约与正在协商的改期建议都会终止。',confirmText:'确认取消',cancelText:'再想想'})
    if(decision.confirm && review===cancelReviewCurrent && review() && !changeBusy.value)await appointmentAction('cancel')
  }finally{if(pendingCancelModal===review)pendingCancelModal=undefined}
}
async function loadOwnAppointments(more=false){
  const store=currentStore(),user=context.value?.platform_user_id,cursor=more?apptCursor.value:null
  if(!store || !user || phase.value!=='ready' || (more && !cursor))return
  const seq=++apptSeq
  const current=()=>seq===apptSeq && context.value?.platform_user_id===user && currentStore()===store && phase.value==='ready'
  apptListError.value=''
  try{
    const page=await api.call<S['AppointmentList']>('/customer/stores/'+store+'/appointments'+(cursor?'?cursor='+encodeURIComponent(cursor):''))
    if(!current())return
    if(!readableAppointmentList(page,store,cursor))throw new Error('Invalid appointment list')
    const rows=more?[...ownAppointments.value,...page.items]:page.items
    if(new Set(rows.map(row=>row.appointment_id)).size!==rows.length)throw new Error('Duplicate appointment')
    ownAppointments.value=rows;apptCursor.value=page.next_cursor
  }catch{if(current())apptListError.value='暂时无法核对本店预约，请重新查看。'}
}
const petSex=ref(''),petBirth=ref(''),recordPetId=ref(''),recordActor=ref('')
const petProfile=computed(()=>phase.value==='ready' && recordActor.value===context.value?.platform_user_id?pets.value.find(p=>p.pet_id===recordPetId.value):undefined)
// Temporary in-memory navigation state only. No history/credential is written to storage.
const historySubject=()=>{
 const id=feedIdentity(),pet=petProfile.value
 return id&&pet&&activeTab.value==='me'&&minePane.value==='petHistory'?{...id,pet:pet.pet_id}:null
}
const petRecords=petHistory(api,historySubject),petOpening=ref(false),petOpenError=ref('')
const petDetailReturn=ref<{user:string,store:string,token:string,pet:string,order:string,kind:PetHistoryRow['kind'],id:string}|null>(null)
let petOpenSeq=0
function clearPetPath(){++petOpenSeq;petOpening.value=false;petOpenError.value='';petDetailReturn.value=null;petRecords.reset()}
watch([currentStore,serviceViewerKey,recordPetId,phase],clearPetPath,{flush:'sync'})
function openPetHistory(pet:string){
 if(activeTab.value!=='me'||minePane.value!=='pets'||petProfile.value?.pet_id!==pet||!feedIdentity())return
 clearPetPath();minePane.value='petHistory';void petRecords.load()
}
function reloadPetHistory(){petOpenError.value='';void petRecords.load()}
function restorePetHistory(){
 const r=petDetailReturn.value,s=feedIdentity()
 if(!r)return false
 petDetailReturn.value=null
 const fromOriginal=activeTab.value==='me'&&minePane.value==='bill'&&ownBill.value?.order.order_id===r.order
 const fromService=activeTab.value==='home'&&homePane.value==='service'&&r.kind==='service'&&ownResult.value?.service_record_id===r.id
 const fromStay=activeTab.value==='home'&&homePane.value==='boarding'&&r.kind==='boarding'&&ownStay.value?.boarding_id===r.id
 if(!(fromOriginal||fromService||fromStay)||!s||s.user!==r.user||s.store!==r.store||s.token!==r.token||petProfile.value?.pet_id!==r.pet)return false
 clearResult();activeTab.value='me';minePane.value='petHistory';petOpenError.value='';void petRecords.restoreLoaded();return true
}
async function openPetRecord(r:PetHistoryRow){
 const s=historySubject()
 if(!s||petOpening.value||r.pet!==s.pet||!petRecords.rows.value.some(x=>x.kind===r.kind&&x.id===r.id&&x.order===r.order&&x.pet===s.pet))return
 const n=++petOpenSeq,same=()=>{const f=feedIdentity();return n===petOpenSeq&&!!f&&f.store===s.store&&f.token===s.token&&f.user===s.user&&petProfile.value?.pet_id===s.pet}
 const onList=()=>same()&&activeTab.value==='me'&&minePane.value==='petHistory'
 petOpening.value=true;petOpenError.value=''
 try{
  if(r.kind==='service'){
   await readService(s.store,r.id,undefined,{pet:r.pet,order:r.order})
   if(!same())return
   if(ownResult.value?.service_record_id!==r.id||ownResult.value.pet_id!==s.pet||ownResult.value.order_id!==r.order)throw Error('record')
  }else{
   const ok=await boarding.open(r.id,onList);if(!onList())return
   if(!ok||ownStay.value?.boarding_id!==r.id||ownStay.value.pet_id!==s.pet||ownStay.value.order_id!==r.order)throw Error('stay')
   productPanel.value=false;backToBoardingList.value=false;activeTab.value='home';homePane.value='boarding'
  }
  petDetailReturn.value={...s,order:r.order,kind:r.kind,id:r.id}
 }catch{if(onList())petOpenError.value='暂时不能核对所选宠物的这次服务。'}
 finally{if(n===petOpenSeq)petOpening.value=false}
}
// Calendar months in the store's business timezone. Missing, invalid or future birthdays produce no age.
function petAge(birth:string|null,today=new Date()){
 if(!birth||!/^\d{4}-\d{2}-\d{2}$/.test(birth))return ''
 const b=new Date(birth+'T00:00:00Z');if(!Number.isFinite(b.getTime())||b.toISOString().slice(0,10)!==birth)return ''
 const date=new Date(today.getTime()+8*3600000)
 if(date.toISOString().slice(0,10)<birth)return ''
 const months=(date.getUTCFullYear()-b.getUTCFullYear())*12+date.getUTCMonth()-b.getUTCMonth()-(date.getUTCDate()<b.getUTCDate()?1:0)
 return months<1?'未满 1 个月':months<12?months+' 个月':Math.floor(months/12)+' 岁'
}
function petListFacts(p:S['OwnerPet']){return [speciesName[p.pet_type],p.pet_breed,p.pet_sex,petAge(p.pet_birth_date)].filter(Boolean).join(' · ')}
function openPetProfile(pet:S['OwnerPet']){if(!context.value||phase.value!=='ready'||!pets.value.some(p=>p.pet_id===pet.pet_id))return;recordActor.value=context.value.platform_user_id;recordPetId.value=pet.pet_id}
let petFormEpoch=0
function editPet(row:S['OwnerPet']){
  ++petFormEpoch;bookingPetOrigin.value=null
  editing.value=row;adding.value=true;petSex.value=row.pet_sex || '';petBirth.value=row.pet_birth_date || '';petName.value=row.pet_name;petType.value=row.pet_type;breed.value=row.pet_breed || ''
}
function resetBookingDraft(){bookingNoteOpen.value=false;
  bookingTried.value=false;bookingPetOrigin.value=null
  selected.value=[];choices.value={};note.value='';kind.value='wash';day.value='';time.value='';endDay.value='';endTime.value=''
  showReschedule.value=false;replacePets.value=false;changePets.value=[];changeItems.value={}
  changeDay.value='';changeTime.value='';changeEndDay.value='';changeEndTime.value=''
}
function clearPetTarget(){
  ++petFormEpoch
  bookingPetOrigin.value=null;editing.value=null;petSex.value='';petBirth.value='';petName.value='';breed.value='';petType.value='dog'
}
function resetPetForm(){if(adding.value)adding.value=false;else clearPetTarget()}
// Explicit close/abandon ends the previous edit. Temporary onHide/onShow never changes adding.
watch(adding,open=>{if(!open)clearPetTarget();else ++petFormEpoch},{flush:'sync'})
function scrollAfterRender(selector:string,stillHere:()=>boolean){
  void nextTick(()=>{
    if(stillHere() && typeof uni.pageScrollTo==='function'){
      uni.pageScrollTo({selector,duration:0,fail:()=>{ /* Anchor scrolling is optional; the tab and editor are already open. */ }})
    }
  })
}
function openBookingPetForm(){
  const user=context.value?.platform_user_id,store=currentStore()
  if(!user || !store || phase.value!=='ready' || activeTab.value!=='book' || busy.value || appointmentPending.value
      || petReadState.value!=='ready' || pets.value.length)return
  resetPetForm();selectTab('me');minePane.value='pets';bookingPetOrigin.value={user,store};adding.value=true;error.value=''
  scrollAfterRender('#newpet-personal-pet-editor',()=>activeTab.value==='me' && !!bookingPetOrigin.value && adding.value)
}
function retryBookingPets(){return safe(async()=>{await loadPrivate()})}
const petKey=actionKey()
let shopLoad=0,catalogLoad=0,loadedUser='',requestedShop=''
const storeChooser=ref(false),storeBarrier=ref<''|'target'|'recent'>(''),storeSelecting=ref(false),storeListBusy=ref(false),storeListError=ref('')
let chooserRead=0,selectionSeq=0,barrierSubject=''
const validStores=(items:S['StoreBrief'][])=>Array.isArray(items)&&items.every(s=>isId(s?.store_id)&&typeof s.store_name==='string'&&!!s.store_name.trim()&&typeof s.store_address==='string')&&new Set(items.map(s=>s.store_id)).size===items.length
async function openStoreChooser(){
 if(storeSelecting.value)return
 cancelNearby()
 const n=++chooserRead,who=storeSubject();storeChooser.value=true;storeListBusy.value=true;storeListError.value=''
 try{const list=await api.all<S['StoreBrief']>('/stores');if(n!==chooserRead||!storeChooser.value||who!==storeSubject())return
  if(!validStores(list))throw Error('stores');stores.value=list
 }catch{if(n===chooserRead&&storeChooser.value&&who===storeSubject()){stores.value=[];storeListError.value='暂时不能核对可选门店，请重试。'}}
 finally{if(n===chooserRead)storeListBusy.value=false}
}
function closeStoreChooser(){if(storeBarrier.value||storeSelecting.value)return;chooserRead++;storeChooser.value=false;storeListBusy.value=false;storeListError.value=''}
async function pickListedStore(id:string){
 if(!storeChooser.value||storeListBusy.value||storeSelecting.value||!isId(id))return
 const i=stores.value.findIndex(s=>s.store_id===id);if(i<0)return
 await chooseStore({detail:{value:i}})
}

// Public store data is not a credential. Its in-memory selection still belongs
// to the viewer who chose or loaded it. Only an explicit guest gesture may carry
// a store across the next login; a previous customer's preference may not.
let shopSubject='',guestSelection=''
let guestHandoff:{subject:string,store:string}|null=null
const storeSubject=()=>context.value?.platform_user_id||''
// Guest public browsing stays open. A login/store hand-off can replace the public
// catalogue (and current store); only offer navigation again in the verified store.
const shopNavigationBusy=computed(()=>busy.value||authBusy.value||!shop.value||phase.value==='checking'||shopSubject!==storeSubject())
function serviceLabel(pet:string){
  const item=options.value.find(s=>s.service_item_id===choices.value[pet])
  return item ? item.service_item_name+'　¥'+item.reference_price : '选择服务项目'
}
function setType(e:any){const type=(['wash','groom','boarding'] as const)[Number(e.detail.value)];if(type){kind.value=type;choices.value={}}}
async function loadShop(id:string,allow?:()=>boolean,pin?:S['StoreBrief']){
  const previous=shop.value?.store_id || requestedShop
  requestedShop=id
  if(previous!==id){
    if(previous){resetBookingDraft();resetPetForm()}
    closeProducts();boarding.reset();inbox.reset();clearBills();clearResult();apptSeq++;apptListError.value='';apptCursor.value=null;ownAppointments.value=[]
    if(previous || (appointment.value && appointment.value.store_id!==id)){readBackSeq++;appointment.value=null;linkedServices.value=[]}
  }
  const version=++shopLoad,subject=storeSubject()
  shop.value=null;services.value=[];openHours.value=null;choices.value={}
  const [store,items,hours]=await Promise.all([api.call<S['StoreBrief']>('/stores/'+id),
    api.all<S['PublicServiceItem']>('/stores/'+id+'/appointment-services'),api.call<S['BusinessHours']>('/stores/'+id+'/business-hours')])
  if(version===shopLoad&&subject===storeSubject()&&(!allow||allow())){if(!validStores([store])||store.store_id!==id||pin&&(store.store_address!==pin.store_address||store.store_gcj02_latitude!==pin.store_gcj02_latitude||store.store_gcj02_longitude!==pin.store_gcj02_longitude))throw Error('门店资料尚未核对。');shop.value=store;shopSubject=subject;services.value=items;openHours.value=hours}
}
function rememberedStore(){
  const user=context.value?.platform_user_id
  if(!isId(user))return ''
  try{const saved=uni.getStorageSync('newpet:customer:last-store:'+user);return isId(saved)?saved:''}catch{return ''}
}
async function chooseStore(e:any){
 const raw=e?.detail?.value
 if(storeSelecting.value||!(typeof raw==='number'&&Number.isSafeInteger(raw)&&raw>=0||typeof raw==='string'&&/^(0|[1-9][0-9]*)$/.test(raw)))return
 const id=stores.value[Number(raw)]?.store_id,subject=storeSubject(),user=context.value?.platform_user_id
 if(!isId(id))return
 cancelNearby()
 const seq=++selectionSeq;storeSelecting.value=true;storeListError.value=''
 try{
    target=null;messageTarget=null;workbenchTarget=false;clearPublicReturn();++catalogLoad;guestHandoff=null
    await loadShop(id)
    if(seq!==selectionSeq||subject!==storeSubject()||id!==currentStore())return
    const fromBarrier=!!storeBarrier.value
    storeBarrier.value='';storeChooser.value=false;storeListBusy.value=false;chooserRead++;error.value=''
    if(fromBarrier)selectTab('home')
    else if(activeTab.value==='book')bookingPane.value=!services.value.length&&!appointmentPending.value?'unavailable':'form'
    if(!user&&!storeSubject())guestSelection=id
    if(isId(user)&&user===context.value?.platform_user_id){
      if(activeTab.value==='home')void loadCurrent();void resolveAvatars()
      try{uni.setStorageSync('newpet:customer:last-store:'+user,id)}catch{/* Optional per-customer public choice. */}
    }
 }catch{if(seq===selectionSeq&&subject===storeSubject()){storeChooser.value=true;storeListError.value='该门店资料暂不可用，请重新读取可选门店。';error.value=storeListError.value}}
 finally{if(seq===selectionSeq)storeSelecting.value=false}
}
function receipt(){return 'newpet:customer:last-appointment:'+context.value?.platform_user_id}
function lastAppointment(){
  try{return uni.getStorageSync(receipt())}catch{return null}
}
// Failed details retain only their same-store reference. A reference is not a submission receipt.
const submittedId=ref('')
const submittedPending=computed(()=>appointment.value?.appointment_status==='pending')
const detailRetry=ref<{store:string,id:string}|null>(null)
watch([currentStore,phase,()=>context.value?.platform_user_id],()=>{
  submittedId.value='';detailRetry.value=null
},{flush:'sync'})
function clearAppointmentDetail(){
  appointment.value=null;linkedServices.value=[];showReschedule.value=false;changeError.value=''
}
let readBackSeq=0
if(getCurrentScope())onScopeDispose(()=>{readBackSeq++})
async function readBack(apptId?:string){
  const user=context.value?.platform_user_id
  if(!user || phase.value!=='ready')return false
  const target=apptId?{store:currentStore(),id:apptId}:detailRetry.value ||
    (submittedId.value?{store:currentStore(),id:submittedId.value}:lastAppointment())
  if(!isId(target?.store) || !isId(target?.id) || (requestedShop && requestedShop!==target.store))return false
  const store=target.store,id=target.id
  const seq=++readBackSeq
  const current=()=>seq===readBackSeq && phase.value==='ready' && context.value?.platform_user_id===user
    && (!requestedShop || requestedShop===store)
  if(submittedId.value!==id)submittedId.value=''
  detailRetry.value=null
  clearAppointmentDetail()
  try{
    const {data:detail,ids}=await api.detailWithServices<S['CustomerAppointmentDetail']>('/customer/stores/'+store+'/appointments/'+id,'/customer/stores/'+store)
    if(current() && detail?.store_id===store && detail.appointment_id===id && readableAppointment(detail)){
      appointment.value=detail;linkedServices.value=ids;if(apptId && activeTab.value==='book' && bookingPane.value==='appointments')bookingPane.value='detail'
      try{uni.setStorageSync(receipt(),{store,id})}catch{/* Optional last-opened reference must not invalidate a verified detail. */}
      return true
    }
  }catch{/* All detail failures leave the same read-only fallback; do not display raw replies. */}
  if(current())detailRetry.value={store,id}
  return false
}
async function loadPrivate(){
  const id=context.value?.platform_user_id
  if(!id || phase.value!=='ready')return
  if(id!==loadedUser){
    pets.value=[];selected.value=[];petName.value='';breed.value='';note.value='';choices.value={};loadedUser=id
  }
  const seq=++petReadSeq,token=customerToken()
  const current=()=>seq===petReadSeq && phase.value==='ready' && id===context.value?.platform_user_id && token===customerToken()
  petReadFor.value=id;petReadStatus.value='loading'
  try{
    const rows=await api.all<S['OwnerPet']>('/customer/pets')
    if(!current())return
    pets.value=rows;petReadStatus.value='ready'
  }catch(e){
    if(!current())return
    pets.value=[];petReadStatus.value='failed';throw e
  }
  await readBack();await openTargetService();if(activeTab.value==='home' && homePane.value==='overview')void loadCurrent();void resolveAvatars()
}
async function safe(task:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=''
  try{await task()}catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
const geoBusy=ref(false),geoNotice=ref(''),catalogReady=ref(false)
let geoGeneration=0,geoAutoTried=false
function cancelNearby(){++geoGeneration;geoBusy.value=false;geoNotice.value=''}
function resetNearbyIdentity(){cancelNearby();geoAutoTried=false}
watch([phase,()=>context.value?.platform_user_id],resetNearbyIdentity,{flush:'sync'})
const geoPinsAvailable=computed(()=>stores.value.some(s=>validPoint(s.store_gcj02_latitude,s.store_gcj02_longitude)))
async function findNearby(explicit:boolean){
 if(!catalogReady.value||!geoPinsAvailable.value||geoBusy.value||!pageVisible||shop.value||storeChooser.value||storeBarrier.value||
    target||messageTarget||workbenchTarget||publicReturn||activeTab.value!=='home'||rememberedStore()||switchingWorkbench.value)return
 if(!explicit&&geoAutoTried)return
 geoAutoTried=true
 const seq=++geoGeneration,version=catalogLoad,nav=navigationEpoch,who=storeSubject(),auth=phase.value,bearer=customerToken()
 const live=()=>seq===geoGeneration && version===catalogLoad && nav===navigationEpoch && pageVisible && !shop.value && !storeChooser.value &&
   !storeBarrier.value && !target && !messageTarget && !workbenchTarget && !publicReturn && !switchingWorkbench.value &&
   activeTab.value==='home' && who===storeSubject() && auth===phase.value && bearer===customerToken()
 geoBusy.value=true;geoNotice.value=''
 try{
  // Only the public catalog crosses the network. An explicit retry also gets an up-to-date list.
  const list=explicit?await api.all<S['StoreBrief']>('/stores'):stores.value
  if(!live())return
  if(!validStores(list))throw Error('directory')
  if(explicit)stores.value=list
  if(!list.some(s=>validPoint(s.store_gcj02_latitude,s.store_gcj02_longitude))){geoNotice.value='暂无已核验位置的门店，可手动选店。';return}
  const result=await locateStore(list,explicit,live)
  if(!live())return
  if(result.kind!=='found'){
    geoNotice.value=result.kind==='cancelled'?'':result.kind==='outside'?'5 公里内暂无已核验位置的门店，可手动选店。':result.kind==='ambiguous'?'多家门店距离相同，请手动选择。':'未能取得可靠位置，请手动选店，或稍后重试。'
    return
  }
  const candidate=list.find(s=>s.store_id===result.id)!
  await loadShop(candidate.store_id,live,candidate)
  if(seq===geoGeneration && currentStore()===candidate.store_id && storeSubject()===who){
    geoNotice.value='已按当前位置选择 5 公里内最近的门店。'
    if(phase.value==='ready'){void loadCurrent();void resolveAvatars()}
  }
 }catch{if(live())geoNotice.value='门店资料或位置未能核实，请重试或手动选店。'}
 finally{if(seq===geoGeneration)geoBusy.value=false}
}

async function restoreCatalog(){
  cancelNearby();catalogReady.value=false
  const version=++catalogLoad,subject=storeSubject()
  const same=()=>version===catalogLoad&&subject===storeSubject()
  if(guestHandoff?.subject!==subject)guestHandoff=null
  if(subject && !shopSubject && guestSelection && guestSelection===shop.value?.store_id){
    guestHandoff={subject,store:guestSelection};guestSelection=''
  }
  const carryGuest=guestHandoff?.store||''
  if(shopSubject!==subject){
    // Clear the old selection before I/O. Offline or obsolete responses cannot
    // re-display another user's store. Valid preferences are read only by subject.
    if(shopSubject)closeProducts()
    ++shopLoad;shop.value=null;requestedShop='';services.value=[];openHours.value=null
    resetBookingDraft();resetPetForm();clearBills();boarding.reset();inbox.reset();clearResult()
  }
  const list=await api.all<S['StoreBrief']>('/stores')
  if(!same())return false
  if(!validStores(list))throw Error('可用门店列表暂未核实。')
  stores.value=list;catalogReady.value=true
  const explicit=target?.store||messageTarget?.store||publicReturn?.store
  const available=(id?:string)=>list.find(s=>s.store_id===id)?.store_id
  if(storeBarrier.value==='recent'&&barrierSubject!==subject){storeBarrier.value='';storeChooser.value=false}
  const previous=rememberedStore()
  const invalidTarget=!!explicit&&!available(explicit),expired=!explicit&&!carryGuest&&!!previous&&!available(previous)
  if(invalidTarget||expired||storeBarrier.value){
    if(invalidTarget||expired){storeBarrier.value=invalidTarget?'target':'recent';barrierSubject=subject}
    target=null;messageTarget=null;workbenchTarget=false;clearPublicReturn()
    ++shopLoad;requestedShop='';shop.value=null;services.value=[];openHours.value=null
    resetBookingDraft();resetPetForm();clearBills();boarding.reset();inbox.reset();clearResult()
    ++readBackSeq;appointment.value=null;linkedServices.value=[];apptSeq++;ownAppointments.value=[];apptCursor.value=null
    storeChooser.value=true;storeListBusy.value=false;storeListError.value='';shopSubject=subject;error.value='';return true
  }
  const id=available(explicit)||available(carryGuest)||
    (shopSubject===subject&&available(shop.value?.store_id))||available(rememberedStore())
  if(id)await loadShop(id);else{++shopLoad;shop.value=null;requestedShop='';services.value=[];openHours.value=null;shopSubject=subject;if(!explicit)void findNearby(false)}
  if(!same())return false
  if(subject){guestSelection='';guestHandoff=null}
  return true
}
async function refresh(){
  error.value=''
  const visible=visiblePublicTarget(), expected=publicReturn, revision=publicRevision
  try{
    await api.boot();if(!await restoreCatalog())return
    await loadPrivate();await openTargetService()
    if(await restorePublicReturn(expected,revision))return
    // A foreground refresh may reset the product composable even for a
    // restricted/guest viewer. Re-read its visible public detail only when
    // the user hasn't navigated away or changed the store.
    if(revision===publicRevision && visible && activeTab.value==='home' && visible.store===currentStore())
      await showProducts(visible.product,true)
  }catch(e){error.value=(e as Error).message}
}
async function afterIdentity(){
  const expected=publicReturn,revision=publicRevision
  if(phase.value==='phone'||phase.value==='rebind'){
    if(shopSubject!==storeSubject()||!shop.value){if(!await restoreCatalog())return}
    if(expected && publicReturn===expected && revision===publicRevision && activeTab.value==='home' &&
        expected.store===currentStore() && (!productPanel.value || (expected.product
          ? products.view.value!=='product'||products.product.value?.product_id!==expected.product
          : products.view.value!=='catalog')))
      await showProducts(expected.product,true)
    return
  }
  if(phase.value!=='ready'||!storeSubject())return
  if(shopSubject!==storeSubject()||!shop.value){if(!await restoreCatalog())return}
  await loadPrivate()
  if(await restorePublicReturn(expected,revision))return
  if(revision===publicRevision && productPanel.value && currentStore() && activeTab.value==='home')await products.showProducts(true)
}
async function login(){await safe(async()=>{rememberPublicReturn();await api.login();await afterIdentity()});await resumeWorkbench()}
async function enterPhone(mobile:string,prompt:number){await safe(async()=>{await api.enterPhone(mobile,prompt);await afterIdentity()})}
async function phone(code?:string,errMsg?:string,prompt?:number){await safe(async()=>{await api.phone(code,errMsg,prompt);await afterIdentity()});await resumeWorkbench()}
async function rebind(){await safe(async()=>{await api.rebind();await afterIdentity()});await resumeWorkbench()}
async function signOut(){
  clearResult();closeProducts()
  await safe(async()=>{
    await api.logout()
    if(phase.value==='login'){
      selectionSeq++;chooserRead++;storeBarrier.value='';storeChooser.value=false;storeListBusy.value=false;storeSelecting.value=false;storeListError.value=''
      target=null;messageTarget=null;workbenchTarget=false;guestSelection='';guestHandoff=null;clearPublicReturn();selectTab('home')
      await restoreCatalog()
    }
  })
}
watch(phase,(p,previous)=>{
  if(p==='login' && previous!=='login'){
    // An expired/revoked session may not transfer its old store preference
    // to another user. Explicit public/launch/inbox targets may be revalidated;
    // an explicit logout clears them too.
    guestSelection='';guestHandoff=null
  }
  if(p!=='ready'){feed.reset();avatars.reset();recordPetId.value='';recordActor.value='';homePane.value='overview';minePane.value='overview';bookingPane.value='form';++petReadSeq;petReadFor.value='';petReadStatus.value='idle';boarding.reset();inbox.reset();readBackSeq++;clearBills();resetPetForm();resetBookingDraft();apptSeq++;apptListError.value='';ownAppointments.value=[];apptCursor.value=null;clearResult();pets.value=[];appointment.value=null;linkedServices.value=[]}
},{flush:'sync'})
function savePet(){return safe(async()=>{
  const user=context.value?.platform_user_id,token=customerToken(),store=currentStore(),origin=bookingPetOrigin.value
  if(!user || !token || phase.value!=='ready')throw new Error('请重新登录后管理宠物。')
  const same=()=>phase.value==='ready' && context.value?.platform_user_id===user && customerToken()===token
  const body={pet_name:petName.value.trim(),pet_type:petType.value,...(breed.value.trim()?{pet_breed:breed.value.trim()}:{})}
  if(!body.pet_name)throw new Error('请填写宠物昵称。')
  const row=editing.value, formEpoch=petFormEpoch
  const payload=row?{...body,row_version:row.row_version,pet_breed:breed.value.trim() || null,
    ...(petSex.value.trim()!==(row.pet_sex || '')?{pet_sex:petSex.value.trim() || null}:{}),
    ...(petBirth.value!==(row.pet_birth_date || '')?{pet_birth_date:petBirth.value || null}:{})}:body
  const path='/customer/pets'+(row?'/'+row.pet_id:'')
  const pet=await api.call<S['OwnerPet']>(path,row?'PATCH':'POST',payload,petKey([path,payload]))
  if(!same())return
  if(!isId(pet?.pet_id)||(row&&pet.pet_id!==row.pet_id))throw new Error('无法核实宠物保存结果，请刷新宠物档案后再操作。')
  if(petFormEpoch!==formEpoch){
    // A valid old receipt refreshes the owned list, not a newer form, its booking draft or selected pet.
    petKey([path,payload],true);await loadPrivate();return
  }
  const back=!!origin && bookingPetOrigin.value===origin && !row && activeTab.value==='me' && origin.user===user && origin.store===store && currentStore()===store
  petKey([path,payload],true);resetPetForm()
  if(currentStore()===store)selected.value=[...new Set([...selected.value,pet.pet_id])]
  if(back){
    selectTab('book');bookingTried.value=false
    scrollAfterRender('#newpet-booking-form',()=>activeTab.value==='book' && same() && currentStore()===store)
  }
  // A persisted save is never repeated solely because its subsequent list read failed.
  // Preserve the returned ID so a successful list retry selects the saved pet.
  await loadPrivate()
})}
function submit(){return safe(async()=>{
  if(appointmentPending.value)return
  clearBookingFailure();bookingTried.value=true
  if(bookingFieldIssue.value)return
  bookingTried.value=false
  const body:S['AppointmentInput']={appointment_type:kind.value,requested_start_at:day.value+'T'+time.value+':00+08:00',
    items:chosen.value.map(p=>({pet_id:p.pet_id,...(kind.value!=='boarding'?{service_item_id:choices.value[p.pet_id]}:{})})),
    ...(kind.value==='boarding'?{boarding_checkout_at:endDay.value+'T'+endTime.value+':00+08:00'}:{}),
    ...(note.value.trim()?{special_request:note.value.trim()}:{})}
  submittedId.value=''
  const subject=context.value?.platform_user_id,store=currentStore(),token=customerToken()
  try{await showAppointmentReceipt(await booking.start(body),false)}
  catch(e){
    // A definite server rejection belongs next to this submit action. The
    // existing safe() still owns the error; an uncertain write keeps its original recovery UI.
    if(phase.value==='ready' && context.value?.platform_user_id===subject && currentStore()===store && customerToken()===token && !appointmentPending.value)
      bookingFailure.value=(e as Error).message
    throw e
  }
})}
function retryAppointment(){return safe(async()=>{await showAppointmentReceipt(await booking.retry(),true)})}
async function showAppointmentReceipt(result:Awaited<ReturnType<typeof booking.start>>,retry:boolean){
  if(!result?.current())return
  try{uni.setStorageSync(receipt(),{store:result.store,id:result.id})}catch{/* Still open the verified exact ID. */}
  selected.value=[];note.value=''
  submittedId.value=result.id
  if(await readBack(result.id) && result.current() && submittedId.value===result.id){
    uni.showToast({title:retry || !submittedPending.value?'已核实原申请，请查看当前状态':'已提交，等待门店确认',icon:'none'})
  }
}
function reopenAppointment(){
  return safe(async()=>{if(detailRetry.value?.store===currentStore())await readBack(detailRetry.value.id)})
}
// Do not discard a same-session form merely because the OS backgrounded the app.
const resumeGate=ref<''|'checking'|'retry'>('')
let suspended:{user:string,token:string,store:string}|null=null, resumeSeq=0
function suspendResult(){
  cancelNearby()
  if(petDetailReturn.value&&petProfile.value){activeTab.value='me';minePane.value='petHistory'}
  clearPetPath();pageVisible=false;feed.reset();avatars.reset();clearResult();resumeSeq++
  if(!suspended && phase.value==='ready' && context.value)
    suspended={user:context.value.platform_user_id,token:customerToken(),store:currentStore()}
  if(suspended)resumeGate.value='checking'
}
async function resumeVisible(){
  careDay.value=localClock().slice(0,10);pageVisible=true
  const stamp=++resumeSeq, same=()=>stamp===resumeSeq && pageVisible
  const last=suspended
  if(last && last.token && last.token===customerToken() && last.user===context.value?.platform_user_id && last.store===currentStore()){
    resumeGate.value='checking'
    try{
      const fresh=await api.call<S['UserContext']>('/auth/session')
      if(!same())return
      if(JSON.stringify(fresh)===JSON.stringify(context.value)){
        if(last.store){const shopNow=await api.call<S['StoreBrief']>('/stores/'+last.store)
          if(shopNow?.store_id!==last.store)throw Error('门店信息尚未核实。')
        }
        if(!same())return
        if(last.token===customerToken() && last.user===context.value?.platform_user_id){
          suspended=null;resumeGate.value='';await resumeWorkbench();if(activeTab.value==='home'&&homePane.value==='overview')void loadCurrent();if(activeTab.value==='me'&&minePane.value==='petHistory')void petRecords.load();void resolveAvatars();return
        }
      }
    }catch(e){
      if(!same())return
      if(last.token===customerToken() && phase.value==='ready' && (e as {status?:number}).status!==404){
        resumeGate.value='retry';return
      }
    }
  }
  if(!same())return
  suspended=null
  try{await refresh();if(same())await resumeWorkbench()}
  finally{if(same())resumeGate.value=''}
}
onHide(suspendResult)
onUnload(()=>{suspendResult();api.detach()})
onShow(resumeVisible)
</script>
<style>
/* The mp-weixin page must emit one stylesheet: keep the legacy base and navigation together. */
@import "../../../../shared/k2.css";
.fd-nearby{display:flex;flex-direction:column;gap:8px;padding:16px;margin:12px 0}.fd-nearby-actions{display:flex;gap:8px;flex-wrap:wrap}.fd-nearby-actions button{min-height:44px;margin:0}
/* Native WeChat button[size=mini] injects horizontal padding independent of
   the browser. Reserve a fixed slot and permit neither the label nor the store
   choice to squeeze its neighbour. Deliberately page-scoped, not a global reset. */
.newpet-customer-surface .np-inbox { box-sizing:border-box;flex:0 0 48px;width:48px;min-width:48px;max-width:48px;min-height:48px;padding:4px 0;margin:0;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:2px;border:0;border-radius:12px;background:var(--np-color-brand-tint);color:var(--np-color-brand-ink);font-size:var(--np-type-label-size);line-height:1.3;white-space:nowrap;word-break:keep-all; }
.newpet-customer-surface .np-inbox text { display:block;width:100%;text-align:center;white-space:nowrap; }
.newpet-customer-surface .np-store-tools .np-quiet { box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;width:auto;min-width:44px;min-height:44px;margin:0;padding:8px 10px;background:transparent;color:var(--np-color-brand-strong);border:0;font-size:var(--np-type-caption-size);line-height:1.45; }
.newpet-customer-surface .np-store-tools .np-quiet:first-child { padding-left:0; }
/* Page-local: do not style the workbench navigation. Minimum logical height
   remains 44px even at 320px widths. Existing tab order and handlers are unchanged. */
.newpet-customer-surface{padding-bottom:calc(80px + env(safe-area-inset-bottom))}
.newpet-customer-surface .customer-nav{position:fixed;z-index:8;left:0;right:0;bottom:0;display:flex;gap:4px;padding:4px 12px calc(4px + env(safe-area-inset-bottom));background:var(--np-color-surface);border-top:1px solid var(--np-color-border-subtle)}
.newpet-customer-surface .customer-nav-button{flex:1;min-height:88rpx;min-width:44px;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:2px;padding:5px 2px;color:var(--np-color-text-secondary);background:transparent;border:0;border-radius:12px;margin:0}
.newpet-customer-surface .customer-nav-button.selected{font-weight:700;color:var(--np-color-brand-strong);background:var(--np-color-brand-tint)}
@media (max-width:374.99px){
 .newpet-customer-surface .customer-nav-button{min-height:44px;min-width:44px}
}
</style>
