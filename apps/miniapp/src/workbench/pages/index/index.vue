<template>
  <view class="screen np-widget np-shell fd-staff" :class="{'fd-service-focused':serviceIsolated,'fd-hide-billing':servicePane!=='billing','fd-owner-subpage':staffTab==='me'&&staffPane==='owner'&&!!panel,'fd-cash-focused':cashFocused,'fd-attribution-focused':attributionFocused,'fd-refund-focused':!!refundTarget&&refundReadable}">
    <view v-if="phase!=='ready'" class="fd-work-identity-wall"><view class="fd-navtitle"><text>本店身份</text></view><view class="fd-card">
      <view class="np-glyph np-i-lock" aria-hidden="true"/><text class="fd-section-name">{{phase==='checking'?'正在核验工作台身份':phase==='retry'?'暂时无法核验身份':'当前没有可用的工作台身份'}}</text><text class="fd-muted">{{message || '只有通过本店有效任职核验，才能查看经营数据。'}}</text>
      <button class="secondary np-action np-secondary" @click="refresh">重试</button><button class="secondary np-action np-secondary np-link-row fd-card-button fd-primary" @click="home"><view class="np-glyph np-i-user" aria-hidden="true"/>返回顾客端</button></view></view>
    <template v-if="phase==='ready' && context?.staff_context">
      <view v-if="canReturnReport" class="fd-return-report"><button class="fd-card-button" @click="backReportOrder"><view class="np-glyph np-i-back" aria-hidden="true"/>返回本人归属订单</button></view>
      <view class="fd-work-head fd-service-underlay" :class="{'fd-off':stockPanel || productOrderPanel || boardPanel || visitIsolated || walletOpen || staffTab==='quick'&&!!quickMode || staffTab==='customers'&&directoryFace!=='list' || staffTab==='business'&&(businessPane==='schedule'||businessPane==='records') || staffTab==='me' && staffPane!=='overview'}">
        <view><text v-if="staffTab==='workbench'||staffTab==='business'||staffTab==='quick'" class="fd-eyebrow">{{staffTab==='workbench'?(desk?deskDate(desk.business_date)+' · ':'今日 · '):''}}{{deskStore || '本店'}}</text><text class="fd-big-title">{{staffTab==='workbench'?'工作台':staffTab==='business'?'业务':staffTab==='quick'?'快捷入口':staffTab==='customers'?'客户':staffPane==='owner'?'老板管理':'我的'}}</text></view>
        <text class="fd-flag hint" v-if="staffTab==='workbench'">{{ context.staff_context.role_key==='merchant_owner'?'老板':'店员' }}</text>
      </view>
      <view v-if="staffTab==='me' && staffPane!=='overview'" class="fd-navtitle fd-service-underlay" :class="{'fd-off':boardPanel || visitIsolated || staffPane==='owner'&&!!panel || staffPane==='performance'&&personalReport?.ordersOpen}"><button class="fd-back" aria-label="返回工作台我的" @click="staffPane='overview';panel=''"><view class="np-glyph np-i-back" aria-hidden="true"/></button><text id="workbench-my-pane-title">{{staffPane==='owner'?'老板管理':staffPane==='profile'?'员工与门店信息':staffPane==='security'?'账号与安全':staffPane==='inbox'?(inbox.opened.value?'消息详情':'站内消息'):'我的业绩'}}</text></view>
      <view class="fd-service-underlay fd-refund-page" v-if="refundTarget && refundReadable" id="staff-refund"><StaffRefunds :work="refund"/></view>
      <view v-if="staffTab==='workbench'" class="fd-desktop fd-service-underlay" :class="{'fd-off':boardPanel || visitIsolated}">
        <view v-if="!desk" class="fd-card"><text class="fd-muted">{{manageError?'待办读取失败，请重试。':'正在核对本店待办…'}}</text></view>
        <template v-if="desk">
          <view class="fd-between fd-group-title"><text>待处理</text><text class="fd-muted">{{desk.pending_appointment.length+(desk.pending_product.length?1:0)+(deskDue.length?1:0)}} 组</text></view>
          <view v-for="entry in desk.pending_appointment" :key="entry.resource_id" class="fd-card fd-queue-card">
            <view class="fd-between"><text class="fd-flag wait">预约待确认</text><text class="fd-muted">{{deskType(entry.resource_id)}}</text></view>
            <view role="button" class="fd-svc-head" @click="open(entry.resource_id)">
              <view class="fd-svc-thumb"><view class="np-glyph np-i-paw" aria-hidden="true"/></view>
              <view class="fd-grow"><text class="fd-service-name">{{deskPetTitle(entry.resource_id)}}</text><text class="fd-muted">期望到店　{{displayTime(entry.occurred_at)}}</text></view>
            </view>
            <view class="fd-pair"><button class="fd-card-button" @click="openDeskAppointment(entry.resource_id)">查看详情</button><button class="fd-card-button fd-primary" :disabled="busy || changeBusy" @click="confirmDeskAppointment(entry.resource_id)">确认预约</button></view>
          </view>
          <view v-if="desk.pending_product.length" class="fd-list fd-card"><button v-for="entry in desk.pending_product" :key="entry.resource_id" class="fd-menurow" @click="showProductOrders(entry.resource_id)"><view class="np-glyph np-i-shop"/><view class="fd-grow"><text class="fd-menu-name">待处理商品订单</text><text class="fd-muted">{{displayTime(entry.occurred_at)}}</text></view><text>›</text></button></view>
          <view class="fd-list fd-card" v-if="deskDue.length">
            <button class="fd-menurow" @click="expandedDue=!expandedDue"><view class="np-glyph np-i-receipt"/><view class="fd-grow"><text class="fd-menu-name">待结算</text><text class="fd-muted">经原结算记录核对 · 未挂单</text></view><text class="fd-flag hint">{{deskDue.length}} 笔</text><view class="np-glyph np-i-right fd-chevron"/></button>
            <button v-if="expandedDue" class="fd-menurow" v-for="entry in deskDue" :key="entry.order_id+':'+entry.resource_id" @click="openTask(entry)"><view class="fd-grow"><text class="fd-menu-name">{{deskUI.fact(entry)?.scope==='boarding_batch'?'离店批次':'整单结算'}}</text><text class="fd-muted">订单 {{entry.order_id}} · {{displayTime(entry.occurred_at)}}</text></view><text>{{deskUI.fact(entry)?.amount===null?'应收待确认':'¥'+deskUI.fact(entry)?.amount}}</text></button>
          </view>
          <view v-if="!desk.pending_appointment.length && !desk.pending_product.length && !deskDue.length" class="fd-notice">暂无待处理事项。</view>
          <view class="fd-group-title">服务中</view>
          <view class="fd-list fd-card" v-if="desk.active_service.length || desk.active_boarding.length">
            <button v-for="entry in desk.active_service" :key="entry.resource_id" class="fd-menurow" :aria-label="'查看洗护或护理服务：'+entry.resource_id" @click="openDeskService(entry.resource_id)"><view class="np-glyph np-i-bath"/><view class="fd-grow"><text class="fd-menu-name">洗护与护理服务</text><text class="fd-muted">服务 {{entry.resource_id}} · {{displayTime(entry.occurred_at)}}</text></view><text>›</text></button>
            <button v-if="deskStays" class="fd-menurow" @click="expandedBoard=!expandedBoard"><view class="np-glyph np-i-bed"/><view class="fd-grow"><text class="fd-menu-name">在住寄养</text><text class="fd-muted">{{deskPetNames.length?deskPetNames.join('、'):'查看在住记录'}}</text></view><text class="fd-flag go">{{deskStays}} 只</text><view class="np-glyph np-i-right fd-chevron"/></button>
            <view role="button" v-for="entry in desk.active_boarding" :key="'stay'+entry.resource_id" class="row np-row fd-menurow" :class="{'fd-off':!expandedBoard}" @click="openTask(entry)"><view class="np-glyph np-i-bed"/><view class="fd-grow"><text class="fd-menu-name">在住寄养</text><text class="fd-muted">实际入住 {{displayTime(entry.occurred_at)}}</text></view><text>›</text></view>
          </view>
          <view v-else class="fd-notice fd-neutral">目前没有进行中的服务。</view>
          <view class="fd-between fd-group-title"><text>异常与临期</text><text class="fd-muted">{{deskIssues.length}} 项</text></view>
          <view v-if="desk.exception_and_due.length" class="fd-card fd-list fd-desk-issues" :class="{'fd-off':!deskIssues.length}"><view role="button" v-for="entry in desk.exception_and_due" :key="entry.kind+entry.resource_id" class="row np-row fd-menurow" :class="{'fd-off':!deskUI.showIssue(entry)}" @click="openTask(entry)">
            <view class="np-glyph np-i-bell"/><view class="fd-grow"><text class="fd-menu-name">{{entry.kind==='appointment'?(entry.order_id?'营业变动 · 查看原单':'预约需核验'):entry.kind==='boarding'?'寄养异常或临期，请核对':entry.kind==='settlement'?(deskUI.fact(entry)?.type==='held'?'原结算已挂单 · 查看跟进':'原结算待核对'):'业务需跟进'}}</text><text class="fd-muted">{{displayTime(entry.occurred_at)}}</text></view><text>›</text>
          </view></view>
          <view v-if="!deskIssues.length" class="fd-notice">暂无异常或临期记录。</view>
          <view v-if="deskUncertain.length" class="fd-card fd-list"><text class="fd-muted">原结算待核对（未计作待结算或异常）</text><button class="fd-menurow" v-for="entry in deskUncertain" :key="entry.order_id+':'+entry.resource_id" @click="openTask(entry)"><view class="fd-grow"><text>查看原结算</text><text class="fd-muted">订单 {{entry.order_id}}</text></view><view class="np-glyph np-i-right"/></button></view>
        </template>
        <view class="fd-support-links"><button class="secondary np-action np-secondary np-link-row" @click="showBoardings('in_store')"><view class="np-glyph np-i-bed" aria-hidden="true"/>寄养：在住、待结、历史</button><button class="secondary np-action np-secondary np-link-row" :disabled="manageBusy" @click="manage.run(manage.loadDesk)"><view class="np-glyph np-i-list" aria-hidden="true"/>{{manageBusy?'正在读取门店待办…':'刷新门店待办'}}</button></view>
      </view>
      <view v-if="staffTab==='business' && businessPane==='overview' && !stockPanel && !productOrderPanel && !walletOpen" class="fd-business-menu fd-service-underlay" :class="{'fd-off':boardPanel || visitIsolated}">
        <view v-for="(group,gi) in businessMenu" :key="gi" class="fd-card fd-list"><button class="fd-menurow" v-for="entry in group" :key="entry.key" @click="openBusinessPane(entry.key)"><view class="np-glyph" :class="'np-i-'+entry.icon" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">{{entry.title}}</text><text class="fd-muted">{{entry.note}}</text></view><view class="np-glyph np-i-right fd-chevron"/></button></view>
      </view>
      <view v-if="staffTab==='business' && businessPane!=='overview' && !stockPanel && !productOrderPanel && !walletOpen" class="fd-navtitle fd-service-underlay" :class="{'fd-off':boardPanel || visitIsolated}"><button class="fd-back" :aria-label="washQuery?'返回洗美列表':storeListBack?'返回我的业绩':'返回业务目录'" @click="backBusiness"><view class="np-glyph np-i-back"/></button><text>{{washQuery?'查询洗美':businessTitle}}</text></view>
      <view v-if="staffTab==='quick' || staffTab==='customers'" class="card np-card fd-service-underlay" :class="{'fd-directory':staffTab==='customers','fd-quick-form-shell':staffTab==='quick'&&!!quickMode,'fd-off':walletOpen}">
        <view v-if="staffTab==='customers'&&directoryFace!=='list'" class="fd-navtitle"><button class="fd-back" aria-label="返回客户上一级" :disabled="manageBusy" @click="backDirectory"><view class="np-glyph np-i-back"/></button><text>{{directoryTitle}}</text></view>
        <template v-if="staffTab==='quick'">
          <view v-if="quickMode" class="fd-navtitle"><button class="fd-back" aria-label="返回快捷入口" @click="closeQuick"><view class="np-glyph np-i-back"/></button><text>{{quickMode==='member'?'会员开单':'临时开单'}}</text></view>
          <button class="secondary np-action np-secondary np-link-row fd-menurow" :class="{'fd-off':!!quickMode}" @click="toggleQuick('temporary')"><view class="np-glyph np-i-quick" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">临时开单</text><text class="fd-muted">无需先办理会员</text></view></button>
          <button class="secondary np-action np-secondary np-link-row fd-menurow" :class="{'fd-off':!!quickMode}" @click="toggleQuick('member')"><view class="np-glyph np-i-user" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">会员开单</text><text class="fd-muted">带入本店顾客和宠物</text></view></button>
          <QuickServiceForm v-if="quickMode" :key="quickMode" :api="api" :mode="quickMode" :initial-customer-id="quickMemberTarget"
            @created="openQuickOrder" @appointment="leaveForAppointment"/>
          <button class="secondary np-action np-secondary np-link-row fd-menurow" :class="{'fd-off':!!quickMode}" aria-label="客户查询" @click="selectStaffTab('customers')"><view class="np-glyph np-i-search" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">客户查询</text><text class="fd-muted">查找本店顾客或宠物</text></view></button>
          <button class="fd-menurow" :class="{'fd-off':!!quickMode}" aria-label="寄养入住" @click="openAdmissionLookup"><view class="np-glyph np-i-bed" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">寄养入住</text><text class="fd-muted">核对到店与本次日价</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
        </template>
        <template v-else>
          <text v-if="admissionLookup" class="fd-muted">先选择本店顾客和宠物，核对原预约后再办理入住。</text>
          <view :class="{'fd-off':directoryFace!=='list'}"><view id="staff-customer-search" class="fd-card"><text class="fd-field-label">本店查询</text>
          <input aria-label="姓名、电话、微信或宠物名" class="np-field" v-model="query" placeholder="姓名、电话、微信或宠物名" @confirm="manage.run(manage.findCustomers)"/>
          <view class="fd-inline-choices"><button class="fd-card-button" aria-label="清空搜索" :disabled="manageBusy||!query" @click="clearDirectorySearch">清空</button><button class="secondary np-action np-secondary" :disabled="manageBusy||manage.directoryLoading.value" @click="manage.run(manage.findCustomers)">{{manage.directoryLoading.value?'正在查询…':'查询本店顾客'}}</button></view>
          </view><view class="fd-seg"><button class="fd-seg-btn" :class="{'fd-on':lookupMode==='customer'}" @click="lookupMode='customer'">按顾客</button><button class="fd-seg-btn" :class="{'fd-on':lookupMode==='pet'}" @click="lookupMode='pet'">按宠物</button></view>
          <view :class="{'fd-off':lookupMode!=='customer'}">
          <button v-for="row in people" :key="row.customer_id" class="secondary np-action np-secondary fd-dir-result" :aria-label="'查看本店顾客：'+row.customer_name" :disabled="manageBusy" @click="manage.run(()=>manage.openCustomer(row.customer_id))">
            <view class="fd-pet-record"><view class="fd-initial small"><view class="np-glyph np-i-user"/></view><view class="fd-grow"><text class="fd-menu-name">{{row.customer_name}}</text><text class="fd-muted">{{row.pets.map(p=>p.pet_name).join('、')||'暂无本店宠物档案'}}{{row.customer_contact_mobile?' · '+maskDirectoryContact(row.customer_contact_mobile):''}}</text></view><view class="np-glyph np-i-right"/></view>
          </button>
          </view>
          <view v-if="lookupMode==='pet'" class="fd-list"><button v-for="p in petSearchRows" :key="p.customer+':'+p.id" class="fd-menurow" :disabled="manageBusy" :aria-label="'查看本店宠物：'+p.name+' · '+p.owner" @click="openDirectoryPet(p.customer,p.id)"><view class="np-glyph np-i-paw" aria-hidden="true"/><view class="fd-grow"><text class="fd-menu-name">{{p.name}}</text><text class="fd-muted">{{p.owner}} · {{p.breed || '未填品种'}}</text></view><view class="np-glyph np-i-right fd-chevron"/></button></view>
          <text v-if="manage.directoryError.value" aria-live="polite" class="np-feedback">{{manage.directoryError.value}}</text><text v-if="manage.searchedTerm.value!==null&&!people.length&&!manageBusy&&!manageError" class="fd-muted">本店没有与本次查询匹配的顾客。</text></view>
          <button class="secondary np-action np-secondary fd-dir-create" :class="{'fd-off':directoryFace!=='list'}" @click="addingCustomer=!addingCustomer">{{addingCustomer?'收起':'新增顾客'}}</button>
          <view v-if="addingCustomer" class="fd-card fd-dir-form"><text class="fd-section-name">本店顾客资料</text><text class="fd-muted">先查找已有顾客。至少留一种联系方式；新建本店档案不等于绑定顾客微信。</text>
            <text class="fd-field-label">称呼</text><input aria-label="顾客称呼" class="np-field" v-model="newCustomer" placeholder="顾客称呼"/>
            <text class="fd-field-label">本店联系电话（与微信号至少一项）</text><input aria-label="手机号" class="np-field" v-model="newPhone" placeholder="手机号"/>
            <text class="fd-field-label">本店联系微信号（与电话至少一项）</text><input aria-label="微信号" class="np-field" v-model="newWechat" placeholder="微信号"/>
            <button class="np-action np-primary" :disabled="manageBusy" @click="manage.run(manage.saveCustomer)">保存顾客</button>
          </view>
          <view v-if="person" class="fd-dir-detail" :class="{'fd-off':directoryFace==='list'||directoryFace==='create'}">
            <view class="fd-card fd-directory-profile" :class="{'fd-off':directoryFace!=='profile'}"><text class="fd-section-name">{{person.customer_name}}</text><text class="fd-muted">{{person.customer_binding_status==='bound'?'已绑定顾客':person.customer_binding_status==='unbound'?'本店档案 · 尚未绑定顾客微信':'绑定归属需要核对'}}</text>
              <view class="fd-between"><text class="fd-muted">{{directoryContact?(person.customer_contact_mobile||'未提供电话')+' · '+(person.customer_contact_wechat||'未提供微信'):maskDirectoryContact(person.customer_contact_mobile)}}</text><button class="fd-text-link" :aria-label="directoryContact?'收起联系方式':'查看本店联系方式'" @click="directoryContact=!directoryContact">{{directoryContact?'收起':'查看'}}</button></view>
              <view class="fd-between"><text>本店余额</text><text class="fd-money">{{directoryWallet?'¥'+directoryWallet.available_balance:'待核对'}}</text></view><view class="fd-inline-choices"><button class="fd-card-button" @click="memberFromDirectory">会员开单</button><button class="fd-card-button" @click="directoryFace='admission'">寄养入住</button></view></view>
            <view class="fd-card fd-list fd-dir-pets" :class="{'fd-off':directoryFace!=='profile'}"><text class="fd-section-name">本店宠物</text><button v-for="p in person.pets" :key="p.pet_id" class="fd-menurow" :aria-label="'查看宠物资料：'+p.pet_name+' · '+p.pet_id" @click="selectDirectoryPet(p.pet_id)"><view class="fd-initial">{{p.pet_name.slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{p.pet_name}}</text><text class="fd-muted">{{directoryPetKind(p)}} · {{p.pet_breed||'未填写品种'}}</text></view><view class="np-glyph np-i-right"/></button><text v-if="!person.pets.length" class="fd-muted">暂无本店宠物。</text></view>
            <view v-if="directoryPet && directoryFace==='pet'" class="fd-card"><view class="fd-pet-record"><view class="fd-initial">{{directoryPet.pet_name.slice(0,1)}}</view><view><text class="fd-section-name">{{directoryPet.pet_name}}</text><text class="fd-muted">{{directoryPet.pet_breed||'未填写品种'}} · {{directoryPetKind(directoryPet)}}</text></view></view><text class="fd-muted">这是本店档案。性别、年龄、体重和跨店资料未在本店宠物接口中提供。</text><button class="fd-card-button" @click="directoryFace='profile'">查看关联顾客 · {{person.customer_name}}</button></view>
            <view class="fd-dir-assets" :class="{'fd-off':directoryFace!=='profile'}"><text class="fd-section-name">本店资产</text>
            <button class="secondary np-action np-secondary np-link-row" @click="openWallet(person.customer_id,person.customer_name)"><view class="np-glyph np-i-wallet" aria-hidden="true"/>顾客钱包与充值记录</button><button v-if="walletWritable" class="fd-menurow" @click="openWallet(person.customer_id,person.customer_name,'entry')"><view class="np-glyph np-i-wallet"/><text class="fd-grow">登记本店充值</text><view class="np-glyph np-i-right"/></button>
            <button class="secondary np-action np-secondary" @click="couponCustomerId=couponCustomerId===person.customer_id?'':person.customer_id">会员资产 · 优惠券</button></view>
            <StaffCustomerCoupons ref="directoryCoupons" v-if="couponCustomerId===person.customer_id" :key="context.platform_user_id+':'+context.staff_context.store_id+':'+context.staff_context.staff_id+':'+context.staff_context.role_key+':'+person.customer_id"
              :api="api" :store="context.staff_context.store_id" :customer="{id:person.customer_id,name:person.customer_name}"/>
            <view class="fd-card" :class="{'fd-off':directoryFace!=='admission'}"><text class="fd-section-name">{{person.customer_name}} · 本次到店</text><text class="fd-muted">先选择这些真实到店的本店宠物，再核对原预约。</text>
            <checkbox-group @change="selectedPets=$event.detail.value">
              <label v-for="p in person.pets" :key="p.pet_id" class="row np-row"><checkbox :value="p.pet_id"/>{{p.pet_name}} · {{p.pet_breed || '不详'}}</label>
            </checkbox-group></view>
            <button class="secondary np-action np-secondary fd-card-button fd-dir-addpet" :class="{'fd-off':directoryFace!=='profile'}" @click="addingPet=!addingPet">{{addingPet?'收起':'新增宠物'}}</button>
            <view v-if="addingPet" class="fd-card fd-dir-form"><text class="fd-section-name">{{person.customer_name}} · 本店档案</text><text class="fd-muted">新建本店宠物不会自动合并同名宠物，也不替主人新建个人宠物。</text><text v-if="person.pets.some(p=>p.pet_name===newPet.trim())" class="fd-notice">本店已有同名宠物，请先核对；确属另一只再保存。</text><text class="fd-field-label">宠物昵称</text>
              <input aria-label="宠物昵称" class="np-field" v-model="newPet" placeholder="宠物昵称"/>
              <picker class="np-field np-picker" :range="['狗','猫','其他']" @change="newPetType=Number($event.detail.value)">{{['狗','猫','其他'][newPetType]}}</picker>
              <text class="fd-field-label">品种</text><input aria-label="品种（不明确可填不详）" class="np-field" v-model="newBreed" placeholder="品种（不明确可填不详）"/>
              <button class="np-action np-primary" :disabled="manageBusy" @click="manage.run(manage.savePet)">保存宠物</button>
            </view>
            <view class="fd-card" :class="{'fd-off':directoryFace!=='admission'}"><picker class="np-field np-picker" mode="date" :value="arrivalDay" @change="arrivalDay=$event.detail.value">到店日期　{{arrivalDay}}</picker>
            <picker class="np-field np-picker" mode="time" :value="arrivalTime" @change="arrivalTime=$event.detail.value">到店时间　{{arrivalTime}}</picker>
            <button class="secondary np-action np-secondary" :disabled="manageBusy" @click="manage.run(manage.lookupAppointment)">{{manageBusy?'正在核对…':'查同次到店预约'}}</button>
            <button class="secondary np-action np-secondary" v-for="match in matches" :key="match.appointment_id" @click="open(match.appointment_id)">打开原预约 · {{displayTime(match.confirmed_start_at || match.requested_start_at)}}</button>
            <view class="np-empty" v-if="matchReady && !matches.length">未找到对应的已确认预约</view>
            <button class="secondary np-action np-secondary" :disabled="!selectedPets.length" @click="beginWalkin">为所选宠物办理现场寄养</button></view>
          </view>
        </template>
      </view>
      <view v-if="staffTab==='business' && !stockPanel && !productOrderPanel" class="card np-card fd-service-underlay" :class="{'fd-off':businessPane!=='trade'||walletOpen}">
        <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bag"/></view>商品处理</view>
        <button class="secondary np-action np-secondary np-link-row" @click="openWallet()"><view class="np-glyph np-i-wallet" aria-hidden="true"/>订单与收银 · 充值记录</button>
        <button class="secondary np-action np-secondary np-link-row" @click="showProductOrders()"><view class="np-glyph np-i-bag" aria-hidden="true"/>商品需求 · 待处理与待付款</button>
        <button class="secondary np-action np-secondary np-link-row" @click="showProductOrders(undefined,true)"><view class="np-glyph np-i-bag" aria-hidden="true"/>柜台商品开单</button>
        <button class="secondary np-action np-secondary np-link-row" @click="showStock"><view class="np-glyph np-i-box" aria-hidden="true"/>商品管理 · 分类、入库与库存纠错</button>
      </view>
      <StaffWallet class="fd-service-underlay" v-if="walletOpen" ref="walletPane" :key="context.staff_context.store_id+':'+(walletCustomer?.id||'all')" :api="api"
        :customer="walletCustomer" :store="context.staff_context.store_id" :writable="walletWritable" :initial-pane="walletInitial" :resume="walletResume" :refund-readable="refundReadable" @refund="openRechargeRefund" @receipt="rememberWalletReceipt" @summary="syncDirectoryWallet" @close="closeWallet"/>
      <StaffStock class="fd-service-underlay" v-if="staffTab==='business' && stockPanel" :work="stock" @close="closeStock"/>
      <StaffProductOrders class="fd-service-underlay" v-if="staffTab==='business' && productOrderPanel" :work="productOrders" @close="closeProductOrders" @pay="payProductOrder"/>
      <view v-if="staffTab==='business' && !stockPanel && !productOrderPanel" class="fd-schedule fd-service-underlay" :class="{'fd-off':boardPanel||businessPane!=='schedule'||visitIsolated}">
        <view class="fd-seg"><button class="fd-seg-btn" :class="{'fd-on':view!=='day_slots'}" @click="scheduleTab(false)">列表</button><button class="fd-seg-btn" :class="{'fd-on':view==='day_slots'}" @click="scheduleTab(true)">今日时段</button></view><text class="fd-muted">逐笔确认，不因预约自动占位或开单。</text>
        <view class="fd-card fd-schedule-filters">
        <picker class="np-field np-picker" :range="labels" @change="switchView">{{ labels[views.indexOf(view)] }}</picker>
        <picker class="np-field np-picker" :range="typeLabels" @change="filterType">预约类型　{{ typeLabels[typeKeys.indexOf(typeFilter)] }}</picker>
        <picker class="np-field np-picker" mode="date" :value="dateFilter" @change="filterDate">预约日期　{{ dateFilter || (view==='day_slots'?'今天':'全部日期') }}</picker>
        <button class="secondary np-action np-secondary" v-if="dateFilter" @click="dateFilter='';load()">清除日期</button>
        <button class="secondary np-action np-secondary" @click="refresh">刷新预约</button></view>
        <view role="button" v-for="item in appointments" :key="item.appointment_id" class="fd-card fd-appt-row" @click="open(item.appointment_id)">
          <view class="fd-between"><text class="fd-menu-name">{{item.items.map(p=>p.pet_name).join('、')}} · {{item.customer_name}}</text><text class="fd-flag wait">{{statusLabel(item.appointment_status)}}</text></view><text class="fd-detail-title">{{displayTime(item.confirmed_start_at || item.requested_start_at)}}</text><text class="fd-muted">{{item.appointment_type==='boarding'?'寄养':item.appointment_type==='wash'?'洗护':'美容'}} · {{deskStore || '本店'}}</text><text class="fd-outline-label">查看预约</text>
        </view>
        <text class="np-empty" v-if="!loading && !error && !appointments.length">暂无此类预约</text>
      </view>
      <view id="staff-appointment" v-if="detail" class="fd-staff-visit fd-service-underlay" :class="{'fd-off':boardPanel,'fd-pending-choice':detail.appointment_status==='pending'&&!showReschedule&&!visitReview,'fd-cancel-choice':visitReview==='cancel'}">
        <view class="fd-navtitle"><button class="fd-back" aria-label="返回预约上一级" :disabled="changeBusy || busy || serviceBusy" @click="leaveStaffVisit"><view class="np-glyph np-i-back"/></button><text>{{visitReview==='arrive'?'核实到店':visitReview==='no-show'?'标记未到店':visitReview==='cancel'?'终止预约':showReschedule?'改期建议':'预约详情'}}</text></view>
        <view v-if="visitReview" class="fd-card fd-arrive-facts" :class="{'fd-cancel-summary':visitReview==='cancel'}">
          <text class="fd-detail-title">{{visitReview==='cancel'?displayTime(detail.confirmed_start_at || detail.requested_start_at):detail.items.map(p=>p.pet_name).join('、')}}</text>
          <text v-if="visitReview==='cancel'" class="fd-muted">{{detail.items.map(p=>p.pet_name).join('、')}} · {{detail.appointment_type==='boarding'?'寄养':detail.appointment_type==='groom'?'美容':'洗护'}}</text>
          <view class="fd-between" :class="{'fd-off':visitReview==='cancel'}"><text>原预约</text><text>{{detail.appointment_id}}</text></view><view class="fd-between" :class="{'fd-off':visitReview==='cancel'}"><text>预约时间</text><text>{{displayTime(detail.confirmed_start_at || detail.requested_start_at)}}</text></view>
          <view class="fd-between" :class="{'fd-off':visitReview==='cancel'}" v-for="pet in detail.items" :key="pet.pet_id"><text>{{pet.pet_name}}</text><text>{{pet.service_item_id?serviceNames[pet.service_item_id] || '项目 '+pet.service_item_id:'寄养'}}</text></view>
          <button v-if="visitReview==='arrive'" class="fd-attest" role="checkbox" :aria-checked="arrivalAttested" @click="arrivalAttested=!arrivalAttested"><text class="fd-box">{{arrivalAttested?'✓':''}}</text>已逐宠核对，确实到店</button>
          <view v-else><text class="fd-field-label">原因（选填）</text><textarea class="np-field np-area" aria-label="本次核实说明（选填）" v-model="changeNote" maxlength="255" placeholder="可记录本次核实情况"/></view>
          <view v-if="visitReview==='cancel'" class="fd-cancel-warning"><text aria-hidden="true">ⓘ</text><text>此操作会结束整笔预约及改期提议。</text></view>
        </view>
        <view v-if="visitReview" :class="visitReview==='cancel'?'fd-off':'fd-notice'">{{visitReview==='arrive'?'建单后先检查，再由店员手动开始服务。':visitReview==='cancel'?'此操作会结束整笔预约及尚待回应的改期提议。':'到点不代表失约。请核实本次确未到店，再手动登记；不会生成服务单。'}}</view>
        <view class="fd-card" :class="{'fd-off':showReschedule||!!visitReview}"><view class="fd-between"><text class="fd-menu-name">{{detail.items.map(p=>p.pet_name).join('、')}} · {{detail.customer_name}}</text><text class="fd-flag" :class="detail.appointment_status==='confirmed'?'go':'wait'">{{statusLabel(detail.appointment_status)}}</text></view>
        <text class="fd-muted">{{detail.confirmed_start_at?'当前确认时间':'期望到店时间'}}</text><text class="fd-detail-title">{{displayTime(detail.confirmed_start_at || detail.requested_start_at)}}</text>
        <view class="fd-facts"><view class="fd-between"><text>门店</text><text>{{deskStore || '本店'}}</text></view><view class="fd-between"><text>预约号</text><text class="fd-visit-id">{{detail.appointment_id}}</text></view></view>
        <view v-if="detail.boarding_checkout_at">预计离店　{{ displayTime(detail.boarding_checkout_at) }}</view>
        <view v-for="pet in detail.items" :key="pet.pet_id" class="row np-row">
          {{ pet.pet_name }} · {{ pet.pet_breed || petTypes[pet.pet_type] }} · {{ pet.service_item_id ? serviceNames[pet.service_item_id] || '项目 '+pet.service_item_id : '寄养' }}
        </view>
        <view role="button" v-if="detail.customer_contact_mobile" class="row np-row fd-phone-action" @click="dial">电话　{{ detail.customer_contact_mobile }}</view>
        <view v-if="detail.customer_contact_wechat">微信　{{ detail.customer_contact_wechat }}</view>
        <view v-if="detail.special_request">本次要求　{{ detail.special_request }}</view>
        <view v-if="detail.appointment_status==='pending'">共享提醒暂不可用，可继续。</view>
        <view v-if="detail.store_response_reason">门店说明　{{detail.store_response_reason}}</view>
        <view v-if="detail.appointment_cancel_reason==='no_show'">未到店</view>
        <view v-if="detail.active_proposal">
          <view>建议到店　{{displayTime(detail.active_proposal.requested_start_at)}}</view>
          <view>回应截止　{{displayTime(detail.active_proposal.reschedule_proposal_expires_at)}}</view>
          <view v-if="detail.active_proposal.boarding_checkout_at">建议离店　{{displayTime(detail.active_proposal.boarding_checkout_at)}}</view>
          <view v-for="pet in detail.active_proposal.items" :key="pet.pet_id" class="row np-row">
            {{proposalPetNames[pet.pet_id] || '宠物 '+pet.pet_id}} · {{pet.service_item_id ? serviceNames[pet.service_item_id] || '项目 '+pet.service_item_id : '寄养'}}
          </view>
          <template v-if="detail.active_proposal.reschedule_proposed_by_actor_type==='customer'">
            <button class="np-action np-primary" :disabled="changeBusy" @click="appointmentAction('accept')">同意改期</button>
            <button class="secondary np-action np-secondary" :disabled="changeBusy" @click="appointmentAction('decline')">拒绝改期</button>
          </template>
          <button v-else class="secondary np-action np-secondary" :disabled="changeBusy" @click="appointmentAction('withdraw')">撤回建议</button>
        </view>
        </view><view v-if="appointmentEditable" class="fd-visit-actions">
          <button class="fd-message-link fd-add-visit-note" :class="{'fd-off':showReschedule||!!visitReview}" @click="staffNoteOpen=!staffNoteOpen">{{staffNoteOpen?'收起说明':'添加说明（选填）'}}</button><view :class="{'fd-off':!staffNoteOpen||showReschedule||!!visitReview}"><text class="fd-field-label">说明（选填）</text><input aria-label="说明（选填）" class="np-field" v-model="changeNote" placeholder="门店处理说明" maxlength="255"/></view>
          <button v-if="!detail.confirmed_start_at" class="secondary np-action np-secondary fd-pending-reject" :disabled="changeBusy" :class="{'fd-off':showReschedule||!!visitReview}" @click="appointmentAction('reject')">拒绝预约</button>
          <button v-else class="secondary np-action np-secondary np-alert-action fd-review-submit fd-cancel-commit" :disabled="changeBusy" :class="{'fd-off':visitReview!=='cancel'}" @click="confirmAppointmentAction('cancel','取消这笔预约？')">确认取消预约</button>
          <button v-if="visitReview==='cancel'" class="np-action np-secondary fd-cancel-back" :disabled="changeBusy || busy || serviceBusy" @click="leaveStaffVisit">再想想</button>
          <button v-if="canMarkNoShow" class="secondary np-action np-secondary np-alert-action fd-review-submit" :disabled="changeBusy" :class="{'fd-off':visitReview!=='no-show'}" @click="confirmAppointmentAction('mark-no-show','已核实顾客未到店？')">确认标记未到店</button>
          <button v-if="detail.confirmed_start_at" class="secondary np-action np-secondary" :disabled="changeBusy" :class="{'fd-off':showReschedule||!!visitReview}" @click="beginVisitReview('cancel')">取消预约</button>
          <button v-if="canMarkNoShow" class="secondary np-action np-secondary" :disabled="changeBusy" :class="{'fd-off':showReschedule||!!visitReview}" @click="beginVisitReview('no-show')">标记未到店</button>
          <text v-if="detail.confirmed_start_at && !serviceIds.length && !showReschedule && !visitReview" class="fd-muted fd-no-show-hint">{{canMarkNoShow?'已到预约时间；请先人工核实，系统不会自动标记未到店。':'尚未到预约时间，不能标记未到店。'}}</text>
          <button v-if="!detail.active_proposal" class="secondary np-action np-secondary" :class="{'fd-off':showReschedule||!!visitReview}" @click="beginReschedule">{{showReschedule?'收起改期':'建议新时间'}}</button>
          <template v-if="showReschedule"><view class="fd-card fd-reschedule-form"><text class="fd-section-name">当前时间 · {{displayTime(detail.confirmed_start_at || detail.requested_start_at)}}</text>
            <view class="fd-visit-clocks"><view><text class="fd-field-label">新到店日期</text><picker class="np-field np-picker" mode="date" :value="changeDay" @change="changeDay=$event.detail.value" aria-label="新到店日期">{{changeDay || '请选择'}}</picker></view><view><text class="fd-field-label">新到店时间</text><picker class="np-field np-picker" mode="time" :value="changeTime" @change="changeTime=$event.detail.value" aria-label="新到店时间">{{changeTime || '请选择'}}</picker></view></view>
            <template v-if="detail.appointment_type==='boarding'">
            <view class="fd-visit-clocks"><view><text class="fd-field-label">新离店日期</text><picker class="np-field np-picker" mode="date" :value="changeEndDay" @change="changeEndDay=$event.detail.value" aria-label="新离店日期">{{changeEndDay || '请选择'}}</picker></view><view><text class="fd-field-label">新离店时间</text><picker class="np-field np-picker" mode="time" :value="changeEndTime" @change="changeEndTime=$event.detail.value" aria-label="新离店时间">{{changeEndTime || '请选择'}}</picker></view></view>
            </template>
            <text class="fd-muted fd-form-foot">{{staffHoursHint}}</text><text class="fd-field-label">原因（选填）</text><textarea class="np-field np-area" aria-label="改期原因（选填）" v-model="changeNote" placeholder="留空也可提交" maxlength="255"/>

            <view class="fd-visit-bar"><button class="np-action np-primary fd-card-button fd-primary" :disabled="changeBusy" @click="appointmentAction('reschedule-proposals')">发送改期建议</button></view>
          </view><view class="fd-visit-rule"><view class="np-glyph np-i-alert" aria-hidden="true"/><text>建议不会自动改变原已确认时间，由顾客核对并回应。顾客修改或接受须在原预约与建议时间较早者的 6 小时前。</text></view></template>
        </view>
        <text aria-live="polite" v-if="changeError" class="notice np-feedback">{{changeError}}</text>
        <button class="np-action np-primary fd-pending-accept" v-if="detail.appointment_status==='pending'" :disabled="busy" :class="{'fd-off':showReschedule||!!visitReview}" @click="confirm">确认预约</button>
        <button v-if="appointmentEditable && detail.confirmed_start_at && detail.appointment_type==='boarding'" class="secondary np-action np-secondary" :class="{'fd-off':showReschedule||!!visitReview}" @click="beginVisitBoarding">从本预约办理实际入住</button>
        <button class="np-action np-primary fd-arrive-open" v-if="appointmentEditable && detail.confirmed_start_at && detail.appointment_type!=='boarding' && !serviceIds.length" :disabled="serviceBusy" :class="{'fd-off':showReschedule||!!visitReview}" @click="beginVisitReview('arrive')">核实到店</button>
        <button class="np-action np-primary fd-review-submit" v-if="appointmentEditable && detail.confirmed_start_at && detail.appointment_type!=='boarding' && !serviceIds.length" :disabled="serviceBusy || !arrivalAttested" :class="{'fd-off':visitReview!=='arrive'}" aria-label="到店转服务单" @click="convertVisit">从原预约开单</button>
        <button v-for="(id,index) in serviceIds" :key="id" class="secondary np-action np-secondary" :disabled="serviceBusy" @click="selectService(id)">{{detail.items[index]?.pet_name || '宠物'}} · 查看服务</button>
      </view>
      <view v-if="staffTab==='business' && !stockPanel && !productOrderPanel" class="fd-records-surface fd-service-underlay" :class="{'fd-off':businessPane!=='records'}">
        <view v-if="businessTitle==='订单与收银'" class="fd-seg fd-wash-seg"><button v-for="t in cashLists" :key="t.key" class="fd-seg-btn" :class="{'fd-on':businessTab==='holds'?t.key==='holds':t.key===cashListMode}" @click="chooseCashList(t.key)">{{t.label}}</button></view>

        <view v-if="businessTitle==='洗美'" class="fd-seg fd-wash-seg" :class="{'fd-off':washQuery}"><button v-for="g in washGroups" :key="g.key" class="fd-seg-btn" :class="{'fd-on':businessTab===g.key}" @click="business.select(g.key)">{{g.label}}</button></view>

        <view v-if="washQuery" class="fd-wash-query"><text class="fd-section-name">本店记录</text><view class="fd-card">
          <view class="fd-between"><text class="fd-menu-name">{{businessFrom||businessTo?'指定日期范围':businessTab==='history'?'最近 15 天':'当前查询'}}</text><text class="fd-flag" :class="businessError?'wait':businessBusy||!businessLoaded?'hint':washResultCount?'go':'neutral'">{{businessError?'读取失败':businessBusy?'正在读取':!businessLoaded?'待查询':washResultCount?'有记录':'无结果'}}</text></view>
          <view class="fd-between"><text>手机号或关键词</text><text>{{businessPhone||'未限定'}}</text></view><view class="fd-between"><text>业务类型</text><text>{{businessTypes[businessTypeKeys.indexOf(businessType)]||'未限定'}}</text></view><view class="fd-between"><text>分组</text><text>{{businessLabels[businessViews.indexOf(businessTab)]}}</text></view>
          <view v-if="businessFrom||businessTo" class="fd-between"><text>日期范围</text><text>{{businessFrom||'默认'}} 至 {{businessTo||'默认'}}</text></view>
          </view><text class="fd-section-name">当前情况</text><text class="fd-muted">记录按门店实际查询显示；查询和读取不会更改原单。</text></view>
        <view v-if="washQuery" class="fd-visit-choice fd-query-choices"><button class="fd-card-button" @click="washEditing=!washEditing">{{washEditing?'收起查询条件':'编辑查询条件'}}</button></view>
        <view class="fd-card" :class="{'fd-off':(businessTitle==='洗美'||businessTitle==='订单与收银')&&(!washFilters||washQuery&&!washEditing)}"><text v-if="businessTab==='history' && !businessFrom && !businessTo" class="fd-muted">默认查询北京时间最近 15 天；可指定日期范围。</text>
        <text class="fd-section-name">查询与筛选</text>

        <view class="fd-related-records"><text class="fd-field-label">其他寄养查询</text>
        <button class="secondary np-action np-secondary" @click="showBoardings('in_store')">寄养管理</button>
        <button class="secondary np-action np-secondary" @click="showBoardings('pending_settlement')">已离店待结（无须先挂单）</button></view>
        <picker class="np-field np-picker" :range="businessLabels" @change="business.select(businessViews[Number($event.detail.value)])">
          {{businessLabels[businessViews.indexOf(businessTab)]}}
        </picker>
        <template v-if="businessTab==='holds'">
          <input aria-label="手机号、微信、宠物昵称或订单号" class="np-field" v-model="businessPhone" placeholder="手机号、微信、宠物昵称或订单号"/>
          <picker class="np-field np-picker" :range="['未解除','已解除']" @change="holdsState=Number($event.detail.value)?'released':'open';business.load()">
            {{holdsState==='open'?'未解除':'已解除'}}
          </picker>
        </template>
        <template v-else>
          <input aria-label="顾客手机号（选填）" class="np-field" v-model="businessPhone" placeholder="顾客手机号（选填）"/>
          <picker class="np-field np-picker" :range="['全部结算状态','未收款','已收款','已免单','部分退款','已退款']"
            @change="businessPayment=paymentFilters[Number($event.detail.value)]">
            结算状态　{{paymentLabel[businessPayment] || '全部'}}
          </picker>
          <picker class="np-field np-picker" mode="date" :value="businessFrom" @change="businessFrom=$event.detail.value">开始日期　{{businessFrom || '默认'}}</picker>
          <picker class="np-field np-picker" mode="date" :value="businessTo" @change="businessTo=$event.detail.value">结束日期　{{businessTo || '默认'}}</picker>
          <button v-if="businessFrom || businessTo" class="secondary np-action np-secondary" @click="businessFrom='';businessTo=''">清除日期</button>
        </template>
        <picker class="np-field np-picker" :range="businessTypes" @change="pickBusinessType(Number($event.detail.value))">
          业务类型　{{businessTypes[businessTypeKeys.indexOf(businessType)] || '全部'}}
        </picker>
        <picker class="np-field np-picker" v-if="businessTab==='history'" :range="['全部服务状态','已完成','已取消','已中止']"
          @change="businessStatus=['','completed','cancelled','interrupted'][Number($event.detail.value)]">
          服务状态　{{serviceStatus[businessStatus] || '全部'}}
        </picker>
        <button :disabled="businessBusy" class="secondary np-action np-secondary" @click="business.load()">查询</button>
        </view><template v-if="businessTab==='holds'">
          <view class="fd-card fd-list fd-hold-list" :class="{'fd-off':!holdRows.length}">
            <button v-for="row in holdRows" :key="row.settlement_id" class="secondary np-action np-secondary fd-menurow fd-hold-row" @click="openHeldOriginal(row)">
              <view class="np-glyph" :class="holdLabels[row.settlement_id]?.glyph||'np-i-receipt'" aria-hidden="true"/>
              <view class="fd-grow">
                <text class="fd-menu-name">{{holdLabels[row.settlement_id]?.title||('订单 '+row.order_id)}}</text>
                <text class="fd-muted">{{row.order_held_at?displayTime(row.order_held_at):'挂单时间待核对'}} · {{row.order_on_hold?'挂单中':row.order_hold_released_at?'已解除挂单':'挂单状态待核对'}}</text>
                <text class="fd-muted">{{holdLabels[row.settlement_id]?.customer?holdLabels[row.settlement_id].customer+' · ':''}}订单 {{row.order_id}}{{row.settlement_scope==='boarding_batch'?' · 批次 '+row.settlement_id:''}}</text>
                <text class="fd-hold-amount">应收 {{row.final_receivable_amount==null?'待确认':'¥'+row.final_receivable_amount}} · {{paymentLabel[row.payment_status]||'收款状态待核对'}}</text>
              </view>
              <view class="np-glyph np-i-right fd-chevron" aria-hidden="true"/>
            </button>
          </view>
        </template>
        <template v-else-if="businessTab==='orders'">
          <view class="fd-card fd-list" :class="{'fd-off':!businessOrders.length}"><button v-for="row in businessOrders" :key="row.order.order_id" class="secondary np-action np-secondary fd-menurow fd-counter-order" :class="{'fd-off':businessTitle==='订单与收银'&&!matchesCashTab(row)}" @click="openBusinessOrder(row)">
            <view class="np-glyph" :class="row.order.order_type==='product'?'np-i-bag':row.order.order_type==='boarding'?'np-i-bed':'np-i-bath'"/><view class="fd-grow"><text class="fd-menu-name">{{row.items.map(item=>item.item_name).join('、') || '原单'}}</text><text class="fd-muted">{{business.person(row)}} · 原单 {{row.order.order_id}} · {{displayTime(row.order.created_at)}}</text><text v-if="productScenario(row)" class="fd-muted">{{productScenario(row)}}</text><text class="fd-muted">应收 {{row.order.final_receivable_amount===null?'待确认':'¥'+row.order.final_receivable_amount}} · 实收 ¥{{row.order.paid_amount}}</text></view><text class="fd-flag">{{paymentLabel[row.order.payment_status]}}</text>
          </button></view><text v-if="businessTitle==='订单与收银' && businessLoaded && !businessBusy && !businessError && businessOrders.length && !businessOrders.some(matchesCashTab)" class="fd-notice fd-neutral">{{businessNext?'当前已加载的原单没有此状态，继续读取可核对更多。':'本店暂无此状态原单。'}}</text>
        </template>
        <template v-else>
          <view class="fd-card fd-list" :class="{'fd-off':!businessServices.length}"><button v-for="row in businessServices" :key="row.service_record_id" class="secondary np-action np-secondary fd-menurow fd-service-list-row" @click="openBusinessService(row)">
            <view class="fd-initial">{{business.pet(row).slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{business.pet(row)}} · {{itemLabel(row)}}</text>
            <text class="fd-muted">{{business.person(business.orderFor(row.order_id))}} · 原单 {{row.order_id}} · {{orderTime(row.order_id)}}</text><text class="fd-muted">{{paymentLabel[business.orderFor(row.order_id)?.order.payment_status||''] || '待核对'}} · 整单应收 {{business.orderFor(row.order_id)?.order.final_receivable_amount!==null && business.orderFor(row.order_id)?.order.final_receivable_amount!==undefined?'¥'+business.orderFor(row.order_id)?.order.final_receivable_amount:'待确认'}}</text></view><text class="fd-flag">{{serviceStatus[row.service_internal_status]}}</text>
          </button></view>
        </template>
        <button v-if="businessTitle==='洗美' || businessTitle==='订单与收银'" class="fd-text-link" @click="washFilters=!washFilters">{{washFilters?'收起筛选':'查询与筛选'}}</button>
        <view v-if="businessTitle==='洗美'&&!washFilters" class="fd-wash-shortcuts"><button class="fd-card-button" @click="openWashQuick('temporary')">临时开单</button><button class="fd-card-button" @click="openWashQuick('member')">会员开单</button></view>
        <text v-if="businessTitle==='订单与收银'" class="fd-notice fd-neutral fd-cash-list-note">线下交易在这里登记；挂单与已收款不是同一件事。</text>
        <button v-if="businessNext" :disabled="businessBusy" class="secondary np-action np-secondary" @click="business.load(true)">更多记录</button>
        <text class="np-empty" v-if="businessLoaded && !businessBusy && !(businessTab==='holds'?holdRows:businessTab==='orders'?businessOrders:businessServices).length">暂无记录</text>
        <text aria-live="polite" v-if="businessError" class="notice np-feedback">{{businessError}}</text>
      </view>
      <StaffBoarding id="staff-boarding" class="fd-boarding-component fd-service-underlay" v-if="boardPanel" :work="boarding" @close="leaveBoardingSurface" @admit="openAdmissionLookup" @pay="cashier.open" @appointment="leaveForAppointment"/>
      <view class="fd-service-underlay" :class="{'fd-off':boardPanel || visitIsolated || staffTab==='me' && staffPane!=='inbox'}"><MessageCenter v-if="staffTab==='workbench' || staffTab==='me'" :inbox="inbox"/></view>

      <view id="staff-service" v-if="service" :data-service-id="service.service_record_id" class="fd-service-pages" :class="{'fd-off':!serviceIsolated,'fd-photo-active':servicePane==='photos'&&!!photoNextPane}">
        <view class="fd-navtitle"><button class="fd-back" aria-label="返回服务上一级" :disabled="serviceBusy || payBusy" @click="leaveServicePage"><view class="np-glyph np-i-back"/></button><text>{{servicePageTitle}}</text></view>
        <view class="fd-card fd-svc-info" :class="{'fd-off':!['detail','check','check-read','care','photos','finish'].includes(servicePane)}">
          <view class="fd-between"><text class="fd-section-name">{{servicePetName}} · {{serviceLabels[service.service_type]}}</text><text class="fd-flag" :class="service.service_internal_status==='completed'?'hint':'go'">{{serviceStatus[service.service_internal_status]}}</text></view>
          <text class="fd-muted">{{serviceCustomerName?serviceCustomerName+' · ':''}}原单 {{service.order_id}} · 服务 {{service.service_record_id}}</text>
          <view class="fd-pet-record fd-service-profile" v-if="servicePetInfo"><view class="fd-initial">{{servicePetName.slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{servicePetName}}</text><text class="fd-muted">{{petTypes[servicePetInfo.pet_type] || '宠物'}}{{servicePetInfo.pet_breed?' · '+servicePetInfo.pet_breed:''}}</text></view></view>
          <text class="fd-muted" v-if="servicePane==='detail'&&service.service_internal_status==='completed'&&service.service_summary">{{service.service_summary}}</text>
          <text v-if="service.service_started_at && servicePane==='detail'" class="fd-muted">实际开始 {{displayTime(service.service_started_at)}}</text>
          <text v-if="service.service_completed_at && servicePane==='detail'" class="fd-muted">实际完成 {{displayTime(service.service_completed_at)}}</text>
        </view>
        <view v-if="servicePane==='detail'" class="fd-card fd-list fd-service-menu">
          <button v-if="service.service_internal_status==='not_started'" class="fd-menurow" @click="servicePane='check'"><view class="np-glyph np-i-check"/><view class="fd-grow"><text class="fd-menu-name">服务前检查</text><text class="fd-muted">核对本宠；未选择不等于正常</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
          <button v-if="service.service_internal_status==='in_progress'" class="fd-menurow" @click="servicePane='check-read'"><view class="np-glyph np-i-check"/><view class="fd-grow"><text class="fd-menu-name">服务前检查记录</text><text class="fd-muted">{{Object.keys(checks).length?'本次已记录 '+Object.keys(checks).length+' 项':'暂无本次可读检查记录'}}</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
          <button class="fd-menurow" @click="servicePane='photos'"><view class="np-glyph np-i-photo"/><view class="fd-grow"><text class="fd-menu-name">护理照片</text><text class="fd-muted">七部位前后独立选填；未上传不作已保存</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
          <button v-if="service.service_internal_status==='in_progress'" class="fd-menurow fd-svc-final-cta" @click="servicePane='finish'"><view class="np-glyph np-i-check"/><view class="fd-grow"><text class="fd-menu-name">完成前复检</text><text class="fd-muted">只完成本次本宠，不登记收款</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
          <button v-if="service.service_internal_status==='completed'" class="fd-menurow" @click="servicePane='edit-result'"><view class="np-glyph np-i-list"/><view class="fd-grow"><text class="fd-menu-name">更正普通说明</text><text class="fd-muted">仅更新当前允许的普通说明或补图</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
          <button class="fd-menurow" :class="{'fd-svc-final-cta':service.service_internal_status==='completed'}" :disabled="payBusy" @click="openServiceSettlement"><view class="np-glyph np-i-receipt"/><view class="fd-grow"><text class="fd-menu-name">本次结算</text><text class="fd-muted">核对原单与实际收款状态</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
        </view>
        <text v-if="servicePane==='check'" class="fd-notice">逐项如实记录，不默认正常，不作诊断。</text>
        <view :class="{'fd-off':servicePane!=='detail'}">        <button v-if="!detail && serviceIds.length>1" v-for="(id,index) in serviceIds" :key="id"
          class="secondary np-action np-secondary" @click="selectService(id)">宠物 {{index+1}} · 查看服务</button>
        </view><view class="fd-card fd-check-card" :class="{'fd-off':service.service_internal_status==='not_started'?servicePane!=='check':service.service_internal_status==='in_progress'?servicePane!=='check-read':servicePane!=='detail'}">
        <view v-for="part in (service.service_type==='other'?careChecks:parts)" :key="part.key" class="row np-row">
          <text v-if="service.service_internal_status==='not_started'" class="fd-field-label">{{part.label}}</text><picker class="np-field np-picker" v-if="service.service_internal_status==='not_started'" :range="part.tags" @change="work.choose(part.key,Number($event.detail.value))">
            {{checks[part.key]?checkLabel(part.key):'未检查'}}
          </picker>
          <view v-else class="fd-between"><text>{{part.label}}</text><text>{{checks[part.key]?checkLabel(part.key):'未记录'}}</text></view>
          <input class="np-field" v-if="service.service_internal_status==='not_started' && checks[part.key]" v-model="checks[part.key].note" maxlength="500" :placeholder="checks[part.key].result==='no_obvious_issue'?'说明（选填）':'检查情况（必填）'"/>
          <text v-else-if="checks[part.key]?.note">{{checks[part.key].note}}</text>
        </view>
        <view v-if="hasFlags">主人决定　{{decision==='continue'?'同意继续':decision==='stop'?'停止':'请选择'}}</view>
        <picker class="np-field np-picker" v-if="hasFlags && service.service_internal_status==='not_started'" :range="['同意继续','停止']" @change="decision=Number($event.detail.value)===0?'continue':'stop'">选择主人决定</picker>
        <button class="np-action np-primary" v-if="service.service_internal_status==='not_started'" :disabled="serviceBusy" @click="startSelected">开始服务</button>
        </view><template v-if="service.service_internal_status==='in_progress'"><view class="fd-card fd-finish-form" :class="{'fd-off':servicePane!=='finish'}"><text class="fd-field-label">是否有新增异常</text>
          <picker class="np-field np-picker" :range="['未发现新增异常','有新增异常']" @change="abnormal=Number($event.detail.value)===1">{{abnormal===null?'待核对':abnormal?'有新增异常':'无新增异常'}}</picker>
          <textarea aria-label="新增异常说明" class="np-field np-area" v-if="abnormal" v-model="postNote" maxlength="500" placeholder="新增异常说明"/>
          <text class="fd-field-label">本次服务说明（选填）</text><textarea aria-label="服务小结（选填）" class="np-field np-area" v-model="serviceSummary" maxlength="2500" placeholder="服务小结（选填）"/>
          <button class="np-action np-primary" :disabled="serviceBusy" @click="completeSelected">完成服务</button><text class="fd-muted">完成后顾客可查看记录，结算单独办理。</text></view>
        </template>
        <view v-if="service.service_internal_status==='completed'" class="fd-card fd-service-post" :class="{'fd-off':servicePane!=='detail'}">复检　{{abnormal===null?'未核实':abnormal?'有新增异常':'无新增异常'}}　{{postNote}}</view>
        <view v-if="servicePane==='interrupt' && service.service_internal_status==='in_progress' && stopDraft" class="fd-card fd-stop-form">
          <text class="fd-service-name">{{servicePetName || '本次宠物'}} · {{serviceLabels[service.service_type]}}</text>
          <view class="fd-notice fd-neutral">中止后可稍后核对费用，不能恢复原服务。顾客不再查看本次服务过程或照片，不发送中止通知，也不自动收款。</view>
          <text class="fd-field-label">说明（选填）</text><textarea aria-label="中止说明（选填）" class="np-field np-area" v-model="serviceReason" maxlength="255" placeholder="只记本次实际情况"/>
          <view v-if="singleStopPet"><text class="fd-field-label">中止后实际应收（选填，元）</text><input aria-label="中止后实际应收草稿" class="np-field" type="digit" maxlength="20" v-model="stopAmount" placeholder="可在原单稍后确认"/><text class="fd-muted">在这里填写只是草稿；中止成功后仍须在原单明确保存费用。</text></view>
          <text v-else class="fd-muted">未核实为单宠原单，不在这里填写单宠收费；请从原单核对整单应收。</text>
          <button class="fd-card-button fd-stop-final" :disabled="serviceBusy||stopConfirming" @click="confirmStop">{{stopConfirming?'正在核对中止…':'确认本次中止'}}</button>
        </view>
        <button v-if="servicePane==='detail' && service.service_internal_status==='interrupted'" class="fd-card-button" :disabled="payBusy||serviceBusy" @click="openStoppedFee()">明确中止费用</button>
        <view :class="{'fd-off':servicePane!=='detail'}"><input aria-label="操作原因（选填）" class="np-field" v-if="['not_started','in_progress','completed'].includes(service.service_internal_status)"
          :class="{'fd-off':service.service_internal_status==='in_progress'}" v-model="serviceReason" placeholder="操作原因（选填）" maxlength="255"/>
        <button v-if="service.service_internal_status==='not_started'" class="secondary np-action np-secondary" :disabled="serviceBusy" @click="serviceEdit('cancel')">取消服务</button>
        <button v-if="service.service_internal_status==='in_progress'" class="secondary np-action np-secondary" :disabled="serviceBusy" @click="serviceEdit('interrupt')">中止服务</button>
        </view><template v-if="service.service_internal_status==='completed'"><view class="fd-card fd-service-edit-card" :class="{'fd-off':servicePane!=='edit-result'}"><text class="fd-field-label">本次服务说明（可清空）</text>
          <textarea aria-label="更正普通说明（可清空）" class="np-field np-area" v-model="serviceSummary" maxlength="2500" placeholder="更正普通说明（可清空）"/>
          <button class="secondary np-action np-secondary fd-reopen-primary" aria-label="保存普通说明或补图" :disabled="serviceBusy" @click="serviceEdit('result')">保存说明</button><view class="fd-edit-note"><view class="np-glyph np-i-alert" aria-hidden="true"/><text>只改普通说明或已有权限范围内的照片，不改账、不重复通知。</text></view></view>
          <button v-if="!settlement || settlement.order_id!==service.order_id || settlement.settlement_status==='pending'" class="fd-card-button" :class="{'fd-off':servicePane!=='detail'}" @click="servicePane='reopen'">核对重新处理条件</button>
          <view v-if="servicePane==='reopen'" class="fd-card fd-reopen-card">
            <view class="fd-reopen-notice"><view class="np-glyph np-i-alert" aria-hidden="true"/><text>仅未结算且符合条件的服务可重新处理；原结果保留，不能直接改账。</text></view>
            <text class="fd-field-label">原因（选填）</text>
            <textarea aria-label="重新处理原因（选填）" class="np-field np-area fd-reopen-reason" v-model="serviceReason" maxlength="255" :disabled="serviceBusy"/>
          </view>
          <button :class="{'fd-off':servicePane!=='reopen'}" v-if="!settlement || settlement.order_id!==service.order_id || settlement.settlement_status==='pending'"
            class="secondary np-action np-secondary fd-reopen-primary" aria-label="重新处理" :disabled="serviceBusy" @click="serviceEdit('reopen')">确认重新处理</button>
        </template>
        <template v-if="service.service_type!=='other' && ['not_started','in_progress','completed'].includes(service.service_internal_status)
          && (!settlement || settlement.order_id!==service.order_id || settlement.settlement_status==='pending')">
          <button class="secondary np-action np-secondary" :disabled="serviceBusy" :class="{'fd-off':servicePane!=='detail'}" @click="toggleCare">追加护理</button>
          <template v-if="showCare && careFor===service.service_record_id"><view class="fd-card" :class="{'fd-off':servicePane!=='care'}"><text class="fd-section-name">同一宠物的原服务</text><view class="fd-between"><text>原主服务</text><text>{{baseServiceLine?.item_name || serviceLabels[service.service_type]}}</text></view><view class="fd-between" v-if="baseServiceLine"><text>本宠主项原价</text><text>¥{{baseServiceLine.item_original_unit_price}}</text></view><text class="fd-muted">护理加项共用原进度，不新开独立服务单。</text>
            <picker class="np-field np-picker" :range="careItems" range-key="service_item_name" @change="selectCare(Number($event.detail.value))">
              护理项目　{{careItems.find(item=>item.service_item_id===careProject)?.service_item_name || '请选择'}}
            </picker>
            <text class="fd-field-label">本次护理价格（元）</text><input aria-label="护理项目原价（元）" class="np-field" v-model="carePrice" type="digit" maxlength="20" placeholder="护理项目原价（元）"/>
            <view v-if="carePreviewAmount" class="fd-between"><text>主项与本次加项小计</text><text>¥{{carePreviewAmount}}</text></view><text v-if="careProject && careAlreadyOnOrder" class="fd-muted">本宠原单已有此护理，不要重复添加。</text>
            <button class="np-action np-primary" :disabled="serviceBusy || payBusy" @click="addCare" :loading="serviceBusy">加入原单</button></view>
          </template>
        </template>
        <view :class="{'fd-off':servicePane!=='billing'}"><button class="secondary np-action np-secondary" :disabled="payBusy" @click="cashier.open(service.order_id)">重新核对原单与收款</button></view>
        <view :class="{'fd-off':servicePane!=='photos'}"><text class="fd-muted">选图只暂存在本次服务，不会自动上传。照片选填，未收到服务端回执前不算已保存到服务器。</text><view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-photo"/></view>洗护前后照片（选填）</view>
        <view v-for="part in photoParts" :key="part.key" class="fd-card fd-photo-pair">
          <text>{{part.label}}</text>
          <view v-for="side in stages" :key="side">
            <text>{{side==='before'?'洗前':'洗后'}}　{{photoSlot(part.key,side)}}</text>
            <template v-if="['not_started','in_progress','completed'].includes(service.service_internal_status)">
              <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="serviceBusy" @click="work.choosePhoto(part.key,side)">选图</button>
              <button v-if="photoDrafts[service.service_record_id]?.[part.key+':'+side]" class="secondary np-action np-secondary np-inline" size="mini" :disabled="serviceBusy" @click="work.removePhoto(part.key,side)">移除</button>
            </template>
          </view>
        </view>
        <view v-if="photoNextPane" class="fd-photo-next-bar">
          <text class="fd-muted" aria-live="polite">{{photoDraftCount?'本次暂存 '+photoDraftCount+' 张，未上传':'照片选填，可直接继续'}} · 下一步：{{photoNextLabel}}</text>
          <button class="fd-card-button fd-primary fd-photo-next" aria-label="保存并进入下一步" :disabled="serviceBusy||payBusy" @click="savePhotoDraftAndNext">保存并进入下一步</button>
        </view>
      </view></view>

        <view id="staff-batches" v-if="bill?.order.order_type==='boarding'" class="card np-card fd-service-bill-underlay">
          <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-bed"/></view>寄养原单 {{bill.order.order_id}} · 分批离店</view>
          <text v-if="!bill.settlements.length">尚未确认离店批次，没有可收款项。</text>
          <button v-for="b in bill.settlements" :key="b.settlement_id" class="secondary np-action np-secondary" @click="cashier.open(b.order_id,b.settlement_id)">
            批次 {{b.settlement_id}} · {{b.boarding_ids.length}} 只 · {{paymentLabel[b.payment_status]}} · 应收 ¥{{b.final_receivable_amount ?? '待确认'}}
          </button>
          <button v-for="id in bill.boarding_ids" :key="id" class="secondary np-action np-secondary" @click="openBoardRow(id)">打开寄养记录 {{id}}</button>
        </view>
        <view id="staff-settlement" v-if="bill && settlement" class="card np-card fd-service-bill-underlay">
          <view v-if="cashFocused" class="fd-navtitle"><button class="fd-back" aria-label="返回原单上一级" :disabled="payBusy" @click="backCashScreen"><view class="np-glyph np-i-back"/></button><text>{{cashTitle}}</text></view>
          <view class="fd-card fd-cash-hero" :class="{'fd-off':cashPane==='price-review'||cashPane==='hold'||cashPane==='price'}"><view class="fd-between"><text class="fd-menu-name">{{cashHeroName}}</text><text class="fd-flag" :class="settlement.settlement_status==='paid'?'yes':'wait'">{{paymentLabel[settlement.payment_status]}}</text></view><text class="fd-muted">原单 {{bill.order.order_id}}{{settlement.settlement_scope==='boarding_batch'?' · 本次离店批次 '+settlement.settlement_id:''}}</text>
            <view class="fd-between fd-cash-total"><text>最终应收</text><text class="fd-money">{{cashMoney(settlement.final_receivable_amount)}}</text></view><view class="fd-between"><text>原始应收</text><text>{{cashMoney(settlement.original_receivable_amount)}}</text></view><view class="fd-between"><text>实收</text><text>¥{{settlement.paid_amount}}</text></view>
            <view v-if="settlement.settlement_scope==='boarding_batch'" class="fd-muted">仅处理本批 {{settlement.boarding_ids.length}} 只宠物，其他离店批次不变。</view>
            <view v-if="settlement.coupon_instance_id && settlement.settlement_status==='pending' && !cExtended">本批已锁券，请先按原单流程核对，不能绕过券锁更改应收。</view>
            <view v-if="settlement.coupon_instance_id && settlement.settlement_status!=='pending'">本批已核销优惠券 {{settlement.coupon_instance_id}}</view>
          </view>
          <view :class="{'fd-off':cashPane!=='detail'}">
          <button class="fd-card-button" v-for="id in bill.service_record_ids" :key="id" :disabled="payBusy || serviceBusy" @click="showCashService(id)">{{bill.service_record_ids.length===1?'查看本次服务':'查看服务 #'+id}}</button>
          <button v-if="attributionOrder" class="fd-text-link" @click="cashAttributionOpen=!cashAttributionOpen">{{cashAttributionOpen?'收起业绩归属':'核对业绩归属'}}</button>
          <LocalSupplement v-if="supplementVisible" :work="supplement"/>
          <button v-if="refundReadable" class="secondary np-action np-secondary" @click="openRefund('order',bill.order.order_id,settlement.settlement_id)">核对本批原路退款</button>
          <view v-if="settlement.order_held_at">挂单时间　{{displayTime(settlement.order_held_at)}}</view>
          <view v-if="settlement.order_hold_released_at">解除时间　{{displayTime(settlement.order_hold_released_at)}}</view>
          </view><template v-if="settlement.settlement_status==='pending' && (bill.order.order_type!=='product' || dueForPayment)">
            <button class="fd-card-button" :class="{'fd-off':cashPane!=='detail'}" :disabled="cashierBlocked || couponBlocked || !!settlement.coupon_instance_id" @click="openCashScreen('price')">调整应收</button>
            <view class="fd-card fd-price-entry" :class="{'fd-off':cashPane!=='price'&&cashPane!=='hold'}"><text class="fd-section-name fd-cash-edit-title">{{cashHeroName}}</text><text class="fd-muted fd-original-ref">原单 {{bill.order.order_id}}</text><view class="fd-between fd-before-amount"><text>{{cashPane==='hold'?'本次应收':'调前应收'}}</text><text class="fd-money">{{cashMoney(settlement.final_receivable_amount)}}</text></view><view v-if="cashPane==='price' && stoppedFeeActive" class="fd-notice fd-neutral">只核对原整单实际应收，不改变已中止的服务，不代表已经收款。</view><text class="fd-field-label">{{cashPane==='price'?(stoppedFeeActive?'中止后本单实际应收（元）':'调整后最终应收（元）'):'挂单原因（选填）'}}</text>

            <input :class="{'fd-off':cashPane!=='price'}" aria-label="新的整单或本批应收" class="np-field" type="digit" v-model="newReceivable" placeholder="新的整单或本批应收" maxlength="20"/>
            <view v-if="cashPane==='price'&&stoppedFeeActive"><text class="fd-field-label">收费说明（选填）</text><textarea class="np-field np-area" aria-label="收费说明（选填）" v-model="settlementReason" maxlength="255" placeholder="只记录当次实际情况"/></view>
            <text v-if="cashPane==='price'&&!stoppedFeeActive" class="fd-field-label">更改应收原因（选填）</text><textarea class="np-field np-area fd-optional-reason" :class="{'fd-off':cashPane==='price'&&stoppedFeeActive}" v-model="settlementReason" :placeholder="bill.order.order_type==='product'?'更改应收原因（选填）':'改应收／挂单原因（选填）'" maxlength="255"/>
            <text v-if="cashPane==='price'" class="fd-muted">原始金额保留；调为 0 后仍需另行明确免单并填写原因。</text><text v-else class="fd-muted">原因仅本店可见；挂单不是收款。</text></view>
            <button v-if="cashPane==='price'" class="fd-card-button fd-primary fd-cash-last" :disabled="cashierBlocked || couponBlocked || !!settlement.coupon_instance_id" @click="reviewCashAmount">{{stoppedFeeActive?'核对中止费用':'核对调前和调后'}}</button>
            <view v-if="cashPane==='price-review' && priceReviewed" class="fd-card fd-price-check"><text class="fd-muted">原单 {{bill.order.order_id}} · 结算 {{settlement.settlement_id}}</text><view class="fd-between"><text>调整前应收</text><text>{{cashMoney(settlement.final_receivable_amount)}}</text></view><view class="fd-between"><text>调整后应收</text><text class="fd-money">¥{{priceReviewed.amount}}</text></view><view class="fd-between"><text>调整说明</text><text>{{priceReviewed.reason||'未填写'}}</text></view></view>
            <button class="secondary np-action np-secondary fd-cash-commit fd-cash-last" :class="{'fd-off':cashPane!=='price-review'||!priceReviewCurrent()}" :disabled="cashierBlocked || couponBlocked || !!settlement.coupon_instance_id" @click="cashier.change('receivable')">{{stoppedFeeActive?'确认费用，不收款':'确认调整应收'}}</button>
            <button v-if="bill.order.order_type!=='product' && !settlement.order_on_hold && dueForPayment && settlement.final_receivable_amount!==null" :class="{'fd-off':cashPane!=='detail'}" class="fd-card-button" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="openCashScreen('hold')">办理挂单</button>
            <button v-if="bill.order.order_type!=='product' && !settlement.order_on_hold && dueForPayment && settlement.final_receivable_amount!==null" :class="{'fd-off':cashPane!=='hold'}"
              class="secondary np-action np-secondary fd-cash-last" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="cashier.change('hold')">确认挂单</button>
            <template v-if="bill.order.order_type!=='product' && settlement.order_on_hold">
              <button class="fd-card-button" :class="{'fd-off':cashPane!=='detail'}" @click="openCashScreen('contact')">核对挂单跟进</button><view class="fd-card fd-hold-contact" :class="{'fd-off':cashPane!=='contact'}"><text class="fd-section-name">本次人工联系</text><text class="fd-muted">原单挂单时间：{{settlement.order_held_at?displayTime(settlement.order_held_at):'待核对'}}。此处仅登记本次线下沟通，原单不返回以往沟通备注。</text>
              <picker class="np-field np-picker" mode="date" :value="contactDay" @change="contactDay=$event.detail.value">联系日期　{{contactDay || '选填'}}</picker>
              <picker class="np-field np-picker" mode="time" :value="contactTime" @change="contactTime=$event.detail.value">联系时间　{{contactTime || '选填'}}</picker>
              <input aria-label="沟通备注（仅本店）" class="np-field" v-model="contactNote" placeholder="沟通备注（仅本店）" maxlength="500"/>
              <button class="secondary np-action np-secondary" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="cashier.change('hold-contact')">登记人工联系</button>
              <button class="secondary np-action np-secondary" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="cashier.change('release-hold')">解除挂单</button></view>
            </template>
          </template>
          <view v-if="cExtended && bill.customer_id && dueForPayment && settlement.settlement_status==='pending'" class="row np-row" :class="{'fd-off':cashPane!=='pay'}">
            <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-coupon"/></view>本批优惠券</view>
            <view v-if="quoted && cQuote">已锁券 {{settlement.coupon_instance_id}} · 锁定至 {{quoteExpiry(cQuote)}}</view>
            <view aria-live="polite" v-if="couponBlocked" class="notice np-feedback">锁券凭证不在当前会话或已过期。请刷新原单，不能按未用券结算。</view>
            <button v-if="quoted" class="secondary np-action np-secondary" :disabled="cashierBlocked" @click="cashier.releaseCoupon()">释放已选券</button>
            <button class="secondary np-action np-secondary" :disabled="cashierBlocked" @click="cashier.listCoupons()">查看可用优惠券</button>
            <button class="secondary np-action np-secondary" :disabled="payBusy" @click="cashier.refreshOriginal()">刷新结算原单</button>
            <template v-if="couponOpen">
              <text class="np-loading" v-if="couponLoading">正在核对本批适用的券…</text>
              <text aria-live="polite" v-if="couponError" class="notice np-feedback">{{couponError}}</text>
              <text v-if="couponLoaded && !candidateCoupons.length && !couponError">当前没有其他可选优惠券。</text>
              <button v-for="c in candidateCoupons" :key="c.coupon_instance_id" class="secondary np-action np-secondary" :disabled="cashierBlocked || couponBlocked"
                @click="cashier.selectCoupon(c.coupon_instance_id)">选用 {{c.coupon_name}} · {{formatCouponTerms(c.terms)}} · 有效至 {{displayTime(c.valid_until)}}</button>
              <button v-if="couponNext" class="secondary np-action np-secondary" :disabled="cashierBlocked || couponLoading" @click="cashier.listCoupons(true)">更多可用券</button>
            </template>
          </view>
          <template v-if="settlement.settlement_status==='pending' && dueForPayment && settlement.final_receivable_amount && settlement.final_receivable_amount!=='0.00'">
            <button class="fd-card-button fd-primary fd-cash-last" :class="{'fd-off':cashPane!=='detail'}" :disabled="cashierBlocked || couponBlocked" @click="openCashScreen('pay')">登记实收</button><view class="fd-card fd-cash-entry" :class="{'fd-off':cashPane!=='pay'}"><text class="fd-notice fd-neutral">仅登记已经实际收到的线下款项，不发起微信支付，不自动扣取外部账户。</text>
            <template v-if="cExtended">
              <picker class="np-field np-picker" :range="cModeOptions.map(m=>collectionLabels[collectionModes.indexOf(m)])" :value="cModeOptions.indexOf(cMode)" :disabled="cashierBlocked"
                @change="cashier.setMode(cModeOptions[Number($event.detail.value)])">结算方式　{{collectionLabels[collectionModes.indexOf(cMode)]}}</picker>
              <view v-if="cMode!=='single' && bill.customer_id">
                <text v-if="cWallet">当前钱包 ¥{{cWallet.available_balance}}（本金 ¥{{cWallet.principal_balance}} · 赠送 ¥{{cWallet.bonus_balance}}）</text>
                <text aria-live="polite" v-if="cWalletError" class="notice np-feedback">{{cWalletError}}</text>
                <button class="secondary np-action np-secondary" :disabled="cWalletLoading || cashierBlocked" @click="cashier.loadWallet()">{{cWalletLoading?'读取钱包中…':'刷新会员余额'}}</button>
              </view>
              <view v-if="cMode==='wallet'">本次从会员钱包实扣 ¥{{settlement.final_receivable_amount}}，先本金后赠送金，以服务端记账为准。</view>
              <template v-else>
                <view>{{cMode==='combo'?'渠道一实收（元）':'本单实收（元）'}}</view>
                <input aria-label="填写实收金额" class="np-field" type="digit" v-model="receivedAmount" placeholder="填写实收金额" maxlength="20" :disabled="cashierBlocked"/>
                <picker class="np-field np-picker" :range="cMode==='combo'&&bill.customer_id?extendedLabels:methodLabels" :value="method<0?0:method" :disabled="cashierBlocked"
                  @change="method=Number($event.detail.value)">实际收款渠道　{{(cMode==='combo'&&bill.customer_id?extendedLabels:methodLabels)[method] || '请选择'}}</picker>
              </template>
              <template v-if="cMode==='combo'">
                <view>渠道二实收（元）</view>
                <input aria-label="填写第二渠道实收" class="np-field" type="digit" v-model="cSecondAmount" placeholder="填写第二渠道实收" maxlength="20" :disabled="cashierBlocked"/>
                <picker class="np-field np-picker" :range="bill.customer_id?extendedLabels:methodLabels" :value="cSecondMethod<0?0:cSecondMethod" :disabled="cashierBlocked"
                  @change="cSecondMethod=Number($event.detail.value)">第二收款渠道　{{(bill.customer_id?extendedLabels:methodLabels)[cSecondMethod] || '请选择'}}</picker>
              </template>
            </template>
            <template v-else>
              <view>本单实收（元）</view>
              <input aria-label="填写本单实收" class="np-field" type="digit" v-model="receivedAmount" placeholder="填写本单实收" maxlength="20"/>
              <picker class="np-field np-picker" :range="methodLabels" :value="method<0?0:method" @change="method=Number($event.detail.value)">实际收款渠道　{{methodLabels[method] || '请选择'}}</picker>
            </template>
            <template v-if="!cExtended || cMode!=='wallet'">
              <picker class="np-field np-picker" mode="date" :value="payDay" :disabled="cashierBlocked" @change="payDay=$event.detail.value">实际线下收款日期　{{payDay}}</picker>
              <picker class="np-field np-picker" mode="time" :value="payTime" :disabled="cashierBlocked" @change="payTime=$event.detail.value">实际线下收款时间　{{payTime}}</picker>
            </template>
            <button class="np-action np-primary fd-cash-last" :disabled="cashierBlocked || couponBlocked" @click="cashier.record()">{{cExtended?'确认结算':'登记已收款'}} ¥{{settlement.final_receivable_amount}}</button></view>
          </template>
          <template v-else-if="settlement.settlement_status==='pending' && dueForPayment && settlement.final_receivable_amount==='0.00'">
            <button class="fd-card-button" :class="{'fd-off':cashPane!=='detail'}" :disabled="cashierBlocked || couponBlocked" @click="openCashScreen('pay')">核对免单</button><view class="fd-card" :class="{'fd-off':cashPane!=='pay'}">
            <view>当前应收为 0 元，尚未结算。</view>
            <textarea aria-label="免单原因（必填）" class="np-field np-area" v-model="waiverReason" :disabled="cashierBlocked || couponBlocked" placeholder="免单原因（必填）" maxlength="255"/>
            <view v-if="bill.order.order_type==='product'">确认免单即成交，并一次出库。不登记虚假付款。</view>
            <button class="np-action np-primary fd-cash-last" :disabled="cashierBlocked || !waiverReason.trim() || couponBlocked" @click="cashier.waive()">确认免单</button></view>
          </template>
          <view v-else-if="settlement.settled_at">{{settlement.settlement_status==='waived'?'已免单':'已结算'}}　{{displayTime(settlement.settled_at)}}</view>
          <view v-else-if="settlement.settlement_status==='pending'">{{bill.order.order_type==='product'?'门店确认预占并核对应收后才可收款或免单':'完成本单业务并确认应收后才可收款或免单'}}</view>
        </view>
        <view v-if="cPending && cExtended" class="card np-card fd-service-bill-underlay">
          <text>结果尚未确认，请核实订单 {{cPending.orderId}} 的上次操作，不要重新登记。</text>
          <button class="np-action np-primary" :disabled="payBusy" @click="cashier.retry()">核实上次结算操作</button>
          <button class="secondary np-action np-secondary" :disabled="payBusy" @click="cashier.refreshOriginal()">刷新原单状态</button>
        </view>
        <view v-if="cReceipt && cConfirmed" class="card np-card fd-service-bill-underlay">
          <view>{{cReceipt}}</view>
          <view>订单 {{cConfirmed.order_id}} · 结算 {{cConfirmed.settlement_id}} · 实收 ¥{{cConfirmed.paid_amount}}</view>
          <button class="secondary np-action np-secondary" :disabled="payBusy" @click="cashier.refreshOriginal()">刷新原单详情</button>
        </view>
        <text aria-live="polite" v-if="payError" class="notice np-feedback fd-service-bill-underlay">{{payError}}</text>
      <view class="fd-service-bill-underlay fd-attrib-parent" :class="{'fd-off':!attributionFocused&&(boardPanel && (boarding.rateOpen.value || boarding.care.value || boarding.checkout.value) || cashFocused && (cashPane!=='detail'||!cashAttributionOpen))}"><view v-if="attributionFocused" class="fd-navtitle"><button class="fd-back" aria-label="返回归属原单" :disabled="attributionEditor?.working" @click="exitAttribution"><view class="np-glyph np-i-back"/></button><text>更正归属</text></view><OrderAttribution ref="attributionEditor" @editor="focusAttribution" v-if="attributionOrder" :key="perfIdentity+':'+attributionOrder.order.order_id" :api="api" :order="attributionOrder" @fresh="syncAttribution"/></view>
      <view class="fd-service-underlay" v-if="staffTab==='me' && staffPane==='overview'">
        <view class="fd-list fd-card"><button class="fd-menurow" @click="staffPane='profile'"><view class="np-glyph np-i-user"/><view class="fd-grow"><text class="fd-menu-name">{{context.staff_context.staff_display_name}} · {{context.staff_context.role_key==='merchant_owner'?'老板':'店员'}}</text><text class="fd-muted">{{deskStore||'本店'}} · 在职</text></view><text>›</text></button></view>
        <view class="fd-list fd-card"><button class="fd-menurow" aria-label="我的业绩" @click="openOwnPerformance"><view class="np-glyph np-i-chart"/><text class="fd-grow">我的业绩</text><text>›</text></button><button class="fd-menurow" aria-label="站内消息" @click="staffPane='inbox'"><view class="np-glyph np-i-bell"/><text class="fd-grow">站内消息</text><text>›</text></button><button class="fd-menurow" aria-label="返回顾客端" @click="leaveWorkbench"><view class="np-glyph np-i-user"/><text class="fd-grow">返回顾客端</text><text>›</text></button></view>
        <view class="fd-list fd-card"><button class="fd-menurow" @click="staffPane='security'"><view class="np-glyph np-i-shield"/><view class="fd-grow"><text class="fd-menu-name">账号与安全</text></view><view class="np-glyph np-i-right fd-chevron"/></button></view>
        <view v-if="context.staff_context.role_key==='merchant_owner'" class="fd-list fd-card"><button class="fd-menurow" @click="staffPane='owner'"><view class="np-glyph np-i-brief"/><view class="fd-grow"><text class="fd-menu-name">老板管理</text><text class="fd-muted">仅限本店老板</text></view><text>›</text></button></view>
      </view>
      <view class="fd-service-underlay" :class="{'fd-off':staffPane!=='performance'}"><StaffPerformance v-if="staffTab==='me'" ref="personalReport" surface="me" :key="perfIdentity+':me'" :api="api" @order="openQuickOrder" @store-orders="openStoreListFromReport"/></view>
      <view v-if="staffTab==='me'" class="card np-card fd-card fd-staff-profile fd-service-underlay" :class="{'fd-off':staffPane!=='profile'}">
        <button class="secondary np-action np-secondary np-link-row fd-profile-return" @click="leaveWorkbench"><view class="np-glyph np-i-user" aria-hidden="true"/>返回顾客端</button>
        <view class="fd-facts fd-staff-profile-facts">
          <view class="fd-between"><text>本人称呼</text><text>{{context.staff_context.staff_display_name}}</text></view><view class="fd-between"><text>角色</text><text>{{context.staff_context.role_key==='merchant_owner'?'老板':'店员'}}</text></view>
          <view class="fd-between"><text>门店</text><text>{{deskStore || '门店名称待核对'}}</text></view><view class="fd-between"><text>状态</text><text>在职</text></view>
        </view>
        <view class="heading np-heading">修改本人称呼</view>
        <input class="np-field" v-model="newName" aria-label="修改本人称呼" :placeholder="context.staff_context.staff_display_name || '填写称呼'" maxlength="64"/>
        <button class="secondary np-action np-secondary" :disabled="manageBusy" @click="manage.run(manage.rename)">保存我的称呼</button>
      </view>
      <view v-if="staffTab==='me' && context.staff_context.role_key==='merchant_owner'" role="group" aria-labelledby="workbench-my-pane-title" class="card np-card fd-card fd-owner-list fd-service-underlay" :class="{'fd-off':staffPane!=='owner'}">
        <view v-if="panel" class="fd-navtitle fd-owner-nav"><button class="fd-back" aria-label="返回老板管理上一级" :disabled="manageBusy" @click="backOwnerSection"><view class="np-glyph np-i-back"/></button><text>{{ownerSectionTitle}}</text></view>
        <button class="secondary np-action np-secondary np-link-row" :class="{'fd-off':!!panel}" @click="openOwnerStore"><view class="np-glyph np-i-shop" aria-hidden="true"/>门店资料</button>
        <view v-if="panel==='store'" class="fd-card fd-inset-detail"><text class="fd-service-name">{{deskStore || '正在读取本店名称…'}}</text><text class="fd-muted">{{deskAddress || '门店地址暂不可用'}}</text><text class="fd-muted">本页显示当前生效的公开资料。资料变更申请与资质审核尚未开放，不展示营业执照。</text></view>
        <button class="secondary np-action np-secondary np-link-row" :class="{'fd-off':!!panel}" @click="ownerMenu('hours',manage.loadHours)"><view class="np-glyph np-i-calendar" aria-hidden="true"/>营业与预约设置</button>
        <button class="secondary np-action np-secondary np-link-row" :class="{'fd-off':!!panel}" @click="ownerMenu('items',manage.loadItems)"><view class="np-glyph np-i-bath" aria-hidden="true"/>服务项目</button>
        <button class="secondary np-action np-secondary np-link-row" :class="{'fd-off':!!panel}" @click="ownerMenu('team',manage.loadTeam)"><view class="np-glyph np-i-group" aria-hidden="true"/>员工管理</button>
        <StaffPerformance ref="storeReport" :class="{'fd-off':!!panel&&panel!=='performance'}" surface="store" @report="ownerReportFace" :key="perfIdentity+':store'" :api="api" @order="openQuickOrder"/>
        <button class="secondary np-action np-secondary np-link-row" :class="{'fd-off':!!panel}" @click="panel=panel==='coupons'?'':'coupons'"><view class="np-glyph np-i-coupon" aria-hidden="true"/>优惠券管理</button>
        <button class="secondary np-action np-secondary np-link-row" :class="{'fd-off':!!panel}" @click="openOwnerInvitation"><view class="np-glyph np-i-gift" aria-hidden="true"/>创建邀请码</button>
        <view v-if="!panel" class="fd-owner-closed"><view class="np-glyph np-i-list"/><view class="fd-grow"><text class="fd-menu-name">操作日志</text><text class="fd-muted">当前未开放店内查询</text></view></view>
        <view v-if="panel==='benefit-invite'" class="fd-card"><text class="fd-section-name">顾客权益邀请码</text><text class="fd-muted">仅本店老板可办理。顾客权益码限一次兑换、72 小时内有效；当前正式通道未开放，不生成、复制或分享。</text><text class="fd-code-closed">正式通道未开放</text><text class="fd-notice fd-neutral">这是顾客权益，不是员工入职邀请。邀请员工请从“员工管理”单独办理。</text></view>
        <OwnerCouponTemplates ref="ownerCoupons" v-if="panel==='coupons'" :key="context.platform_user_id+':'+context.staff_context.store_id+':'+context.staff_context.staff_id" :api="api" :store="context.staff_context.store_id"/>
        <view v-if="panel==='team'" id="owner-team-invite">
          <view v-if="ownerTeamMode==='list'" class="fd-section-line"><text class="fd-section-name">员工列表</text><text class="fd-muted">{{team.length}} 人</text></view>
          <view class="fd-card fd-list" :class="{'fd-off':ownerTeamMode==='invite'}">
          <view v-for="row in team" :key="row.staff_id" class="fd-team-record" :class="{'fd-off':ownerTeamMode==='detail'&&ownerStaffId!==row.staff_id}">
            <button class="fd-menurow" :class="{'fd-off':ownerTeamMode!=='list'}" @click="ownerOpenStaff(row)"><view class="fd-initial">{{row.staff_display_name.slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{row.staff_display_name}}</text><text class="fd-muted">{{maskStaffMobile(row.verified_mobile ?? row.contact_mobile ?? '')}}{{row.phone_status==='self_reported'?' · 未验证':''}}{{row.staff_id===context.staff_context.staff_id?' · 本人':''}}</text></view><text class="fd-flag" :class="row.staff_status==='active'?'yes':'hint'">{{row.staff_status==='active'?'在职':'已停用'}}</text><view class="np-glyph np-i-right fd-chevron"/></button>
            <view :class="{'fd-off':ownerTeamMode!=='detail'}"><view class="fd-between"><text class="fd-section-name">{{row.staff_display_name}}</text><text class="fd-flag">{{row.staff_status==='active'?'在职':'已停用'}}</text></view>
              <view class="fd-between"><text>门店</text><text>{{deskStore || '本店'}}</text></view><button class="fd-menurow" @click="ownerShowContact=!ownerShowContact"><text>{{row.phone_status==='self_reported'?'录入号码（未验证）':'认证手机号'}}</text><text class="fd-grow">{{ownerShowContact?(row.verified_mobile ?? row.contact_mobile ?? ''):maskStaffMobile(row.verified_mobile ?? row.contact_mobile ?? '')}}</text><text class="fd-muted">{{ownerShowContact?'收起':'查看'}}</text></button>
              <text class="fd-notice">任职失效后不能再办理本店业务，历史经办事实及个人顾客身份保留。</text>
              <template v-if="row.staff_id!==context.staff_context.staff_id">
                <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.changeMember(row,row.staff_status==='active'?'disable':'restore'))">{{row.staff_status==='active'?'停用':'恢复'}}</button>
                <button class="secondary np-action np-secondary np-inline np-alert-action" size="mini" :disabled="manageBusy" @click="removeEmployee(row)">移出</button>
              </template>
            </view>
          </view></view>
          <button v-if="ownerTeamMode==='list'" class="fd-card-button" @click="ownerTeamMode='invite'">邀请员工</button>
          <view :class="{'fd-off':ownerTeamMode!=='invite'}"><view class="fd-card"><text class="fd-section-name">单人入职邀请</text><text class="fd-muted">12 小时内有效，仅供一人明确接受后加入本店。不会授予老板身份。</text></view>
          <button class="np-action np-primary" :disabled="manageBusy" @click="manage.run(manage.createInvite)">{{invitation?'生成新的入职邀请':'确认生成入职邀请'}}</button>
          <view v-if="invitation" class="fd-card">
            <view>有效至 {{displayTime(invitation.staff_invitation_expires_at)}}，每份邀请限一人使用</view>
            <button class="np-action np-primary" id="newpet-recruitment-share" open-type="share">微信分享入职邀请</button>
            <button class="secondary np-action np-secondary" @click="copyInvite">复制入职邀请码</button>
          </view></view>
        </view>
        <view v-if="panel==='hours' && hours">
          <view v-if="hoursFace==='calendar'" class="fd-card fd-owner-calendar"><text class="fd-section-name">本店营业日历</text><picker class="np-field" mode="date" :value="ownerDay" @change="ownerDay=$event.detail.value">核对日期　{{ownerDay}}</picker><text class="fd-field-label">常规营业时段</text><text>{{calendarHours || '当日未设置常规营业时段'}}</text>
            <text class="fd-field-label">涉及当日的临时关闭</text><view v-for="c in calendarClosures" :key="c.starts_at+c.ends_at">{{displayTime(c.starts_at)}} 至 {{displayTime(c.ends_at)}}</view><text v-if="!calendarClosures.length">当前没有该日的临时关闭。</text><text class="fd-notice">日历不售卖时段，也不取消已确认的预约；原预约仍须人工核实。</text></view>
          <view v-if="hoursFace==='config'" class="fd-card fd-hours-preview"><text class="fd-section-name">常规营业时间</text><text class="fd-muted">{{ownerOverviewDay}} · 北京时间</text><text class="fd-detail-title">{{todayOwnerHours || '今天未登记常规时段'}}</text><view class="fd-facts"><text class="fd-section-name">临时关闭</text><text class="fd-muted">{{hours.store_temporary_closures.length?'已登记 '+hours.store_temporary_closures.length+' 段；请到日历核对具体日期。':'当前没有登记临时关闭。'}}</text><text class="fd-muted">已确认预约仍保留，不会因临休自动取消。</text></view></view>
          <button class="fd-card-button" :class="{'fd-off':hoursFace!=='config'}" @click="hoursFace='calendar'">查看营业日历</button>
          <button v-if="hoursFace==='config'" class="fd-text-link" @click="hoursFace='edit'">调整营业与临休</button>
          <view class="fd-card fd-owner-hours" :class="{'fd-off':hoursFace!=='edit'}">
          <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-calendar"/></view>营业时间</view>
          <view v-for="(row,index) in hours.store_business_hours" :key="row.weekday+row.local_start">
            {{weekdays[row.weekday-1]}}　{{row.local_start}}–{{row.local_end}}
            <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.removeWindow(index,false))">移除</button>
          </view>
          <picker class="np-field np-picker" :range="weekdays" @change="weekday=Number($event.detail.value)+1">{{weekdays[weekday-1]}}</picker>
          <picker class="np-field np-picker" mode="time" :value="from" @change="from=$event.detail.value">开始　{{from}}</picker>
          <picker class="np-field np-picker" mode="time" :value="to" @change="to=$event.detail.value">结束　{{to}}</picker>
          <button class="secondary np-action np-secondary" :disabled="manageBusy" @click="manage.run(manage.addWindow)">添加营业时段</button>
          <view class="heading np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-list"/></view>临时关闭</view>
          <view v-for="(closure,index) in hours.store_temporary_closures" :key="closure.starts_at">
            {{displayTime(closure.starts_at)}} 至 {{displayTime(closure.ends_at)}}
            <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.removeWindow(index,true))">移除</button>
          </view>
          <picker class="np-field np-picker" mode="date" :value="closedDay" @change="closedDay=$event.detail.value">临休日期　{{closedDay || '请选择'}}</picker>
          <picker class="np-field np-picker" mode="time" :value="closedFrom" @change="closedFrom=$event.detail.value">开始　{{closedFrom}}</picker>
          <picker class="np-field np-picker" mode="date" :value="closedEndDay || closedDay" @change="closedEndDay=$event.detail.value">结束日期　{{closedEndDay || closedDay || '同一天'}}</picker>
          <picker class="np-field np-picker" mode="time" :value="closedTo" @change="closedTo=$event.detail.value">结束　{{closedTo}}</picker>
          <button class="secondary np-action np-secondary" :disabled="manageBusy" @click="manage.run(manage.addClosure)">添加临休</button><text class="fd-muted">临休影响新申请；不会自动取消已有预约。</text></view>
        </view>
        <view v-if="panel==='items'" class="fd-owner-catalog"><view class="fd-card fd-list fd-owner-catalog-rows" :class="{'fd-off':ownerItemCreating,'fd-single-action':!!selectedItem}">
          <view v-for="row in catalog" :key="row.service_item_id" class="row np-row fd-owner-item" :class="{'fd-off':!!selectedItem&&selectedItem.service_item_id!==row.service_item_id}">
            <button class="secondary np-action np-secondary np-inline fd-menurow" size="mini" :class="{'fd-off':!!selectedItem}" :aria-label="'查看服务项目：'+row.service_item_name" @click="manage.edit(row)"><view class="np-glyph" :class="row.business_item_category==='other'?'np-i-paw':row.business_item_category==='groom'?'np-i-cut':'np-i-bath'"/><view class="fd-grow"><text class="fd-menu-name">{{row.service_item_name}}</text><text class="fd-muted">{{ownerItemCategory(row)}} · ¥{{row.reference_price}} · {{ownerItemScope(row)}}</text></view><view class="np-glyph np-i-right fd-chevron"/></button>
            <button class="secondary np-action np-secondary np-inline" size="mini" :class="{'fd-off':selectedItem?.service_item_id!==row.service_item_id}" :disabled="manageBusy" @click="manage.run(()=>manage.toggleItem(row))">{{row.service_item_enabled?'停用':'恢复'}}</button>
          </view>
          </view><button v-if="!selectedItem&&!ownerItemCreating" class="fd-card-button fd-primary" @click="beginOwnerNewItem">新增服务项目</button>
          <view class="fd-card fd-owner-item-form" :class="{'fd-off':!selectedItem&&!ownerItemCreating}"><text class="fd-section-name">{{selectedItem?selectedItem.service_item_name:'新增服务项目'}}</text><text v-if="selectedItem" class="fd-muted">{{ownerItemCategory(selectedItem)}} · {{ownerItemScope(selectedItem)}} · 原参考价格 ¥{{selectedItem.reference_price}}</text>
          <text class="fd-notice">停用后新预约不能选择，恢复仍须核对当前版本；历史原单价格不随之改写。</text>
          <picker class="np-field np-picker" :range="categoryLabels" @change="category=Number($event.detail.value)">{{categoryLabels[category]}}</picker>
          <input aria-label="项目名称" class="np-field" v-model="itemName" placeholder="项目名称"/>
          <input aria-label="参考价" class="np-field" v-model="itemPrice" type="digit" placeholder="参考价"/>
          <input aria-label="服务说明（选填）" class="np-field" v-model="itemDescription" placeholder="服务说明（选填）"/>
          <button class="np-action np-primary" :disabled="manageBusy" @click="manage.run(manage.saveItem)">保存项目</button>
          <button v-if="selectedItem" class="secondary np-action np-secondary" @click="manage.edit(null)">取消编辑</button></view>
        </view>
      </view>
      <view v-if="staffTab==='me' && staffPane==='security'" class="fd-card fd-staff-security"><text class="fd-section-name">小程序身份</text><text class="fd-muted">使用同一微信身份。当前门店任职由服务器核验；返回顾客端可以查看本人账号设置。</text><text class="fd-muted">退出只结束当前会话，不会更改个人顾客资料或删除门店记录。</text></view>
      <view v-if="staffTab==='me'" class="np-signout fd-service-underlay" :class="{'fd-off':staffPane!=='overview'&&staffPane!=='security'}"><button class="secondary np-action np-secondary np-alert-action" @click="signOut">退出登录</button></view>
      <view class="staff-nav fd-service-underlay" aria-label="门店工作台一级导航" :class="{'fd-off':staffTab==='quick'&&!!quickMode || stockPanel || productOrderPanel || serviceIsolated || boardPanel || visitIsolated || walletOpen || staffTab==='customers'&&directoryFace!=='list' || staffTab==='business'&&(businessPane==='schedule'||businessPane==='records') || staffTab==='me' && staffPane!=='overview'}">
        <button class="np-action" v-for="tab in staffTabs" :key="tab.id" :class="staffTab===tab.id?'active':'secondary'"
          @click="selectStaffTab(tab.id)" :aria-label="tab.label" :aria-current="staffTab===tab.id?'page':undefined"><view class="fd-nav-glyph"><view class="np-glyph np-nav-icon" :class="'np-i-'+tab.icon" aria-hidden="true"/></view><text class="np-nav-label">{{tab.label}}</text></button>
      </view>
    </template>
    <text aria-live="polite" v-if="manageError" class="notice np-feedback">{{manageError}}</text>
    <text aria-live="polite" v-if="serviceError" class="notice np-feedback">{{ serviceError }}</text>
    <text aria-live="polite" v-if="error" class="notice np-feedback">{{ error }}</text>
  </view>
</template>
<script setup lang="ts">
import {usePageRenderTick} from '../../../../../shared/page-render-tick'
import {ref,watch,computed} from 'vue'
import {oneVersionAfter as nextActualServiceVersion} from '../../../../../shared/product-sales'
import {deskPresentation} from './desk-present'
import {orderPetTitle} from '../../../../../shared/order-pet-title'
import {launchTarget,messageQuery,type LaunchTarget} from '../../../../../shared/launch-target'
import {onShow,onLoad,onUnload,onShareAppMessage} from '@dcloudio/uni-app'
import {miniapp,actionKey,displayTime,statusLabel} from '../../../../../shared/k2'
import type {components} from '../../api-types'
import {management,categoryLabels} from './management'
import {appointmentActions} from '../../../../../shared/appointment-actions'
import {settlementWork,methodLabels,moneyValue} from './settlement'
import {collectionModes,collectionLabels,extendedLabels,formatCouponTerms,quoteExpiry} from './settlement-posting'
import {serviceWork,parts,photoParts,careTags} from './service'
import {businessWork,businessViews,businessLabels} from './business'
import QuickServiceForm from './QuickServiceForm.vue'
import StaffStock from './StaffStock.vue'
import StaffProductOrders from './StaffProductOrders.vue'
import {staffProductOrders,productScenario} from './product-orders'
import {stockWork} from './stock'
import StaffBoarding from './StaffBoarding.vue'
import {boardingWork} from './boarding'
import {focusOpened,messageInbox} from '../../../../../shared/messages'
import MessageCenter from '../../../components/MessageCenter.vue'
import StaffWallet from './StaffWallet.vue'
import StaffPerformance from './StaffPerformance.vue'
import OrderAttribution from './OrderAttribution.vue'
import StaffRefunds from './StaffRefunds.vue'
import LocalSupplement from './LocalSupplement.vue'
import {localSupplement} from './local-supplement'
import {refundWork} from './refund-work'
import OwnerCouponTemplates from './OwnerCouponTemplates.vue'
import StaffCustomerCoupons from './StaffCustomerCoupons.vue'
type S=components['schemas']
const nextTick=usePageRenderTick()
const api=miniapp('staff')
const refund=refundWork(api),{target:refundTarget,enabled:refundReadable}=refund
async function openRefund(kind:'order'|'recharge',parent:string,id:string){
  await refund.open(kind,parent,id)
  const t=refund.target.value
  if(t)await focusOpened(true,'staff-refund',()=>refund.target.value===t&&refund.enabled.value)
}
function openRechargeRefund(customer:string,recharge:string){return openRefund('recharge',customer,recharge)}
const walletInitial=ref<'overview'|'entry'|'records'>('overview')
const walletOpen=ref(false),walletCustomer=ref<{id:string,name:string}|null>(null)
const walletPane=ref<{blocked:()=>boolean,readAfterRefund:(customer:string)=>Promise<void>}|null>(null)
// Keep an unresolved receipt across same-page auth refresh/remount, only in memory and in its original scope.
type WalletAttempt={body:S['RechargeInput'],key:string,scope:string,customer:string}
const walletReceipts=ref<Record<string,WalletAttempt>>({})
function walletScope(){
  const ctx=api.context.value,s=ctx?.staff_context
  return ctx&&s&&walletCustomer.value?[ctx.platform_user_id,s.store_id,s.staff_id,walletCustomer.value.id].join(':'):''
}
const walletResume=computed(()=>walletReceipts.value[walletScope()]||null)
function rememberWalletReceipt(attempt:WalletAttempt,unresolved:boolean){
  if(!walletOpen.value||attempt.scope!==walletScope()||attempt.customer!==walletCustomer.value?.id)return
  if(unresolved)walletReceipts.value[attempt.scope]=attempt
  else if(walletReceipts.value[attempt.scope]?.key===attempt.key)delete walletReceipts.value[attempt.scope]
}
const walletWritable=computed(()=>uni.getAccountInfoSync().miniProgram.envVersion==='develop')
function syncDirectoryWallet(store:string,cid:string,row:S['StaffWallet']|null){
 if(walletOpen.value && staffTab.value==='customers' && api.context.value?.staff_context?.store_id===store && person.value?.customer_id===cid && walletCustomer.value?.id===cid && (!row||row.customer_id===cid)){directoryBalanceRead++;directoryWallet.value=row}
}
function closeWallet(){if(walletPane.value?.blocked()||walletResume.value)return false;walletOpen.value=false;walletCustomer.value=null;return true}
function openWallet(id?:string,name?:string,initial:'overview'|'entry'|'records'='overview'){if(!closeWallet())return;walletInitial.value=initial;walletCustomer.value=id?{id,name:name||id}:null;walletOpen.value=true}
const stock=stockWork(api),stockPanel=ref(false)
const productOrders=staffProductOrders(api),productOrderPanel=ref(false)
const business=businessWork(api)
const {view:businessTab,services:businessServices,orders:businessOrders,holds:holdRows,holdLabels,
  filterPhone:businessPhone,dateFrom:businessFrom,dateTo:businessTo,type:businessType,status:businessStatus,payment:businessPayment,
  holdState:holdsState,next:businessNext,busy:businessBusy,error:businessError,loaded:businessLoaded}=business
const paymentFilters=['','unpaid','paid','waived','partially_refunded','refunded']
const paymentLabel:Record<string,string>={unpaid:'未收款',paid:'已收款',waived:'已免单',partially_refunded:'部分退款',refunded:'已退款'}
const businessTypeKeys=computed(()=>businessTab.value==='orders'?['','wash_groom','independent_care','boarding','product']
  :businessTab.value==='holds'?['','wash_groom','independent_care','boarding']:['','wash','groom'])
const businessTypes=computed(()=>businessTypeKeys.value.map(key=>({wash:'洗护',groom:'美容',wash_groom:'洗美',
  independent_care:'护理',boarding:'寄养',product:'商品'} as Record<string,string>)[key] || '全部'))
function pickBusinessType(index:number){businessType.value=businessTypeKeys.value[index]}
const manage=management(api)
const {error:manageError,busy:manageBusy,inviteToken,inviteName,storeName,storeAddress,invitation,preview,
  team,newName,hours,weekday,from,to,closedDay,closedEndDay,closedFrom,closedTo,
  items:catalog,item:selectedItem,itemName,itemPrice,itemDescription,category,
  query,customers:people,customer:person,customerName:newCustomer,phone:newPhone,wechat:newWechat,
  petName:newPet,petBreed:newBreed,petType:newPetType,arrivalDay,arrivalTime,selectedPets,matches,matchReady,desk}=manage
const couponCustomerId=ref('')
const addingCustomer=ref(false),addingPet=ref(false),panel=ref('')
const staffTabs=[{id:'workbench',label:'工作台',icon:'grid'},{id:'business',label:'业务',icon:'brief'},
  {id:'quick',label:'快捷入口',icon:'quick'},{id:'customers',label:'客户',icon:'group'},{id:'me',label:'我的',icon:'user'}] as const
const staffTab=ref<typeof staffTabs[number]['id']>('workbench')
const staffPane=ref<'overview'|'profile'|'owner'|'performance'|'inbox'|'security'>('overview'),deskStore=ref(''),deskAddress=ref('')
let deskTitleRevision=0
const deskAppointment=(id:string)=>appointments.value.find(r=>r.appointment_id===id)
function deskDate(iso:string){const d=new Date(iso+'T00:00:00Z');return Number.isNaN(d.getTime())?iso:(d.getUTCMonth()+1)+' 月 '+d.getUTCDate()+' 日 · 星期'+['日','一','二','三','四','五','六'][d.getUTCDay()]}
function deskPetTitle(id:string){const a=deskAppointment(id);return a?a.items.map(p=>p.pet_name).join('、')+' · '+a.customer_name:'预约详情'}
function deskType(id:string){const a=deskAppointment(id);return a?(a.appointment_type==='boarding'?'寄养':a.appointment_type==='wash'?'洗护':'美容')+' · '+a.items.length+' 只':'待核对预约'}
function staffCredential(){try{return uni.getStorageSync('newpet:staff:token')||''}catch{return ''}}
const deskActor=()=>[api.context.value?.platform_user_id,api.context.value?.staff_context?.store_id,api.context.value?.staff_context?.staff_id,api.context.value?.staff_context?.role_key,staffCredential()].join(':')
const deskUI=deskPresentation(api,desk,deskActor)
const {regular:deskDue,issues:deskIssues,uncertain:deskUncertain,activeCount:deskStays,expandedDue,expandedBoard,petNames:deskPetNames}=deskUI
async function refreshDesk(){
 const m=context.value?.staff_context;if(!m||phase.value!=='ready')return
 const scope=deskActor(),revision=++deskTitleRevision
 await Promise.all([manage.run(manage.loadDesk),(async()=>{try{
 const store=await api.call<S['StoreBrief']>('/stores/'+m.store_id)
 if(revision===deskTitleRevision&&deskActor()===scope&&store.store_id===m.store_id){deskStore.value=store.store_name;deskAddress.value=store.store_address}
 }catch{if(revision===deskTitleRevision&&deskActor()===scope){deskStore.value='';deskAddress.value=''}}})()])
}
const isCurrentOwner=()=>phase.value==='ready'&&staffTab.value==='me'&&staffPane.value==='owner'&&context.value?.staff_context?.role_key==='merchant_owner'
async function openOwnerStore(){if(!isCurrentOwner())return;panel.value=panel.value==='store'?'':'store';if(panel.value==='store'&&!deskStore.value)await refreshDesk()}
// Customer benefit invite codes and staff recruitment are different resources. This gate never creates either.
function openOwnerInvitation(){if(isCurrentOwner())panel.value='benefit-invite'}
const ownerCoupons=ref<InstanceType<typeof OwnerCouponTemplates>|null>(null)
const ownerTeamMode=ref<'list'|'detail'|'invite'>('list'),ownerStaffId=ref(''),ownerShowContact=ref(false)
const hoursFace=ref<'config'|'calendar'|'edit'>('config'),ownerDay=ref(displayTime(new Date().toISOString()).slice(0,10)),ownerItemCreating=ref(false)
const ownerSectionTitle=computed(()=>({store:'门店资料',performance:'经营统计',hours:hoursFace.value==='calendar'?'营业日历':hoursFace.value==='edit'?'调整营业与临休':'营业与预约设置',items:selectedItem.value?'服务项目详情':ownerItemCreating.value?'新增服务项目':'服务项目管理',team:ownerTeamMode.value==='invite'?'邀请员工':ownerTeamMode.value==='detail'?'员工详情':'员工管理',coupons:ownerCoupons.value?.title||'优惠券管理','benefit-invite':'创建顾客权益邀请码'}[panel.value]||'老板管理'))
function openRangesFor(localDay:string){
 if(!/^\d{4}-\d{2}-\d{2}$/.test(localDay))return ''
 const date=new Date(localDay+'T12:00:00Z');if(!Number.isFinite(date.getTime())||date.toISOString().slice(0,10)!==localDay)return ''
 return hours.value?.store_business_hours.filter(w=>w.weekday===(date.getUTCDay()||7)).map(w=>w.local_start+'–'+w.local_end).join('、')||''
}
const ownerOverviewDay=ref(displayTime(new Date().toISOString()).slice(0,10))
const todayOwnerHours=computed(()=>openRangesFor(ownerOverviewDay.value))
const calendarHours=computed(()=>openRangesFor(ownerDay.value))
const calendarClosures=computed(()=>{const t=Date.parse(ownerDay.value+'T00:00:00+08:00');return hours.value?.store_temporary_closures.filter(c=>Date.parse(c.starts_at)<t+86400000&&Date.parse(c.ends_at)>t)||[]})
function ownerOpenStaff(row:S['StaffDirectoryEntry']){if(!isCurrentOwner()||panel.value!=='team'||!team.value.includes(row))return;ownerStaffId.value=row.staff_id;ownerShowContact.value=false;ownerTeamMode.value='detail'}
function maskStaffMobile(number:string){return number.length<5?'未提供':number.slice(0,3)+' •••• '+number.slice(-4)}
function ownerItemCategory(row:S['ServiceItem']){return categoryLabels[['wash','groom','other'].indexOf(row.business_item_category)] || '服务'}
function ownerItemScope(row:S['ServiceItem']){return !row.service_item_enabled?'已停用':row.business_item_category==='other'?'仅门店开单':'可预约'}
function beginOwnerNewItem(){if(!isCurrentOwner()||manageBusy.value||panel.value!=='items')return;manage.edit(null);ownerItemCreating.value=true}
function backOwnerSection(){
 if(!isCurrentOwner()||manageBusy.value)return
 if(panel.value==='coupons'&&ownerCoupons.value?.stepBack())return
 if(panel.value==='performance'){storeReport.value?.closeReport();panel.value='';return}
 if(panel.value==='team'&&ownerTeamMode.value!=='list'){ownerTeamMode.value='list';ownerStaffId.value='';ownerShowContact.value=false;return}
 if(panel.value==='hours'&&hoursFace.value!=='config'){hoursFace.value='config';return}
 if(panel.value==='items'&&(selectedItem.value||ownerItemCreating.value)){manage.edit(null);ownerItemCreating.value=false;return}
 panel.value=''
}
watch(panel,()=>{ownerOverviewDay.value=displayTime(new Date().toISOString()).slice(0,10);ownerTeamMode.value='list';ownerStaffId.value='';ownerShowContact.value=false;hoursFace.value='config';ownerItemCreating.value=false;manage.edit(null)},{flush:'sync'})
watch(team,rows=>{if(ownerTeamMode.value==='detail'&&!rows.some(r=>r.staff_id===ownerStaffId.value)){ownerTeamMode.value='list';ownerStaffId.value='';ownerShowContact.value=false}},{flush:'sync'})
watch(catalog,()=>{ownerItemCreating.value=false},{flush:'sync'})
async function openDeskAppointment(id:string){const actor=deskActor();await open(id);await focusOpened(detail.value?.appointment_id===id,'staff-appointment',()=>actor===deskActor())}
async function confirmDeskAppointment(id:string){
 if(busy.value||changeBusy.value||phase.value!=='ready')return
 const actor=deskActor();await open(id);const original=detail.value
 if(actor!==deskActor()||original?.appointment_id!==id||original.appointment_status!=='pending')return
 const prompt=await uni.showModal({title:'确认预约',content:original.items.map(p=>p.pet_name).join('、')+' · '+displayTime(original.requested_start_at)+'，确认接待本次预约？'})
 if(!prompt.confirm||actor!==deskActor()||detail.value!==original||staffTab.value!=='workbench'||phase.value!=='ready')return
 await confirm();if(actor===deskActor())await refreshDesk()
}
let deskServiceRevision=0
async function openDeskService(id:string){
 const actor=deskActor(),scope=context.value?.staff_context?.store_id,seq=++deskServiceRevision
 const entry=desk.value?.active_service.find(e=>e.resource_id===id)
 if(!scope||staffTab.value!=='workbench'||!entry?.order_id)return
 const current=()=>seq===deskServiceRevision&&phase.value==='ready'&&actor===deskActor()&&staffTab.value==='workbench'
 try{
  const original=await api.call<S['StaffOrder']>('/staff/orders/'+entry.order_id)
  if(!current())return
  if(original?.order?.order_id!==entry.order_id || original.order.store_id!==scope || !original.service_record_ids?.includes(id))throw Error('原单与当前服务不一致，请刷新工作台。')
  // Use the same original-order, related-service and appointment checks as the business list.
  // The desk cache by itself cannot authorize changing a service or supply its appointment version.
  await openBusinessOrder(original,id)
  if(!current()||service.value?.service_record_id!==id)return
  serviceFrom.value='desk';serviceSurface.value=true;servicePane.value='detail'
  await focusOpened(true,'staff-service',current)
 }catch(e){if(current())serviceError.value=(e as Error).message}
}
const directoryCoupons=ref<InstanceType<typeof StaffCustomerCoupons>|null>(null)
type DirectoryFace='list'|'profile'|'pet'|'create'|'new-pet'|'admission'|'coupons'
const directoryFace=ref<DirectoryFace>('list'),directoryPetId=ref(''),directoryContact=ref(false),directoryWallet=ref<S['StaffWallet']|null>(null),quickMemberTarget=ref('')
const directoryTitle=computed(()=>({list:'客户',profile:'顾客详情',pet:'本店宠物',create:'新增顾客','new-pet':'本店新增宠物',admission:'核对到店宠物',coupons:directoryCoupons.value?.title||'顾客的本店券'})[directoryFace.value])
const directoryPet=computed(()=>person.value?.pets.find(p=>p.pet_id===directoryPetId.value))
function directoryPetKind(p:S['Pet']){return {dog:'狗',cat:'猫',other:'其他'}[p.pet_type]}
function maskDirectoryContact(v:string|null){return !v?'未提供电话':v.length>=7?v.slice(0,v.startsWith('+86')?6:3)+' •••• '+v.slice(-4):'已留电话'}
async function clearDirectorySearch(){query.value='';await manage.run(manage.findCustomers)}
function selectDirectoryPet(id:string){if(person.value?.pets.some(p=>p.pet_id===id)){directoryPetId.value=id;directoryFace.value='pet'}}
async function openDirectoryPet(cid:string,pid:string){if(manageBusy.value)return;const actor=deskActor()
 await manage.run(()=>manage.openCustomer(cid));if(actor===deskActor()&&staffTab.value==='customers'&&person.value?.customer_id===cid)selectDirectoryPet(pid)
}
function memberFromDirectory(){const row=person.value;if(!row||staffTab.value!=='customers'||!context.value?.staff_context)return;if(selectStaffTab('quick'))toggleQuick('member',row.customer_id)}
function backDirectory(){if(manageBusy.value)return
 if(directoryFace.value==='coupons'){if(directoryCoupons.value?.stepBack())return;couponCustomerId.value='';directoryFace.value='profile';return}
 if(directoryFace.value==='new-pet'){addingPet.value=false;newPet.value='';newBreed.value='';directoryFace.value='profile';return}
 if(directoryFace.value==='pet'||directoryFace.value==='admission'){directoryPetId.value='';directoryFace.value='profile';return}
 if(directoryFace.value==='create'){addingCustomer.value=false;newCustomer.value='';newPhone.value='';newWechat.value=''}
 manage.closeCustomer();directoryFace.value='list';directoryContact.value=false
}
watch(addingCustomer,on=>{if(on){newCustomer.value='';newPhone.value='';newWechat.value='';directoryContact.value=false;directoryFace.value='create'}},{flush:'sync'})
watch(addingPet,on=>{if(on&&person.value){newPet.value='';newBreed.value='';newPetType.value=0;directoryFace.value='new-pet'}},{flush:'sync'})
watch(couponCustomerId,id=>{if(staffTab.value==='customers'&&id&&person.value?.customer_id===id)directoryFace.value='coupons'},{flush:'sync'})
let directoryBalanceRead=0
watch(person,(row)=>{const seq=++directoryBalanceRead;directoryContact.value=false;directoryPetId.value='';directoryWallet.value=null
 if(!row||staffTab.value!=='customers')return
 addingCustomer.value=false;addingPet.value=false;couponCustomerId.value='';directoryFace.value=admissionLookup.value?'admission':'profile'
 const actor=deskActor();void api.call<S['StaffWallet']>('/staff/customers/'+row.customer_id+'/wallet').then(w=>{if(seq===directoryBalanceRead&&staffTab.value==='customers'&&actor===deskActor()&&person.value===row&&w.customer_id===row.customer_id&&/^\d+\.\d{2}$/.test(w.available_balance))directoryWallet.value=w}).catch(()=>{})
})
const lookupMode=ref<'customer'|'pet'>('customer'),admissionLookup=ref(false)
const petSearchRows=computed(()=>{
 const key=query.value.trim()
 return people.value.flatMap(c=>c.pets.filter(p=>!key||[c.customer_name,c.customer_contact_mobile,c.customer_contact_wechat,p.pet_name].some(v=>v?.includes(key))).map(p=>({customer:c.customer_id,owner:c.customer_name,id:p.pet_id,name:p.pet_name,breed:p.pet_breed})))
})
function openAdmissionLookup(){if(phase.value!=='ready'||!context.value?.staff_context)return;selectStaffTab('customers');admissionLookup.value=true}
const storeReport=ref<InstanceType<typeof StaffPerformance>|null>(null)
function ownerReportFace(open:boolean){if(isCurrentOwner()&&(!panel.value||panel.value==='performance'))panel.value=open?'performance':''}
const personalReport=ref<InstanceType<typeof StaffPerformance>|null>(null)
async function openOwnPerformance(){
 if(phase.value!=='ready'||!context.value?.staff_context||staffTab.value!=='me')return
 const actor=deskActor();staffPane.value='performance';await nextTick()
 if(actor===deskActor()&&phase.value==='ready'&&staffPane.value==='performance')await personalReport.value?.openOwnReport()
}
const businessMenu=[
 [{key:'schedule',icon:'calendar',title:'预约管理',note:'列表、今日时段'},{key:'trade',icon:'bag',title:'商品处理',note:'商品需求、柜台开单、库存'},{key:'stays',icon:'bed',title:'寄养',note:'入住、在住照护、分批离店'}],
 [{key:'orders',icon:'receipt',title:'订单与收银',note:'待结算、挂单和历史记录'},{key:'wash',icon:'bath',title:'洗美',note:'接宠、服务与历史记录'}]
] as const
type BusinessMenuKey=typeof businessMenu[number][number]['key']
const cashLists=[{key:'all',label:'全部'},{key:'due',label:'待结算'},{key:'holds',label:'挂单'},{key:'closed',label:'已结清'}] as const
const cashListMode=ref<'all'|'due'|'closed'>('all')
function matchesCashTab(r:S['StaffOrder']){
 if(cashListMode.value==='all')return true
 if(cashListMode.value==='closed')return r.order.customer_visible_status==='completed'&&r.order.payment_status!=='unpaid'&&r.settlements.length>0&&r.settlements.every(b=>b.settlement_status==='paid'||b.settlement_status==='waived')
 return r.settlements.some(b=>b.settlement_status==='pending'&&!b.order_on_hold&&(b.settlement_scope==='boarding_batch'?b.boarding_ids.length>0:['pending_settlement','interrupted'].includes(r.order.customer_visible_status)))
}
function chooseCashList(kind:typeof cashLists[number]['key']){
 if(kind==='holds'){void business.select('holds');return}
 cashListMode.value=kind;if(businessTab.value!=='orders')void business.select('orders')
}
const washFilters=ref(false),washGroups=[{key:'ready',label:'待接宠'},{key:'in_progress',label:'服务中'},{key:'pending_settlement',label:'待结算'},{key:'history',label:'历史'}] as const
const businessPane=ref<'overview'|'trade'|'schedule'|'records'|'stays'>('overview'),businessTitle=ref('')
const washEditing=ref(false),washQuery=computed(()=>staffTab.value==='business'&&businessPane.value==='records'&&businessTitle.value==='洗美'&&washFilters.value)
const washResultCount=computed(()=>businessTab.value==='holds'?holdRows.value.length:businessTab.value==='orders'?businessOrders.value.length:businessServices.value.length)
watch(washQuery,()=>{washEditing.value=false},{flush:'sync'})
function openWashQuick(mode:'temporary'|'member'){
 if(phase.value!=='ready'||!context.value?.staff_context||staffTab.value!=='business'||businessTitle.value!=='洗美'||businessPane.value!=='records'||washFilters.value)return
 if(selectStaffTab('quick'))toggleQuick(mode)
}
function backBusiness(){if(storeListBack.value){void backToOwnPerformance();return}if(washQuery.value){washFilters.value=false;return}if(walletOpen.value&&!closeWallet())return;closeStock();closeProductOrders();boardPanel.value=false;boarding.clearSelection();businessPane.value='overview';businessTitle.value=''}
async function openBusinessPane(key:BusinessMenuKey){
 if(phase.value!=='ready'||staffTab.value!=='business'||!context.value?.staff_context)return
 const item=businessMenu.flat().find(v=>v.key===key);if(!item)return
 businessTitle.value=item.title;washFilters.value=false;cashListMode.value='all'
 if(key==='trade'||key==='schedule'){businessPane.value=key;if(key==='schedule')await load();return}
 if(key==='stays'){businessPane.value='stays';await showBoardings('in_store');return}
 businessPane.value='records';await business.select(key==='orders'?'orders':'ready')
}
const weekdays=['周一','周二','周三','周四','周五','周六','周日']
const change=appointmentActions(api,'staff')
const {busy:changeBusy,error:changeError,day:changeDay,time:changeTime,endDay:changeEndDay,endTime:changeEndTime,note:changeNote}=change
const showReschedule=ref(false)
let inviteRoute=''
let routeMessage:Extract<LaunchTarget,{kind:'message'}>|null=null
onLoad(options=>{const t=launchTarget(options)
  if(t?.kind==='invite')uni.reLaunch({url:'/workbench/pages/entry/index?invite_token='+encodeURIComponent(t.token)})
  if(t?.kind==='message')routeMessage={...t,workbench:true}
})
// The ordinary page menu shares the public landing page. Only the dedicated
// owner recruitment button on the active team panel may include an invite.
onShareAppMessage(event=>event?.from==='button' && event.target?.id==='newpet-recruitment-share'
  && phase.value==='ready' && staffTab.value==='me' && staffPane.value==='owner' && panel.value==='team' && ownerTeamMode.value==='invite'
  && context.value?.staff_context?.role_key==='merchant_owner' && invitation.value && Date.parse(invitation.value.staff_invitation_expires_at)>Date.now()
  ? {title:'门店入职邀请',path:'/pages/index/index?invite_token='+encodeURIComponent(invitation.value.invite_token)}
  : {title:'NewPet',path:'/pages/index/index'})
function copyInvite(){if(isCurrentOwner() && panel.value==='team' && ownerTeamMode.value==='invite' && invitation.value && Date.parse(invitation.value.staff_invitation_expires_at)>Date.now())uni.setClipboardData({data:invitation.value.invite_token})}
function ownerMenu(menu:string,fn:()=>Promise<void>){panel.value=panel.value===menu?'':menu;if(panel.value)manage.run(fn)}
async function removeEmployee(row:S['StaffDirectoryEntry']){
  const actor=context.value?.staff_context,roster=team.value
  if(!actor || !roster.includes(row) || manageBusy.value)return
  if((await uni.showModal({title:'移出店员',content:'该员工将无法使用本店功能，原业务记录保留。'})).confirm
      && phase.value==='ready' && actor===context.value?.staff_context && panel.value==='team'
      && roster===team.value && roster.includes(row))await manage.run(()=>manage.changeMember(row,'remove'))
}
async function openTask(entry:S['WorkflowEntry']){
  const actor=deskActor()
  if(entry.kind==='appointment')return openDeskAppointment(entry.resource_id)
  if(entry.kind==='boarding'){const ok=await openBoardRow(entry.resource_id);return focusOpened(ok,'staff-boarding',()=>deskActor()===actor)}
  if(entry.order_id){await cashier.open(entry.order_id,entry.kind==='settlement'?entry.resource_id:undefined);if(deskActor()===actor&&bill.value?.order.order_id===entry.order_id&&settlement.value){cashActive.value=true;cashFrom.value='desk';cashPane.value='detail'}return focusOpened(bill.value?.order.order_id===entry.order_id,bill.value?.order.order_type==='boarding'?'staff-batches':'staff-settlement',()=>deskActor()===actor)}
}
type CashPane='detail'|'price'|'price-review'|'hold'|'contact'|'pay'
const cashPane=ref<CashPane>('detail'),cashActive=ref(false),cashFrom=ref<'service'|'business'|'desk'|'product'|'embedded'>('embedded')
const cashAttributionOpen=ref(false)
let serviceCashReturn:{actor:string,order:string,batch:string,from:typeof cashFrom.value}|null=null
let cashOriginService:{actor:string,order:string,id:string,from:'visit'|'business'|'desk'|'source'}|null=null
const priceReviewed=ref<{actor:string,id:string,batch:string,version:string,amount:string,reason:string}|null>(null)
const ordinaryCash=settlementWork(api)
const cashier={...ordinaryCash,async change(action:Parameters<typeof ordinaryCash.change>[0]){
 if(action==='receivable'&&!priceReviewCurrent()){ordinaryCash.error.value='应收或原单已变化，请重新核对调前和调后。';return}
 return ordinaryCash.change(action)
}}
const {order:bill,current:settlement,day:payDay,time:payTime,amount:receivedAmount,method,busy:payBusy,error:payError}=cashier
const {finalAmount:newReceivable,reason:settlementReason,waiverReason,contactDay,contactTime,contactNote}=cashier
const supplement=localSupplement(api,{order:()=>bill.value,batch:()=>settlement.value,busy:()=>cashier.blocked.value,
  onRefresh:row=>{
    const original=bill.value
    if(original?.order.order_id!==row.order_id || row.settlement_id!==settlement.value?.settlement_id)return
    bill.value={...original,order_amount_version:row.order_amount_version,
      settlements:original.settlements.map(s=>s.settlement_id===row.settlement_id?row:s)}
    settlement.value=row
  }})
const {visible:supplementVisible}=supplement
const {extended:cExtended,quoted,couponBlocked,blocked:cashierBlocked}=cashier
const {mode:cMode,secondMethod:cSecondMethod,secondAmount:cSecondAmount,coupons:candidateCoupons,couponOpen,couponLoading,couponLoaded,couponNext,couponError,
  pending:cPending,receipt:cReceipt,confirmed:cConfirmed,quote:cQuote,wallet:cWallet,walletLoading:cWalletLoading,walletError:cWalletError}=cashier.posting
const cModeOptions=computed(()=>bill.value?.customer_id?[...collectionModes]:collectionModes.filter(m=>m!=='wallet'))
const dueForPayment=computed(()=>settlement.value?.settlement_scope==='boarding_batch'
  ? settlement.value.settlement_status==='pending' && settlement.value.boarding_ids.length>0
  : ['pending_settlement','interrupted'].includes(bill.value?.order.customer_visible_status || ''))
const cashFocused=computed(()=>cashActive.value && !!bill.value && !!settlement.value && phase.value==='ready' && !!context.value?.staff_context && !refundTarget.value)
const stoppedFeeOrigin=ref<{actor:string,order:string,batch:string}|null>(null)
const stoppedFeeActive=computed(()=>{const t=stoppedFeeOrigin.value,s=settlement.value,b=bill.value;return !!t&&!!s&&!!b&&t.actor===deskActor()&&t.order===b.order.order_id&&s.order_id===t.order&&t.batch===s.settlement_id&&s.settlement_scope==='whole_order'})
const cashTitle=computed(()=>({detail:'原单详情',price:stoppedFeeActive.value?'明确中止费用':'调整应收','price-review':stoppedFeeActive.value?'核对中止费用':'核对调价',hold:'挂单',contact:'挂单跟进',pay:settlement.value?.final_receivable_amount==='0.00'?'核对免单':'登记实收'})[cashPane.value])
const cashMoney=(v:string|null)=>v===null?'待确认':'¥'+v
const cashHeroName=computed(()=>{const b=bill.value;if(!b)return ''
 const names=safeServiceContact.value?.order===b.order.order_id?orderPetTitle(b.items.map(i=>i.pet_id),safeServiceContact.value.pets):''
 return names+(names?' · ':'')+(b.items.map(i=>i.item_name).join('、')||'本店订单')
})
async function showCashService(id:string){
 const b=bill.value,s=settlement.value,actor=deskActor();if(!b||!s||s.order_id!==b.order.order_id||b.order.store_id!==context.value?.staff_context?.store_id||!b.service_record_ids.includes(id)||cashierBlocked.value||serviceBusy.value)return
 const original={actor,order:b.order.order_id,batch:s.settlement_id,from:cashFrom.value}
 await openBusinessOrder(b,id)
 if(actor!==deskActor()||service.value?.service_record_id!==id||service.value.order_id!==original.order)return
 serviceCashReturn=original;serviceFrom.value='cash';serviceSurface.value=true;servicePane.value='detail';cashActive.value=false
}
async function resumeCashOriginal(){
 const t=serviceCashReturn;serviceCashReturn=null
 if(!t||t.actor!==deskActor())return
 await cashier.open(t.order,t.batch)
 if(t.actor===deskActor()&&bill.value?.order.order_id===t.order&&settlement.value?.settlement_id===t.batch){
  servicePane.value='billing';cashFrom.value=t.from;cashActive.value=true;cashPane.value='detail'
 }
}
watch([newReceivable,settlementReason],()=>{
 if(cashPane.value==='price-review'){priceReviewed.value=null;cashPane.value='price'}
},{flush:'sync'})
watch([newReceivable,receivedAmount,method,contactDay,contactTime,contactNote],()=>{
 // Only clear a resolved local form hint, never a transport, permission or unknown-outcome error.
 const e=payError.value
 if(cashPane.value==='price'&&e==='请填写新的应收金额，最多两位小数。'&&moneyValue(newReceivable.value)
  ||cashPane.value==='contact'&&e==='请填写联系时间或沟通备注。'&&(contactNote.value.trim()||contactDay.value&&contactTime.value)
  ||cashPane.value==='pay'&&e==='请选择实际收款渠道。'&&method.value>=0
  ||cashPane.value==='pay'&&e==='实收合计与应收不一致，请核对原单。'&&moneyValue(receivedAmount.value)===settlement.value?.final_receivable_amount)payError.value=''
})
function openCashScreen(next:CashPane,stopped=false){
 if(!stopped)stoppedFeeOrigin.value=null
 const s=settlement.value,b=bill.value
 if(!s||!b||b.order.order_id!==s.order_id||b.order.store_id!==context.value?.staff_context?.store_id||payBusy.value||phase.value!=='ready')return
 if(next!=='detail'&&s.settlement_status!=='pending')return
 if(!cashActive.value)cashFrom.value=serviceIsolated.value?'service':'embedded'
 cashActive.value=true;cashPane.value=next;priceReviewed.value=null
}
function reviewCashAmount(){
 const s=settlement.value,b=bill.value,amount=moneyValue(newReceivable.value)
 if(!s||!b||b.order.order_id!==s.order_id||b.order.store_id!==context.value?.staff_context?.store_id||cashPane.value!=='price'||phase.value!=='ready'||cashierBlocked.value||couponBlocked.value||s.coupon_instance_id||s.settlement_status!=='pending')return
 if(!amount){payError.value='请填写新的应收金额，最多两位小数。';return}
 priceReviewed.value={actor:deskActor(),id:s.order_id,batch:s.settlement_id,version:s.order_amount_version,amount,reason:settlementReason.value.trim()};cashPane.value='price-review';payError.value=''
}
function priceReviewCurrent(){
 const q=priceReviewed.value,s=settlement.value,b=bill.value
 return !!q&&cashPane.value==='price-review'&&cashActive.value&&phase.value==='ready'&&!!s&&!!b&&q.actor===deskActor()&&b.order.store_id===context.value?.staff_context?.store_id&&b.order.order_id===q.id&&s.order_id===q.id&&s.settlement_id===q.batch&&s.order_amount_version===q.version&&s.settlement_status==='pending'&&!s.coupon_instance_id&&moneyValue(newReceivable.value)===q.amount&&settlementReason.value.trim()===q.reason
}
async function backToCashOriginService(){
 const t=cashOriginService,b=bill.value;cashOriginService=null
 if(!t||!b||t.actor!==deskActor()||t.order!==b.order.order_id||!b.service_record_ids.includes(t.id)){servicePane.value='detail';serviceFrom.value='source';return}
 if(service.value?.service_record_id!==t.id)await openBusinessOrder(b,t.id)
 if(t.actor===deskActor()&&service.value?.service_record_id===t.id){servicePane.value='detail';serviceFrom.value=t.from;serviceSurface.value=true}
}
function backCashScreen(){
 if(payBusy.value||cashierBlocked.value)return
 if(cashPane.value==='price-review'){priceReviewed.value=null;cashPane.value='price';return}
 if(cashPane.value!=='detail'){cashPane.value='detail';priceReviewed.value=null;return}
 cashActive.value=false
 if(cashFrom.value==='service'){void backToCashOriginService();return}
 if(cashFrom.value==='product'){const id=bill.value?.order.order_id;cashier.reset();if(id&&productOrderPanel.value)void productOrders.openOrder(id);return}
 if(cashFrom.value==='business'||cashFrom.value==='desk'){serviceSurface.value=false;++detailRequest;detail.value=null;cashier.reset();work.reset();if(cashFrom.value==='desk')void refreshDesk();else void business.load()}
}
watch(()=>{const s=settlement.value;return s?[s.order_id,s.settlement_id,s.order_amount_version,s.settlement_status,s.order_on_hold].join(':'):''},()=>{priceReviewed.value=null;cashAttributionOpen.value=false;cashPane.value='detail'},{flush:'sync'})
const boardPanel=ref(false)
const boarding=boardingWork(api,cashier.open,(_order,source)=>{
  boardPanel.value=true
  if(source && detail.value?.appointment_id===source){++detailRequest;detail.value=null}
},cashier.reset,id=>{
  if(detail.value?.appointment_id===id){++detailRequest;detail.value=null;work.reset();showReschedule.value=false;changeNote.value=''}
  appointments.value=appointments.value.filter(a=>a.appointment_id!==id)
  void load()
  if(desk.value)void manage.loadDesk()
})
const perfIdentity=computed(()=>[context.value?.platform_user_id,context.value?.staff_context?.store_id,context.value?.staff_context?.staff_id,context.value?.staff_context?.role_key].join(':'))
const attributionOrder=computed(()=>{
  if(productOrderPanel.value)return productOrders.view.value==='detail'?productOrders.order.value:null
  return bill.value || (boardPanel.value?boarding.order.value:null)
})
const attributionEditor=ref<InstanceType<typeof OrderAttribution>|null>(null),attributionFace=ref<{scope:string,id:string}|null>(null)
const attributionFocused=computed(()=>!!attributionFace.value&&attributionFace.value.scope===perfIdentity.value&&attributionFace.value.id===attributionOrder.value?.order.order_id)
function focusAttribution(id:string){if(attributionOrder.value?.order.order_id===id&&phase.value==='ready'&&context.value?.staff_context){attributionFace.value={scope:perfIdentity.value,id};void nextTick(()=>{if(attributionFocused.value&&typeof uni.pageScrollTo==='function')uni.pageScrollTo({scrollTop:0,duration:0})})}}
function exitAttribution(){if(attributionEditor.value?.leaveEditor())attributionFace.value=null}
function syncAttribution(row:S['StaffOrder']){
  if(!attributionOrder.value || attributionOrder.value.order.order_id!==row.order.order_id || context.value?.staff_context?.store_id!==row.order.store_id)return
  productOrders.syncOrder(row);boarding.syncOrder(row)
  if(bill.value?.order.order_id===row.order.order_id){
    const sid=settlement.value?.settlement_id
    bill.value=row;settlement.value=row.settlements.find(s=>s.settlement_id===sid) || null
  }
}
watch(()=>cashier.current.value,settled=>{
  const bill=cashier.order.value
  if(settled?.settlement_scope==='boarding_batch' && bill)boarding.syncOrder(bill)
  if(bill?.order.order_type==='product')productOrders.syncOrder(bill)
},{flush:'sync'})
const inbox=messageInbox(api,()=>api.context.value?.staff_context?.store_id || '',async (target,current)=>{
  if(target.store_id!==api.context.value?.staff_context?.store_id)return false
  if(target.kind==='boarding')return focusOpened(await openBoardRow(target.boarding_id),'staff-boarding',current)
  if(target.kind==='appointment'){await open(target.appointment_id);return focusOpened(detail.value?.appointment_id===target.appointment_id,'staff-appointment',current)}
  if(target.kind==='order'){await cashier.open(target.order_id);return focusOpened(bill.value?.order.order_id===target.order_id,
    bill.value?.order.order_type==='boarding'?'staff-batches':'staff-settlement',current)}
  await selectService(target.service_record_id);return focusOpened(service.value?.service_record_id===target.service_record_id,'staff-service',current)
})
watch(staffPane,pane=>{if(pane!=='owner'&&panel.value==='performance'){storeReport.value?.closeReport();panel.value=''};if(pane==='inbox' && staffTab.value==='me' && phase.value==='ready' && context.value?.staff_context)void inbox.list()})
function beginVisitBoarding(){
  if(!detail.value)return
  boardPanel.value=true;boarding.prepareVisit(detail.value)
}
function beginWalkin(){
  const customer=person.value,ids=[...selectedPets.value]
  if(!customer || !ids.length)return
  selectStaffTab('business')
  boardPanel.value=true;boarding.prepareWalkin(customer,ids)
}
function leaveBoardingSurface(){
 if(boarding.busy.value||cashier.blocked.value){error.value='请先核对正在处理的原记录。';return}
 boarding.clearSelection();boardPanel.value=false
 if(staffTab.value==='business'&&businessPane.value==='stays'){businessPane.value='overview';businessTitle.value=''}
}
function showBoardings(v:'in_store'|'pending_settlement'|'history'){
  boardPanel.value=true;return boarding.browse(v)
}
function openBoardRow(id:string){
  boardPanel.value=true;return boarding.open(id)
}
const work=serviceWork(api)
const stages=['before','after'] as const
const {record:service,photoDrafts,services:serviceIds,checks,decision,abnormal,note:postNote,summary:serviceSummary,error:serviceError,busy:serviceBusy}=work
const hasFlags=computed(()=>Object.values(checks.value).some(c=>c.result!=='no_obvious_issue'))
const serviceStatus:Record<string,string>={not_started:'待开始',in_progress:'服务中',completed:'已完成',interrupted:'已中止',cancelled:'已取消'}
const serviceLabels={wash:'洗护',groom:'美容',other:'护理'}
const careChecks=[{key:'general',label:'护理前检查',tags:careTags}]
const quickMode=ref<'temporary'|'member'|''>('')
type ServicePane='detail'|'interrupt'|'check'|'check-read'|'finish'|'photos'|'edit-result'|'reopen'|'care'|'billing'
const servicePane=ref<ServicePane>('detail'),serviceSurface=ref(false),serviceFrom=ref<'desk'|'business'|'visit'|'cash'|'source'>('source')
const serviceIsolated=computed(()=>!!service.value && serviceSurface.value && !refundTarget.value && !boardPanel.value && !walletOpen.value && !stockPanel.value && !productOrderPanel.value)
const servicePageTitle=computed(()=>({detail:'服务详情',interrupt:'中止服务',check:'服务前检查','check-read':'服务前检查记录',finish:'完成前复检',photos:'护理照片','edit-result':'更正普通说明',reopen:'重新处理',care:'追加护理',billing:'原单与收款'})[servicePane.value])
// A navigation-only save of the already scoped, in-memory selections. Never
// claim a server attachment or advance the service lifecycle from this button.
const photoNextPane=computed<ServicePane|null>(()=>{
 const state=service.value?.service_internal_status
 return state==='not_started'?'check':state==='in_progress'?'finish':state==='completed'?'edit-result':null
})
const photoNextLabel=computed(()=>photoNextPane.value==='check'?'服务前检查':photoNextPane.value==='finish'?'完成前复检':photoNextPane.value==='edit-result'?'更正普通说明':'')
const photoDraftCount=computed(()=>service.value?Object.keys(photoDrafts.value[service.value.service_record_id]||{}).length:0)
function savePhotoDraftAndNext(){
 if(servicePane.value!=='photos'||!serviceIsolated.value||!photoNextPane.value||serviceBusy.value||payBusy.value||phase.value!=='ready'||!context.value?.staff_context)return
 servicePane.value=photoNextPane.value
 if(typeof uni.pageScrollTo==='function')uni.pageScrollTo({scrollTop:0,duration:0})
}

type PetSummary={pet_id:string,pet_name:string,pet_type:string,pet_breed:string|null}
const careDisplayOwner=ref<{actor:string,order:string,customer:string,pets:PetSummary[]}|null>(null)
const safeServiceContact=computed(()=>service.value && careDisplayOwner.value?.actor===deskActor() && careDisplayOwner.value.order===service.value.order_id?careDisplayOwner.value:null)
const servicePetInfo=computed(()=>{const r=service.value;if(!r)return null
 return (serviceIds.value.includes(r.service_record_id)?detail.value?.items.find(p=>p.pet_id===r.pet_id):null) || safeServiceContact.value?.pets.find(p=>p.pet_id===r.pet_id) || null
})
const servicePetName=computed(()=>servicePetInfo.value?.pet_name || (service.value?business.pet(service.value):''))
const serviceCustomerName=computed(()=>safeServiceContact.value?.customer || (service.value && serviceIds.value.includes(service.value.service_record_id)?detail.value?.customer_name:'') || '')
const baseServiceLine=computed(()=>{const r=service.value,b=bill.value;return r&&b?.order.order_id===r.order_id?b.items.find(i=>i.order_item_id===r.order_item_id&&i.pet_id===r.pet_id):null})
const careAlreadyOnOrder=computed(()=>!!careProject.value && !!service.value && bill.value?.order.order_id===service.value.order_id && bill.value.items.some(i=>i.pet_id===service.value?.pet_id && i.service_item_id===careProject.value))
const carePreviewAmount=computed(()=>{const a=baseServiceLine.value?.item_original_unit_price,b=moneyValue(carePrice.value);if(!a||!b||careAlreadyOnOrder.value)return ''
 const cents=(v:string)=>Number(v.split('.')[0])*100+Number((v.split('.')[1]||'').padEnd(2,'0'))
 const total=cents(a)+cents(b);return Number.isSafeInteger(total)?Math.floor(total/100)+'.'+String(total%100).padStart(2,'0'):''
})
async function loadServiceHeader(order:S['StaffOrder'],recordId:string){
 const actor=deskActor();careDisplayOwner.value=null
 if(!order.customer_id || order.order.store_id!==context.value?.staff_context?.store_id || !order.service_record_ids.includes(recordId))return
 try{const c=await api.call<S['StoreCustomer']>('/staff/customers/'+order.customer_id)
 if(actor===deskActor()&&service.value?.service_record_id===recordId&&service.value.order_id===order.order.order_id&&c.customer_id===order.customer_id)
  careDisplayOwner.value={actor,order:order.order.order_id,customer:c.customer_name,pets:c.pets.filter(p=>order.items.some(i=>i.pet_id===p.pet_id)).map(p=>({pet_id:p.pet_id,pet_name:p.pet_name,pet_breed:p.pet_breed,pet_type:p.pet_type}))}
 }catch{/* Names are optional; an unavailable header cannot call a different store or override the actual service. */}
}

function leaveServicePage(){
 if(serviceBusy.value || payBusy.value || cashier.blocked.value)return
 if(servicePane.value!=='detail'){if(servicePane.value==='interrupt'){clearStopDraft();serviceReason.value=''}if(servicePane.value==='care')clearCare();servicePane.value='detail';return}
 if(work.keepPhotoRecovery()){serviceError.value='请先核实当前服务照片的保存结果。';return}
 if(serviceFrom.value==='cash'){void resumeCashOriginal();return}
 serviceSurface.value=false
 if(serviceFrom.value==='desk'||serviceFrom.value==='business'){careDisplayOwner.value=null;++detailRequest;detail.value=null;cashier.reset();work.reset();if(serviceFrom.value==='desk')void refreshDesk();else if(businessLoaded.value)void business.load()}
}
async function openServiceSettlement(){const r=service.value,actor=deskActor(),from=serviceFrom.value;if(!r||payBusy.value)return;await cashier.open(r.order_id)
 if(actor===deskActor() && service.value?.service_record_id===r.service_record_id && bill.value?.order.order_id===r.order_id){cashOriginService={actor,order:r.order_id,id:r.service_record_id,from:from==='cash'?'source':from};servicePane.value='billing';cashFrom.value='service';cashActive.value=true;cashPane.value='detail'}
}
const serviceReason=ref(''),showCare=ref(false),careFor=ref(''),careProject=ref(''),carePrice=ref('')
const stopDraft=ref<{actor:string,id:string,order:string,pet:string,version:string}|null>(null),stopAmount=ref(''),stopConfirming=ref(false)
let stopGeneration=0
function clearStopDraft(){stopGeneration++;stopDraft.value=null;stopAmount.value='';stopConfirming.value=false}
watch(deskActor,()=>{clearStopDraft();stoppedFeeOrigin.value=null},{flush:'sync'})
const singleStopPet=computed(()=>{const b=bill.value,r=service.value;return !!r&&b?.order.order_id===r.order_id&&b.order.store_id===context.value?.staff_context?.store_id&&b.service_record_ids.length===1&&b.service_record_ids[0]===r.service_record_id})
function beginStop(row:S['StaffService']){
 if(phase.value!=='ready'||!context.value?.staff_context||row!==service.value||row.service_internal_status!=='in_progress')return
 clearStopDraft();serviceReason.value='';serviceError.value='';stopDraft.value={actor:deskActor(),id:row.service_record_id,order:row.order_id,pet:row.pet_id,version:row.service_record_version};servicePane.value='interrupt'
}
async function openStoppedFee(amount=''){
 const r=service.value,actor=deskActor()
 if(!r||r.service_internal_status!=='interrupted'||phase.value!=='ready'||payBusy.value||serviceBusy.value)return
 await openServiceSettlement()
 const s=settlement.value,b=bill.value
 if(deskActor()!==actor||r.service_record_id!==service.value?.service_record_id||b?.order.order_id!==r.order_id||!s||s.order_id!==r.order_id||s.settlement_scope!=='whole_order'||s.settlement_status!=='pending')return
 const current=()=>deskActor()===actor&&service.value?.service_record_id===r.service_record_id&&bill.value?.order.order_id===r.order_id&&settlement.value?.settlement_id===s.settlement_id&&settlement.value?.order_amount_version===s.order_amount_version
 if(!b.service_record_ids.includes(r.service_record_id)||!current())return
 if(b.service_record_ids.length>1){
  try{for(let i=0;i<b.service_record_ids.length;i+=2){
   const ids=b.service_record_ids.slice(i,i+2),rows=await Promise.all(ids.map(id=>api.call<S['StaffService']>('/staff/service-records/'+id)))
   if(!current())return
   if(rows.some((row,j)=>row?.service_record_id!==ids[j]||row.order_id!==r.order_id||!['completed','cancelled','interrupted'].includes(row.service_internal_status))){payError.value='同单仍有服务待办或未核实，请核对整单，不能提前收款。';return}
  }}catch{if(current())payError.value='暂时无法核对同单宠物服务，请重新打开原单。';return}
 }
 if(!dueForPayment.value){payError.value='同单仍有服务待办，请按原单核对；不能提前收款。';return}
 if(s.coupon_instance_id||couponBlocked.value||cashierBlocked.value){payError.value='原单暂不能调整应收，请先核对原有锁定状态。';return}
 stoppedFeeOrigin.value={actor,order:r.order_id,batch:s.settlement_id};openCashScreen('price',true)
 newReceivable.value=amount||'';settlementReason.value='';payError.value=''
}
async function confirmStop(){
 const generation=stopGeneration,q=stopDraft.value,r=service.value,why=serviceReason.value.trim(),typed=stopAmount.value.trim()
 const valid=()=>!!q&&stopDraft.value===q&&servicePane.value==='interrupt'&&phase.value==='ready'&&q.actor===deskActor()&&r===service.value&&r?.service_internal_status==='in_progress'&&q.id===r.service_record_id&&q.pet===r.pet_id&&q.order===r.order_id&&q.version===r.service_record_version
 if(!valid()||!r||!q||stopConfirming.value||serviceBusy.value)return
 const amount=typed&&singleStopPet.value?moneyValue(typed):''
 if(typed&&singleStopPet.value&&!amount){serviceError.value='请填写有效的可选应收，最多两位小数，或留空稍后核对。';return}
 stopConfirming.value=true
 try{
  const answer=await uni.showModal({title:'确认中止这只宠物的服务？',content:'只结束本次服务，不生成完成报告、收款或退款。费用另行明确。',confirmText:'确认中止',cancelText:'再核对'})
  if(!answer.confirm||!valid()||why!==serviceReason.value.trim()||typed!==stopAmount.value.trim())return
  if(!await work.edit('interrupt',{audit_reason:why||null}))return
  const after=service.value
  if(q.actor!==deskActor()||after?.service_record_id!==q.id||after.order_id!==q.order||after.pet_id!==q.pet||after.service_internal_status!=='interrupted'||!nextActualServiceVersion(q.version,after.service_record_version)){
   serviceError.value='本次中止状态尚未核实，请重新查看原服务；没有登记费用。';return
  }
  clearStopDraft();serviceReason.value='';servicePane.value='detail'
  if(amount)await openStoppedFee(amount);else await cashier.open(q.order)
 }finally{if(generation===stopGeneration)stopConfirming.value=false}
}

const careItems=ref<S['ServiceItem'][] >([])
// Form input belongs to the mounted page. A sent, unconfirmed request is not a draft.
function closeQuick(){quickMode.value=''}
async function showStock(){
  selectStaffTab('business');closeProductOrders();detailRequest++;detail.value=null;cashier.reset();work.reset();boardPanel.value=false;boarding.clearSelection()
  stockPanel.value=true;await stock.open()
}
async function showProductOrders(orderId?:string,counter=false){
  selectStaffTab('business');closeStock();cashier.reset();detailRequest++;detail.value=null
  work.reset();boardPanel.value=false;boarding.clearSelection();productOrderPanel.value=true
  if(orderId)await productOrders.openOrder(orderId)
  else if(counter)await productOrders.showCounter()
  else await productOrders.load()
}
function closeProductOrders(){const wasOpen=productOrderPanel.value;productOrderPanel.value=false;productOrders.reset();if(wasOpen)cashier.reset()}
watch(()=>[productOrders.view.value,productOrders.order.value?.order.order_id] as const,([,id],previous)=>{
  if(productOrderPanel.value && previous?.[1]!==undefined && previous[1]!==id)cashier.reset()
},{flush:'sync'})
async function payProductOrder(id:string){
  if(!productOrderPanel.value)return
  const actor=deskActor();await cashier.open(id)
  if(actor!==deskActor()||!productOrderPanel.value||productOrders.order.value?.order.order_id!==id||bill.value?.order.order_id!==id||!settlement.value)return
  cashActive.value=true;cashFrom.value='product';cashPane.value='detail'
  return focusOpened(true,'staff-settlement',
    ()=>productOrderPanel.value && productOrders.order.value?.order.order_id===id)
}
function closeStock(){stockPanel.value=false;stock.reset()}
function selectStaffTab(tab:typeof staffTabs[number]['id']){
  if(tab!==staffTab.value){
    if(walletOpen.value&&!closeWallet())return false
    reportOrigin.value=null;storeListOrigin.value=null;quickMemberTarget.value='';manage.closeCustomer();directoryFace.value='list';addingCustomer.value=false;addingPet.value=false;couponCustomerId.value='';directoryContact.value=false
    cashActive.value=false;priceReviewed.value=null;cashPane.value='detail'
    closeStock();closeProductOrders();closeQuick();detailRequest++;detail.value=null;cashier.reset();work.reset();boardPanel.value=false;boarding.clearSelection()
    staffTab.value=tab;admissionLookup.value=false;lookupMode.value='customer';staffPane.value='overview';businessPane.value='overview';businessTitle.value='';if(tab==='workbench')void refreshDesk();if(tab==='customers')void manage.findCustomers()
  }
  return staffTab.value===tab
}
function toggleQuick(mode:'temporary'|'member',initialCustomer=''){
  quickMemberTarget.value=mode==='member'?initialCustomer:''
  if(quickMode.value===mode&&!initialCustomer){closeQuick();return}
  closeQuick()
  const member=api.context.value?.staff_context
  if(!member)return
  quickMode.value=mode
}
async function leaveForAppointment(id:string){selectStaffTab('business');await open(id)}
type ReportBack=NonNullable<ReturnType<InstanceType<typeof StaffPerformance>['captureReport']>>
const reportOrigin=ref<{actor:string,id:string,criteria:ReportBack}|null>(null)
const storeListOrigin=ref<{actor:string,criteria:ReportBack}|null>(null)
const storeListBack=computed(()=>!!storeListOrigin.value&&storeListOrigin.value.actor===deskActor()&&phase.value==='ready'&&staffTab.value==='business'&&businessPane.value==='records'&&businessTitle.value==='订单与收银')
async function openStoreListFromReport(){
 const actor=deskActor(),criteria=personalReport.value?.captureOverview()
 if(phase.value!=='ready'||!context.value?.staff_context||staffTab.value!=='me'||staffPane.value!=='performance'||!criteria)return
 if(!selectStaffTab('business')||deskActor()!==actor)return
 storeListOrigin.value={actor,criteria};await openBusinessPane('orders')
}
async function backToOwnPerformance(){
 const saved=storeListOrigin.value
 if(!saved||!storeListBack.value||payBusy.value||cashierBlocked.value||!selectStaffTab('me'))return
 if(saved.actor!==deskActor()||phase.value!=='ready')return
 business.reset();staffPane.value='performance';await nextTick()
 if(staffTab.value==='me'&&saved.actor===deskActor()&&staffPane.value==='performance')await personalReport.value?.restoreReport(saved.criteria,false)
}

const canReturnReport=computed(()=>{const t=reportOrigin.value
 if(!t||t.actor!==deskActor()||staffTab.value!=='business'||attributionFocused.value||payBusy.value||cashierBlocked.value||serviceBusy.value||productOrders.busy.value)return false
 if(productOrderPanel.value)return !cashActive.value&&!productOrders.edit.value&&!productOrders.cancelling.value&&!productOrders.returnForm.value&&productOrders.order.value?.order.order_id===t.id
 return bill.value?.order.order_id===t.id&&cashPane.value==='detail'&&!boardPanel.value
})
async function backReportOrder(){const t=reportOrigin.value;if(!t||!canReturnReport.value)return
 selectStaffTab('me');if(t.actor!==deskActor()||staffTab.value!=='me')return;staffPane.value='performance';await nextTick()
 if(t.actor===deskActor()&&staffPane.value==='performance')await personalReport.value?.restoreReport(t.criteria)
}
async function openQuickOrder(order:S['StaffOrder']){
 const actor=deskActor(),criteria=staffTab.value==='me'&&staffPane.value==='performance'?personalReport.value?.captureReport():null
 selectStaffTab('business');await openBusinessOrder(order)
 if(criteria&&actor===deskActor()&&staffTab.value==='business')reportOrigin.value={actor,id:order.order.order_id,criteria}
}
function orderTime(id:string){
  const row=business.orderFor(id)
  return row?displayTime(row.order.created_at):''
}
function itemLabel(row:S['StaffService']){
  return business.orderFor(row.order_id)?.items.find(item=>item.order_item_id===row.order_item_id)?.item_name || serviceLabels[row.service_type]
}
async function openHeldOriginal(row:S['Settlement']){
 const member=context.value?.staff_context,actor=deskActor(),active=()=>phase.value==='ready'&&deskActor()===actor&&staffTab.value==='business'&&businessPane.value==='records'&&businessTab.value==='holds'&&holdRows.value.includes(row)
 if(!member||!active()||payBusy.value||!row.order_id||!row.settlement_id)return
 const id=row.order_id,batch=row.settlement_id
 await cashier.open(id,batch,active)
 if(!active()||bill.value?.order.store_id!==member.store_id||bill.value?.order.order_id!==id||settlement.value?.order_id!==id||settlement.value?.settlement_id!==batch)return
 serviceSurface.value=false;cashFrom.value='business';cashPane.value='detail';cashActive.value=true
}
async function openBusinessOrder(order:S['StaffOrder'],id?:string){
  const actor=deskActor()
  if(order.order.store_id!==context.value?.staff_context?.store_id || (id&&!order.service_record_ids.includes(id)))return
  if(order.order.order_type==='product')return showProductOrders(order.order.order_id)
  detailRequest++;detail.value=null
  boardPanel.value=false;boarding.clearSelection()
  try{
    if(order.order.order_type==='boarding'){
      work.reset()
      if(order.boarding_ids.length)await openBoardRow(order.boarding_ids[0])
      else await cashier.open(order.order.order_id)
      return
    }
    await work.order(order.service_record_ids,id)
    const row=work.record.value
    if(row?.service_internal_status==='not_started')await openLinkedAppointment(order,row)
    if(row && work.record.value?.order_id!==order.order.order_id)return
    await cashier.open(order.order.order_id)
    if(row && work.record.value?.service_record_id===row.service_record_id){await loadServiceHeader(order,row.service_record_id);if(actor!==deskActor()||work.record.value?.service_record_id!==row.service_record_id)return;serviceSurface.value=true;servicePane.value=id?'detail':'billing';serviceFrom.value='business';cashActive.value=!id&&!!settlement.value;if(cashActive.value){cashFrom.value='business';cashPane.value='detail'}}
  }
  catch(e){serviceError.value=(e as Error).message}
}
async function openBusinessService(row:S['StaffService']){
  const order=business.orderFor(row.order_id)
  if(order)await openBusinessOrder(order,row.service_record_id)
}
async function startSelected(){
  const row=service.value
  if(!row)return
  if(detail.value){if(await work.change(true))servicePane.value='detail';return}
  serviceError.value='请从原预约确认开工。'
}
async function openLinkedAppointment(order:S['StaffOrder'],row:S['StaffService']){
  const seq=detailRequest
  const current=()=>seq===detailRequest&&work.record.value===row&&context.value?.staff_context?.store_id===order.order.store_id
  try{
    for(const group of ['confirmed','history']){
      const visits=await api.all<S['StaffAppointmentSummary']>('/staff/appointments?view='+group)
      if(!current())return
      // The list intentionally omits customer_id. Narrow by the shop's pet, then verify
      // the owner on the detail and the exact related service link, never by display name.
      for(const visit of visits.filter(v=>v.store_id===order.order.store_id&&v.items.some(item=>item.pet_id===row.pet_id))){
        const linked=await api.detailWithServices<S['StaffAppointmentDetail']>('/staff/appointments/'+visit.appointment_id,'/staff')
        if(!current())return
        const {data,ids}=linked
        if(data?.appointment_id===visit.appointment_id&&data.store_id===order.order.store_id&&
           data.customer_id===order.customer_id&&ids.includes(row.service_record_id)){
          await open(visit.appointment_id,linked)
          if(detail.value?.appointment_id===visit.appointment_id&&work.record.value?.service_record_id!==row.service_record_id)
            await work.openService(row.service_record_id)
          return
        }
      }
    }
    serviceError.value='未找到关联预约，请从预约管理打开原服务。'
  }catch(e){serviceError.value=(e as Error).message}
}
async function completeSelected(){
  const row=service.value
  if(row && await work.change(false) && work.completedHere(row)){await cashier.open(row.order_id);servicePane.value='detail'}
}
async function serviceEdit(action:'cancel'|'interrupt'|'reopen'|'result'){
  const row=service.value
  if(!row)return
  if(action==='interrupt'){beginStop(row);return}
  if(action==='reopen' && settlement.value?.order_id===row.order_id && settlement.value.order_on_hold){
    serviceError.value='请先解除挂单，再重新处理服务。'
    return
  }
  const reason=serviceReason.value.trim() || null
  if(action!=='result'){
    const titles={cancel:'取消这只宠物的服务？',interrupt:'中止这只宠物的服务？',reopen:'重新处理这只宠物的服务？'}
    if(!(await uni.showModal({title:titles[action]})).confirm)return
  }
  if(service.value!==row)return
  if(await work.edit(action,{audit_reason:reason}) && (action!=='result'||work.completedHere(row))){
    serviceReason.value='';servicePane.value='detail';await cashier.open(row.order_id)
    if(businessLoaded.value)await business.load()
  }
}
function clearCare(){
  showCare.value=false;careFor.value='';careProject.value='';carePrice.value='';careItems.value=[]
}
async function toggleCare(){
  const id=service.value?.service_record_id
  if(showCare.value || !id){clearCare();return}
  careFor.value=id;showCare.value=true;servicePane.value='care'
  try{
    const items=await api.all<S['ServiceItem']>('/staff/service-items?business_item_category=other')
    if(careFor.value===id && service.value?.service_record_id===id)
      careItems.value=items.filter(row=>row.service_item_enabled)
  }catch(e){
    if(careFor.value===id)serviceError.value=(e as Error).message
  }
}
function selectCare(index:number){
  careProject.value=careItems.value[index]?.service_item_id || ''
  carePrice.value=careItems.value[index]?.reference_price || ''
}
async function addCare(){
  const row=service.value,price=moneyValue(carePrice.value)
  if(!row || !showCare.value || careFor.value!==row.service_record_id || payBusy.value)return
  if(!careProject.value || !price || price==='0.00'){serviceError.value='请选择护理项目并填写大于 0 元的价格。';return}
  if(careAlreadyOnOrder.value){serviceError.value='本宠本单已有该护理，不能重复追加。';return}
  const currentSettlement=settlement.value
  const version=currentSettlement?.order_id===row.order_id ? currentSettlement.order_amount_version : row.order_amount_version
  if(await work.edit('care-items',{service_item_id:careProject.value,item_original_unit_price:price,order_amount_version:version})
      && service.value?.service_record_id===row.service_record_id){
    clearCare();servicePane.value='detail'
    await cashier.open(row.order_id)
  }
}
watch(()=>service.value?.service_record_id,()=>{
  clearCare();serviceReason.value=''
},{flush:'sync'})
function checkLabel(part:string){return checks.value[part]?.tags?.join('、') || ({no_obvious_issue:'未见明显异常',abnormal:'异常',unable_to_check:'无法检查'} as Record<string,string>)[checks.value[part]?.result] || '请选择'}
function photoSlot(part:string,side:string){if(service.value && photoDrafts.value[service.value.service_record_id]?.[part+':'+side])return '已选，待提交';return service.value?.media.some(p=>p.comparison_group===part && p.media_stage===side)?'已记录':'暂无'}
async function convertVisit(){
  const visit=detail.value
  if(!visit || visitReview.value!=='arrive' || !arrivalAttested.value || !visitReviewCurrent?.())return
  await work.convert(visit)
  if(service.value || serviceIds.value.length){clearVisitReview();serviceSurface.value=true;servicePane.value='detail';serviceFrom.value='visit'}
  const failure=serviceError.value
  if(failure && detail.value?.appointment_id===visit.appointment_id){
    await open(visit.appointment_id)
    if(!serviceIds.value.length)serviceError.value=failure
  }
}
async function selectService(id:string){try{
 await work.openService(id)
 if(service.value?.service_record_id===id){serviceSurface.value=true;servicePane.value='detail';serviceFrom.value=detail.value?'visit':'source'}
}catch(e){error.value=(e as Error).message}}
const {phase,context,message}=api
// Refresh source data only after the refunded operation has a matched real receipt.
// Never subtract amounts in the client or overwrite someone else's current screen.
watch(refund.receipt,r=>{
 const t=refund.target.value;if(!r||!t||!context.value?.staff_context||t.kind!==r.kind||t.parent!==r.parent||t.id!==r.source)return
 if(r.kind==='order'&&bill.value?.order.order_id===r.parent&&settlement.value?.settlement_id===r.source){void cashier.refreshOriginal();return}
 if(r.kind==='recharge'&&walletOpen.value&&walletCustomer.value?.id===r.parent){if(person.value?.customer_id===r.parent){directoryBalanceRead++;directoryWallet.value=null}void walletPane.value?.readAfterRefund?.(r.parent)}
},{flush:'sync'})
watch([perfIdentity,()=>attributionOrder.value?.order.order_id],()=>{attributionFace.value=null},{flush:'sync'})
const appointments=ref<S['StaffAppointmentSummary'][] >([]),detail=ref<S['StaffAppointmentDetail']|null>(null)
const visitIsolated=computed(()=>!!detail.value && !boardPanel.value && !serviceIsolated.value && (!bill.value || !!service.value) && !walletOpen.value && !productOrderPanel.value && !stockPanel.value &&
 (staffTab.value==='workbench' || staffTab.value==='business'&&businessPane.value==='schedule' || staffTab.value==='me'&&staffPane.value==='inbox'))
function leaveStaffVisit(){
 if(changeBusy.value||busy.value||serviceBusy.value||cashier.blocked.value)return
 if(visitReview.value){clearVisitReview();changeNote.value='';return}
 if(showReschedule.value){showReschedule.value=false;changeError.value='';return}
 if(work.keepPhotoRecovery()){error.value='请先完成原服务照片核对。';return}
 ++detailRequest;detail.value=null;proposalPetNames.value={};showReschedule.value=false;work.reset()
}
function scheduleTab(slots:boolean){if(slots && view.value!=='day_slots')switchView({detail:{value:2}});else if(!slots&&view.value==='day_slots')switchView({detail:{value:0}})}
const staffNoteOpen=ref(false)
watch(()=>detail.value?.appointment_id,()=>{staffNoteOpen.value=false})
const proposalPetNames=ref<Record<string,string>>({})
const appointmentEditable=computed(()=>!!detail.value && ['pending','confirmed','awaiting_customer','awaiting_store'].includes(detail.value.appointment_status))
const visitReview=ref<''|'arrive'|'no-show'|'cancel'>(''),arrivalAttested=ref(false),visitClock=ref(Date.now())
let visitReviewCurrent:(()=>boolean)|undefined
function clearVisitReview(){visitReview.value='';arrivalAttested.value=false;visitReviewCurrent=undefined}
watch(detail,(row,_,onCleanup)=>{
 clearVisitReview();visitClock.value=Date.now()
 if(!row?.confirmed_start_at)return
 const wait=Date.parse(row.confirmed_start_at)-visitClock.value
 if(wait>0 && wait<2147483647){
  const t=setTimeout(()=>{visitClock.value=Date.now()},wait+1)
  ;(t as unknown as {unref?:()=>void}).unref?.()
  onCleanup(()=>clearTimeout(t))
 }
},{flush:'sync'})
const canMarkNoShow=computed(()=>!!detail.value?.confirmed_start_at && Date.parse(detail.value.confirmed_start_at)<=visitClock.value && !serviceIds.value.length)
function beginVisitReview(mode:'arrive'|'no-show'|'cancel'){
 const row=detail.value
 if(!row || !appointmentEditable.value || !row.confirmed_start_at || busy.value || changeBusy.value || serviceBusy.value)return
 if(mode==='arrive' && (row.appointment_type==='boarding'||serviceIds.value.length) || mode==='no-show'&&!canMarkNoShow.value)return
 const current=appointmentScope(row),member=context.value?.staff_context,rev=row.appointment_version
 if(!current()||!member)return
 visitReviewCurrent=()=>current()&&row.appointment_version===rev&&member.staff_id===context.value?.staff_context?.staff_id&&member.row_version===context.value?.staff_context?.row_version
 arrivalAttested.value=false;visitReview.value=mode;showReschedule.value=false
}
const visitHours=ref<S['BusinessHours']|null>(null)
const staffHoursHint=computed(()=>{
 const w=visitHours.value;if(!w)return '本店营业时段暂未读取，提交时核验。'
 const day=new Date(changeDay.value+'T12:00:00Z').getUTCDay()||7
 const spans=w.store_business_hours.filter(x=>x.weekday===day).map(x=>x.local_start+'–'+x.local_end)
 return (spans.length?'该日登记时段 '+spans.join('、'):'门店未登记该日营业时段')+'；临时休业依当前设置核验。'
})
function beginReschedule(){
  if(!detail.value)return
  showReschedule.value=!showReschedule.value
  if(showReschedule.value){const row=detail.value,current=appointmentScope(row);change.setDates(row);visitHours.value=null
   void api.call<S['BusinessHours']>('/stores/'+row.store_id+'/business-hours').then(h=>{if(current())visitHours.value=h},()=>{})
  }
}
function appointmentScope(row:S['StaffAppointmentDetail']){
  const seq=detailRequest,user=context.value?.platform_user_id
  return ()=>seq===detailRequest && detail.value===row && phase.value==='ready'
    && context.value?.platform_user_id===user && context.value?.staff_context?.store_id===row.store_id
}
function appointmentAction(action:string){
  const row=detail.value
  if(!row || busy.value)return
  return change.submit(row,row.store_id,action,appointmentScope(row),async()=>{
    await open(row.appointment_id);await load();if(desk.value)await manage.loadDesk()
  })
}
async function confirmAppointmentAction(action:string,title:string){
  const row=detail.value,note=changeNote.value
  if(!row || changeBusy.value || busy.value || (visitReview.value && (!visitReviewCurrent?.() || visitReview.value!==(action==='mark-no-show'?'no-show':'cancel'))))return
  const review=visitReviewCurrent
  const own=appointmentScope(row),current=()=>own()&&(!review || (review===visitReviewCurrent && review()))
  if((await uni.showModal({title})).confirm && current() && note===changeNote.value)await appointmentAction(action)
}
const error=ref(''),busy=ref(false),loading=ref(true),view=ref('pending'),serviceNames=ref<Record<string,string>>({})
const labels=['待处理','已确认','今日时段','历史预约'],views=['pending','confirmed','day_slots','history']
const petTypes:Record<string,string>={dog:'狗',cat:'猫',other:'其他'}
const key=actionKey()
const dateFilter=ref(''),typeFilter=ref('')
const typeLabels=['全部','洗护','美容','寄养'],typeKeys=['','wash','groom','boarding']
let revision=0,detailRequest=0
async function load(){
  const member=context.value?.staff_context
  if(!member)return
  const version=++revision;loading.value=true
  try{
    const [rows,services]=await Promise.all([
      api.all<S['StaffAppointmentSummary']>('/staff/appointments?view='+view.value
        +(dateFilter.value?'&business_date='+dateFilter.value:'')+(typeFilter.value?'&appointment_type='+typeFilter.value:'')),
      api.all<S['ServiceItem']>('/staff/service-items')])
    if(version===revision && context.value?.staff_context?.staff_id===member.staff_id){
      appointments.value=rows;serviceNames.value=Object.fromEntries(services.map(item=>[item.service_item_id,item.service_item_name]))
    }
  }catch(e){error.value=(e as Error).message}finally{if(version===revision)loading.value=false}
}
async function open(id:string,linked?:{data:S['StaffAppointmentDetail'],ids:string[]}){
  const seq=++detailRequest
  boardPanel.value=false;boarding.clearSelection()
  try{
    error.value='';serviceSurface.value=false;servicePane.value='detail';detail.value=null;proposalPetNames.value={};work.reset();cashier.reset();showReschedule.value=false;changeNote.value=''
    const {data:row,ids}=linked??await api.detailWithServices<S['StaffAppointmentDetail']>('/staff/appointments/'+id,'/staff')
    if(seq!==detailRequest || !context.value?.staff_context)return
    detail.value=row
    proposalPetNames.value=Object.fromEntries(row.items.map(pet=>[pet.pet_id,pet.pet_name]))
    await work.appointment(id,ids)
    if(row.active_proposal?.items.some(pet=>!proposalPetNames.value[pet.pet_id])){
      const customer=await api.call<S['StoreCustomer']>('/staff/customers/'+row.customer_id)
      if(seq===detailRequest && context.value?.staff_context)
        proposalPetNames.value={...Object.fromEntries(customer.pets.map(pet=>[pet.pet_id,pet.pet_name])),...proposalPetNames.value}
    }
  }catch(e){if(seq===detailRequest && context.value?.staff_context)error.value=(e as Error).message}
}
async function refresh(){
  const previousUser=context.value?.platform_user_id,previous=context.value?.staff_context
  const stockView=stockPanel.value?stock.view.value:null
  const hadProductPanel=productOrderPanel.value
  error.value='';await api.boot()
  const current=context.value?.staff_context
  if(!current || previousUser!==context.value?.platform_user_id || previous?.staff_id!==current.staff_id || previous?.store_id!==current.store_id || previous?.role_key!==current.role_key || previous?.row_version!==current.row_version)clearPrivate(!!current&&previousUser===context.value?.platform_user_id)
  else if(hadProductPanel && productOrderPanel.value)await productOrders.load()
  else if(stockPanel.value && stockView){
    if(stockView==='intake') {await stock.open(); if(stock.activeId.value)await stock.resume()}
    else if(stockView==='categories')await stock.showCategories()
    else if(stockView==='history')await stock.showHistory()
    else await stock.showProducts()
  }
  if(inviteRoute && phase.value==='ready')inviteToken.value=inviteRoute
  await Promise.all([load(),staffTab.value==='workbench'?refreshDesk():Promise.resolve()])
}
function resumeInvite(){if(inviteRoute && phase.value==='ready')inviteToken.value=inviteRoute}
async function login(){await api.login();resumeInvite();await load()}
async function rebind(){await api.rebind();resumeInvite();await load()}
async function signOut(){
  closeProductOrders();refund.beginSignOut();cashier.beginSignOut()
  try{await api.logout();inviteRoute=''}
  catch(e){error.value=(e as Error).message}
  finally{cashier.finishSignOut();refund.finishSignOut()}
}
async function phone(code:string){await api.phone(code);resumeInvite();await load()}
function switchView(e:any){detailRequest++;detail.value=null;appointments.value=[];view.value=views[Number(e.detail.value)];error.value='';load()}
function filterType(e:any){typeFilter.value=typeKeys[Number(e.detail.value)];detailRequest++;detail.value=null;load()}
function filterDate(e:any){dateFilter.value=e.detail.value;detailRequest++;detail.value=null;load()}
function dial(){if(detail.value?.customer_contact_mobile)uni.makePhoneCall({phoneNumber:detail.value.customer_contact_mobile})}
async function confirm(){
  if(busy.value || changeBusy.value || !detail.value)return
  const current=appointmentScope(detail.value),view=detailRequest
  if(!current())return
  busy.value=true;error.value=''
  const {appointment_id:id,appointment_version:version}=detail.value
  try{
    await api.call('/staff/appointments/'+id+'/confirm','POST',{appointment_version:version},key([id,version]))
    if(current()){await open(id);await load()}
  }catch(e){
    if(!current())return
    await open(id)
    if(view+1===detailRequest)error.value=(e as Error).message
  }finally{busy.value=false}
}
function clearPrivate(keepWalletReceipts=false){storeListOrigin.value=null;quickMemberTarget.value='';directoryFace.value='list';directoryPetId.value='';directoryContact.value=false;directoryWallet.value=null;addingPet.value=false;addingCustomer.value=false;reportOrigin.value=null;cashAttributionOpen.value=false;serviceCashReturn=null;cashOriginService=null;cashActive.value=false;priceReviewed.value=null;cashPane.value='detail';careDisplayOwner.value=null;serviceSurface.value=false;servicePane.value='detail';lookupMode.value='customer';admissionLookup.value=false;businessPane.value='overview';businessTitle.value='';staffPane.value='overview';deskTitleRevision++;deskStore.value='';deskAddress.value='';couponCustomerId.value='';if(!keepWalletReceipts)walletReceipts.value={};walletOpen.value=false;walletCustomer.value=null;closeStock();closeProductOrders();boarding.reset();inbox.reset();boardPanel.value=false;manage.reset();panel.value='';closeQuick();business.reset();cashier.reset();if(!work.keepPhotoRecovery())work.reset();staffTab.value='workbench';revision++;detailRequest++;appointments.value=[];detail.value=null;proposalPetNames.value={};serviceNames.value={}}
watch(phase,p=>{if(p!=='ready' && p!=='checking')clearPrivate()})
function home(){return uni.reLaunch({url:'/pages/index/index'})}
async function leaveWorkbench(){try{await api.rotate('customer');clearPrivate();await home()}catch(e){error.value=(e as Error).message}}
onUnload(()=>{api.detach();clearPrivate()})
onShow(async()=>{visitClock.value=Date.now();await refresh()
  if(phase.value==='login')await uni.reLaunch({url:'/pages/index/index?'+(routeMessage?messageQuery(routeMessage):'to=workbench')})
  else if(phase.value==='ready'&&!context.value?.staff_context)await home()
  else if(phase.value==='ready'&&routeMessage){const t=routeMessage;routeMessage=null
    if(t.store&&t.store!==context.value?.staff_context?.store_id||!await inbox.openReference(t.id))error.value='消息已失效或不属于当前门店。'
  }
})
</script>
<style>
/* Compile the shared base into this native page; the staff navigation still has its own scope. */
@import "../../../../../shared/k2.css";
</style>
<style scoped>
.screen { padding-bottom:calc(80px + env(safe-area-inset-bottom)); }
.staff-nav { position:fixed;z-index:5;left:0;right:0;bottom:0;display:flex;padding:4px 6px calc(4px + env(safe-area-inset-bottom));gap:2px;background:var(--np-color-surface);border-top:1px solid var(--np-color-border-subtle); }
.staff-nav button { flex:1;min-width:44px;min-height:48px;width:auto;line-height:1.3;margin:0;padding:4px 0;display:flex;flex-direction:column;justify-content:center;gap:2px;background:transparent;border:0;color:var(--np-color-text-secondary); }
.staff-nav button.active { color:var(--np-color-brand-strong);background:var(--np-color-brand-tint);font-weight:700; }
</style>
