<template>
  <view class="np-widget fd-board-panel">
    <view class="fd-navtitle"><button class="fd-back" :disabled="busy" aria-label="返回寄养上一级" @click="back"><view class="np-glyph np-i-back"/></button><text>{{admission?'寄养入住':care?(incident?'异常跟进':'记录照护'):checkout?(checkout.settlement?'更正实际时间':'核对离店'):rateOpen?'更正日价':row?'寄养详情':'寄养'}}</text></view>
    <view :class="{'fd-off':admission||row||care||checkout}">
      <view class="fd-section-line"><text class="fd-section-name">在住与历史</text><button class="fd-text-action" :disabled="busy" @click="emit('admit')">办理入住</button></view>
      <view class="fd-seg"><button v-for="tab in tabs" :key="tab.key" size="mini" class="secondary np-action np-secondary np-inline fd-seg-btn" :class="{'fd-on':view===tab.key}" @click="w.browse(tab.key)">{{tab.name}}</button></view>
      <view class="fd-list fd-card" :class="{'fd-off':!rows.length}"><button v-for="p in rows" :key="p.boarding_id" class="secondary np-action np-secondary fd-menurow fd-stay-row" @click="w.open(p.boarding_id)"><view class="fd-svc-thumb fd-stay-icon" aria-hidden="true">{{w.petName(p.pet_id).slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{w.petName(p.pet_id)}}</text><text class="fd-muted">{{p.actual_checkout_at?'实际离店':'预计离店'}} {{displayTime(p.actual_checkout_at || p.expected_checkout_at)}}</text></view><text class="fd-flag go">{{status[p.boarding_status]}}</text><view class="np-glyph np-i-right fd-chevron"/></button></view>
      <text v-if="loaded && !loading && !rows.length" class="fd-notice fd-neutral">暂无{{tabName}}记录</text>
    <button v-if="next" class="secondary np-action np-secondary" :disabled="loading" @click="w.list(view,true)">更多寄养</button>
    <view class="fd-section-line"><text class="fd-section-name">异常跟进</text><text v-if="next" class="fd-muted">当前已加载记录</text></view>
    <view v-if="pendingCare.length" class="fd-card fd-list"><button class="fd-menurow" v-for="event in pendingCare" :key="event.id" :disabled="busy" @click="w.open(event.stay)"><view class="np-glyph np-i-bell"/><view class="fd-grow"><text class="fd-menu-name">{{event.pet}} · {{event.label}}</text><text class="fd-muted">{{displayTime(event.at)}}</text></view><text class="fd-flag fd-alert">待处理</text><view class="np-glyph np-i-right fd-chevron"/></button></view>
    <text v-else-if="loaded && !loading && !listError" class="fd-notice fd-neutral">{{next?'已加载记录暂无待处理异常。':'当前列表暂无待处理异常。'}}</text>
    <text aria-live="polite" v-if="listError" class="notice np-feedback">{{listError}}</text>
    </view>
    <template v-if="admission">
      <view class="fd-admission-top"><text class="fd-section-name">当前顾客 · {{admission.customerName}}</text><text v-if="admission.appointment" class="fd-muted">原预约 {{admission.appointment}}</text>
        <view class="fd-admission-pets"><button v-for="p in admission.pets" :key="p.petId" class="fd-admission-pet" :class="{'fd-picked':w.admissionFocus.value===p.petId}" :disabled="busy" :aria-label="'定位入住资料：'+p.name+' · '+p.petId" @click="w.focusAdmissionPet(p.petId)">
          <view class="fd-initial">{{p.name.slice(0,1)}}</view><text class="fd-menu-name">{{p.name}}</text><text class="fd-muted">{{p.declined?'不接收':p.accepted?'已勾选接收':'待逐宠核对'}}</text></button></view>
        <text class="fd-muted">本次共 {{admission.pets.length}} 只，切换资料不会移除宠物。</text></view>
      <text v-if="w.admissionPosting.value" class="fd-notice fd-neutral" aria-live="polite">正在提交已核对的入住内容，请勿重复办理。</text>
      <view v-for="p in admission.pets" :key="p.petId" class="row np-row fd-card fd-admission-petform" :class="{'fd-off':w.admissionPosting.value||w.admissionFocus.value!==p.petId}">
        <view class="fd-between fd-admission-name"><view class="fd-svc-thumb">{{p.name.slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{p.name}}</text><text class="fd-muted">{{w.petSubtitle(p.petId) || ('本店宠物 #'+p.petId)}}</text></view></view>
        <BoardingTime v-model="p.checkIn" label="实际入住"/>
        <BoardingTime v-model="p.expected" label="预计离店"/>
        <text class="fd-field-label">本次日价（元）</text><input aria-label="本宠协商日价（元，须大于 0）" class="np-field" v-model="p.rate" type="digit" maxlength="20" placeholder="本宠协商日价（元，须大于 0）"/>
        <text class="fd-field-label">位置（选填）</text><input aria-label="安置位置（选填）" class="np-field" v-model="p.location" maxlength="64" placeholder="安置位置（选填）"/>
        <text class="fd-field-label">入住检查</text><picker aria-label="入住检查" class="np-field np-picker" :range="checkLabels" @change="p.check=checks[Number($event.detail.value)]">入店检查　{{checkLabels[checks.indexOf(p.check)] || '请现场检查'}}</picker>
        <textarea aria-label="异常或无法检查时，填写检查及与主人的沟通说明" class="np-field np-area" v-model="p.notes" maxlength="500" placeholder="异常或无法检查时，填写检查及与主人的沟通说明"/>
        <text>自带物品（选填）</text>
        <checkbox-group @change="p.belongings=$event.detail.value">
          <label v-for="it in belongings" :key="it.key"><checkbox :value="it.key" :checked="p.belongings.includes(it.key)"/>{{it.name}}</label>
        </checkbox-group>
        <picker class="np-field np-picker" :range="healthLabels" @change="p.health=healthKeys[Number($event.detail.value)]">健康资料　{{healthLabels[healthKeys.indexOf(p.health)]}}</picker>
        <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.pickPhotos(p)">选择健康资料图片（选填）</button>
        <button v-for="(photo,i) in p.pictures" :key="photo.key" size="mini" class="secondary np-action np-secondary np-inline" :disabled="busy" @click="p.pictures.splice(i,1)">移除资料 {{i+1}}</button>
        <textarea aria-label="特殊照护、饮食或随带物品补充（选填，不确定可写待核实）" class="np-field np-area" v-model="p.special" maxlength="1000" placeholder="特殊照护、饮食或随带物品补充（选填，不确定可写待核实）"/>
        <checkbox-group @change="p.accepted=checked($event,'yes',p.accepted)">
          <label><checkbox value="yes" :checked="p.accepted" :disabled="busy || p.declined"/>已核实本宠实际到店，门店决定接收入住</label>
        </checkbox-group>
        <checkbox-group v-if="admission.appointment" @change="p.declined=checked($event,'declined',p.declined)">
          <label><checkbox value="declined" :checked="p.declined" :disabled="busy || p.accepted"/>已现场检查并沟通，门店不接收本宠</label>
        </checkbox-group>
      </view>
      <template v-if="admission.appointment && hasDeclined">
        <text aria-live="polite" class="notice np-feedback">整笔预约将取消，仅保留勾选不接收的宠物检查记录，不上传图片。若其他宠物需入住，请先核对原预约。</text>
        <button class="secondary np-action np-secondary" :disabled="busy" @click="w.decline()">记录不接收并取消整笔预约</button>
      </template>
      <button class="np-action np-primary fd-admission-save" v-else :disabled="busy" @click="w.admit()">{{busy?'正在核对本次入住…':'确认办理实际入住'}}</button>
      <button class="secondary np-action np-secondary" :disabled="busy" @click="w.clearSelection()">先不办理（不改变原预约）</button>
      <button v-for="v in matches" :key="v.appointment_id" class="secondary np-action np-secondary" :disabled="busy" @click="$emit('appointment',v.appointment_id)">打开原预约 {{displayTime(v.confirmed_start_at || v.requested_start_at)}}</button>
    </template>
    <template v-if="row && order">
      <view v-if="!care && !checkout && !rateOpen && siblings.some(s=>s.boarding_status==='in_store')" class="fd-board-action-bg" aria-hidden="true"></view>
      <view :class="{'fd-off':care||checkout}">
      <view :class="{'fd-off':rateOpen}"><view class="fd-card fd-stay-hero"><view class="fd-between"><view class="fd-svc-thumb" aria-hidden="true">{{w.petName(row.pet_id).slice(0,1)}}</view><text class="fd-flag go">{{status[row.boarding_status]}}</text></view><text class="fd-detail-title">{{w.petName(row.pet_id)}} · 寄养</text><text class="fd-muted">原单 {{row.order_id}}</text>
        <view class="fd-facts"><view class="fd-between"><text>实际入住</text><text>{{localClock(row.check_in_at)}}</text></view><view class="fd-between"><text>预计离店</text><text>{{localClock(row.expected_checkout_at)}}</text></view><view class="fd-between"><text>今日公开动态</text><text>{{todayPublic}} 条</text></view><view class="fd-between"><text>本次日价</text><text>¥{{row.item_original_unit_price}}</text></view></view>
      </view>
      <view class="fd-card fd-stay-intake"><text class="fd-section-name">本次入住资料</text><view class="fd-between"><text class="fd-muted">随带物品</text><text>{{belongingNames(row.boarding_belongings || []) || '未登记'}}</text></view></view>
      <view v-if="row.actual_checkout_at">实际离店　{{localClock(row.actual_checkout_at)}} · {{row.boarding_billable_nights}} 晚</view>
      <view v-if="row.boarding_checkout_confirmed_at">首次确认本批费用　{{localClock(row.boarding_checkout_confirmed_at)}}</view>
      </view>
      <template v-if="row.boarding_status==='in_store' && !row.boarding_checkout_confirmed_at">
        <button class="fd-card-button fd-rate-entry" :class="{'fd-off':rateOpen}" aria-label="更正日价" :disabled="busy" @click="rateOpen=!rateOpen"><view class="np-glyph np-i-receipt"/><text class="fd-grow">{{rateOpen?'收起日价更正':'更正本次日价'}}</text><view class="np-glyph np-i-right fd-chevron"/></button>
        <view class="fd-card fd-rate-form" :class="{'fd-off':!rateOpen}">
        <view class="fd-pet-context"><view class="fd-svc-thumb" aria-hidden="true">{{w.petName(row.pet_id).slice(0,1)}}</view><view class="fd-grow"><text class="fd-service-name">{{w.petName(row.pet_id)}}</text><text class="fd-muted">{{w.petSubtitle(row.pet_id)}}</text></view></view>
        <text class="fd-field-label">本次整段日价（元）</text>
        <input aria-label="更正本次日价（元）" class="np-field" v-model="rate" type="digit" maxlength="20" placeholder="更正本次日价（元）"/>
        <text class="fd-field-label">说明（选填）</text><textarea aria-label="调价原因（选填）" class="np-field np-area fd-optional-reason" v-model="rateReason" maxlength="255" placeholder="调价原因（选填）"/>
        <text class="fd-notice fd-neutral">未离店前可更正本宠整次日价，不按时段拆价。免单请在最终结算办理。</text>
        <view class="fd-board-bar"><button class="np-action np-primary fd-card-button fd-primary" :disabled="busy" @click="w.setRate()">更正本宠整次日价</button></view>
        </view>
        <button aria-label="记一次真实照护" class="np-action np-primary fd-card-button fd-primary fd-stay-secondary-action" :class="{'fd-off':rateOpen}" :disabled="busy" @click="w.beginCare()">记照护</button>
      </template>
      <view :class="{'fd-off':rateOpen}"><view class="fd-section-line"><text class="fd-section-name">本宠照护时间轴</text></view>
      <view v-for="c in row.care_timeline" :key="c.boarding_event_id" class="fd-card fd-board-event">
        <view class="fd-between"><text class="fd-menu-name">{{careNames[c.boarding_event_type]}}</text><text class="fd-flag">{{c.boarding_event_visibility==='store_internal'?'仅本店':'顾客可见'}}</text></view><text class="fd-muted">{{localClock(c.occurred_at)}}</text>
        <text v-if="c.boarding_event_content">{{c.boarding_event_content}}</text>
        <view v-if="c.boarding_abnormal_handling_status">{{c.boarding_abnormal_handling_status==='handled'?'已处理':'异常待处理'}}</view>
        <text v-if="c.boarding_abnormal_handling_result">{{c.boarding_abnormal_handling_result}}</text>
        <button class="secondary np-action np-secondary np-inline" size="mini" v-for="(img,i) in c.boarding_event_media_refs" :key="img" @click="w.preview(img)">查看照护图片 {{i+1}}</button>
        <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.beginCare(c)">更正此条</button>
      </view>
      <text class="np-empty" v-if="!row.care_timeline.length">暂无照护记录</text>
      <view class="fd-section-line" :class="{'fd-off':siblings.length<2}"><text class="fd-section-name">同单其他宠物</text></view>
      <view class="fd-card fd-list" :class="{'fd-off':siblings.length<2}"><button v-for="s in siblings" :key="s.boarding_id" size="mini" class="secondary np-action np-secondary np-inline fd-menurow" :class="{'fd-off':s.boarding_id===row.boarding_id}" @click="w.open(s.boarding_id)"><view class="fd-svc-thumb fd-stay-icon" aria-hidden="true">{{w.petName(s.pet_id).slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{w.petName(s.pet_id)}}</text><text class="fd-muted">{{status[s.boarding_status]}}</text></view><view class="np-glyph np-i-right fd-chevron"/></button></view></view>
      </view>
      <template v-if="care"><view class="fd-card fd-pet-context" :class="{'fd-off':!!incident}"><view class="fd-svc-thumb" aria-hidden="true">{{w.petName(row.pet_id).slice(0,1)}}</view><view class="fd-grow"><text class="fd-service-name">{{w.petName(row.pet_id)}}</text><text class="fd-muted">{{w.petSubtitle(row.pet_id)}}</text></view></view>
      <view v-if="incident" class="fd-card fd-incident-original"><view class="fd-between"><text class="fd-section-name">{{w.petName(row.pet_id)}}</text><text class="fd-flag" :class="incident.boarding_abnormal_handling_status==='handled'?'yes':'hint'">{{incident.boarding_abnormal_handling_status==='handled'?'已处理':'待处理'}}</text></view>
        <text class="fd-muted">实际发生 {{localClock(incident.occurred_at)}}</text><text class="fd-incident-content">{{incident.boarding_event_content||'原记录未填写说明。'}}</text>
        <view class="fd-between"><text>可见范围</text><text>{{incident.boarding_event_visibility==='customer_visible'?'顾客可见':'仅本店'}}</text></view><view class="fd-between" v-if="incident.boarding_abnormal_handling_result"><text>已记录的处理结果</text><text>{{incident.boarding_abnormal_handling_result}}</text></view></view>
      <view v-if="incident" class="fd-reopen-notice fd-incident-warn"><view class="np-glyph np-i-alert" aria-hidden="true"/><text>消息已读不等于异常已处理。请按现场事实记录处理结果。</text></view>
      <view class="fd-section-line" :class="{'fd-off':!!incident}"><text class="fd-section-name">{{care.id?'更正原照护':'发生了什么？'}}</text></view><view class="fd-card fd-care-editor" :class="{'fd-incident-editor':!!incident}">
        <text v-if="incident" class="fd-field-label">更新本条异常的实际处理</text>
        <template v-if="care.id && care.abnormal">
          <label class="row np-row fd-handled-choice"><text>已实际处理</text><text v-if="incident" class="fd-handled-value">{{care.handled?'已勾选':'未勾选'}}</text><switch :checked="care.handled" :disabled="care.wasHandled" @change="care.handled=switchValue($event,care.handled)"/></label>
          <text v-if="incident && care.handled" class="fd-field-label">实际处理结果</text><textarea aria-label="填写实际处理结果" class="np-field np-area" v-if="care.handled" v-model="care.outcome" maxlength="500" placeholder="填写实际处理结果"/>
        </template>
        <button v-if="incident" class="fd-text-action fd-incident-toggle" :disabled="busy" @click="w.toggleFollowupSource()">{{w.followupSourceOpen.value?'收起原照护内容':'核对或更正原照护内容'}}</button>
        <view :class="{'fd-off':!!incident&&!w.followupSourceOpen.value}">
        <view class="fd-seg fd-care-seg" aria-label="选择实际发生的一种照护">
        <button class="np-action np-inline fd-seg-btn" v-for="kind in careTypes" :key="kind" size="mini" :class="care.type===kind?'active':'secondary'" :disabled="busy" @click="care.type=kind">{{careNames[kind]}}</button></view>
        <BoardingTime v-model="care.at" label="实际发生"/>
        <text class="fd-field-label">一句说明（选填）</text><textarea aria-label="简短说明（选填）" class="np-field np-area" v-model="care.content" maxlength="500" placeholder="简短说明（选填）"/>
        <picker class="np-field np-picker" :range="['仅本店（顾客不可见）','顾客可见']" @change="care.visibility=Number($event.detail.value)?'customer_visible':'store_internal'">
          可见范围　{{care.visibility==='store_internal'?'仅本店（顾客不可见）':'顾客可见'}}
        </picker>
        <label class="row np-row">通知顾客 <switch :checked="care.notify" @change="care.notify=switchValue($event,care.notify)"/></label>
        <text v-if="care.notify && care.visibility==='store_internal'">仅本店记录不会发送给顾客。</text>
        <label v-if="care.type==='other' || care.wasAbnormal" class="row np-row">异常事项
          <switch :checked="care.abnormal" :disabled="care.wasAbnormal" @change="setAbnormal(switchValue($event,care.abnormal))"/>
        </label>

        <button class="secondary np-action np-secondary np-inline" size="mini" :disabled="busy" @click="w.pickPhotos()">选照护图片（选填）</button>
        <button v-for="(id,i) in care.refs" :key="id" size="mini" class="secondary np-action np-secondary np-inline" :disabled="busy" @click="care.refs.splice(i,1)">移除原图 {{i+1}}</button>
        <button v-for="(p,i) in care.pictures" :key="p.key" size="mini" class="secondary np-action np-secondary np-inline" :disabled="busy" @click="care.pictures.splice(i,1)">移除新图 {{i+1}}</button>
        </view><view class="fd-board-bar"><button class="np-action np-primary fd-card-button fd-primary" aria-label="保存本宠这一次照护" :disabled="busy" @click="w.saveCare()">{{incident?(care.handled?'记录结果并保存原异常':'保存原异常跟进'):'保存本宠这一次照护'}}</button></view>
      </view></template>
      <view :class="{'fd-off':care||checkout||rateOpen}">
      <button v-if="siblings.some(s=>s.boarding_status==='in_store')" aria-label="核对本次实际接走的宠物" class="secondary np-action np-secondary fd-card-button fd-stay-primary-action" :class="{'fd-solo':row.boarding_status!=='in_store'||row.boarding_checkout_confirmed_at}" :disabled="busy" @click="w.beginCheckout()">核对离店</button>
      <view v-for="batch in order.settlements" :key="batch.settlement_id" class="row np-row">
        <template v-if="batch.settlement_scope==='boarding_batch'">
          <view>原批次 {{batch.settlement_id}} · {{batchPets(batch.boarding_ids)}}</view>
          <view>{{payNames[batch.settlement_status]}} · 应收 ¥{{batch.final_receivable_amount ?? '待确认'}} · 实收 ¥{{batch.paid_amount}}</view>
          <button class="secondary np-action np-secondary" :disabled="busy" @click="$emit('pay',batch.order_id,batch.settlement_id)">打开原批次／收款</button>
          <button v-if="batch.settlement_status==='pending' && !batch.coupon_instance_id" class="secondary np-action np-secondary" :disabled="busy" @click="w.beginCheckout(batch.settlement_id)">更正本批实际时间</button>
        </template>
      </view>
      </view>
      <template v-if="checkout"><view class="fd-checkout-check">
        <view v-if="checkout.settlement" class="fd-notice fd-neutral fd-first-confirmation"><text class="fd-menu-name">更正后将按实际时间重算应收</text><text>仅未收款且未锁券的原批次可在这里更正，首次确认时间不会被覆盖。</text><view v-for="pet in originalConfirmations" :key="pet.id"><text>{{pet.name}} · 首次确认 {{pet.at?localClock(pet.at)+'（北京时间）':'暂未读取，请核对原记录'}}</text></view></view>
        <view class="fd-section-line"><text class="fd-section-name">{{checkout.settlement?'原批次宠物':'本次离店的宠物'}}</text><text v-if="!checkout.settlement" class="fd-muted">已选 {{selectedCount}} / {{checkout.items.length}} 只</text></view>
        <view class="fd-card fd-list fd-choose-stays">
          <view v-for="p in checkout.items" :key="p.id">
            <checkbox-group v-if="!checkout.settlement" @change="p.selected=$event.detail.value.includes('yes')">
              <label class="fd-checkout-pet" :class="{'fd-pet-checked':p.selected}"><checkbox class="fd-source-check" value="yes" :checked="p.selected"/><text class="fd-check-sign" aria-hidden="true">{{p.selected?'✓':''}}</text><view class="fd-svc-thumb fd-stay-icon" aria-hidden="true">{{w.petName(p.petId).slice(0,1)}}</view><view class="fd-grow"><text class="fd-menu-name">{{w.petName(p.petId)}}</text><text class="fd-muted">¥{{p.rate}} / 晚</text></view><text class="fd-pick-status">{{p.selected?'本次接走':'未选择'}}</text></label>
            </checkbox-group>
            <text v-else class="fd-menu-name">{{w.petName(p.petId)}} · 原批次</text>
          </view>
          <text class="fd-muted fd-stay-hint">{{checkout.settlement?'只能更正原批次实际时间，不改变本次宠物范围。':'只勾选现场实际接走的宠物。未选中的继续在住。'}}</text>
        </view>
        <view v-for="p in checkout.items" :key="p.id">
          <template v-if="p.selected"><view class="fd-card fd-check-facts">
            <text class="fd-section-name">{{w.petName(p.petId)}} · 核对实际时间</text>
            <BoardingTime v-model="p.checkIn" label="实际入住"/><BoardingTime v-model="p.checkOut" label="实际离店"/>
            <view class="fd-between"><text>本次日价</text><text>¥{{p.rate}} / 晚</text></view>
            <view class="fd-between"><text>计费核对</text><text>{{w.estimate(p)}}</text></view>
            <view class="fd-between"><text>随带物品</text><text>{{checkoutBelongings(p.id) || '未登记'}}</text></view>
          </view></template>
        </view>
        <view class="fd-card fd-check-totals">
          <text class="fd-section-name">本批应收核对</text>
          <view v-if="quote" class="fd-facts"><view class="fd-between"><text>本批基础费</text><text>¥{{quote.base}}</text></view><view v-if="quote.delta!=='0.00'" class="fd-between"><text>保留原批调整</text><text>¥{{quote.delta}}</text></view><view class="fd-between fd-total-amount"><text>预计应收</text><text>¥{{quote.total}}</text></view></view>
          <text v-else class="fd-muted">{{selectedCount?'请核对已选宠物的实际时间。':'请选择本次实际接走的宠物，选好后逐只核对时间与费用。'}}</text>
          <text v-if="checkout.settlement" class="fd-field-label">更正说明（选填）</text><input aria-label="更正原因（选填）" class="np-field" v-if="checkout.settlement" v-model="checkout.reason" maxlength="255" placeholder="更正原因（选填）"/>
        </view>
        <text class="fd-notice fd-neutral fd-check-notice">按北京时间 03:00 计晚，入住恰在截点不计，离店恰在截点计，0 晚合法。核对并交还随带物品；保存应收后只有本批宠物离店，不能当作已收款。</text>
        <view class="fd-board-bar"><text class="fd-bar-note">{{checkout.settlement?'更正原批应收，不登记收款':'保存应收，不代表已收款'}}</text><button class="np-action np-primary fd-card-button fd-primary" :disabled="busy || !quote" @click="w.submitCheckout()">{{checkout.settlement?'确认更正原批实际时间':'确认已接走并保存本批应收'}}</button></view>
      </view></template>
    </template>
    <text v-if="busy">正在处理…</text><text aria-live="polite" v-if="error" class="notice np-feedback">{{error}}</text><text v-if="info">{{info}}</text>
  </view>
</template>
<script setup lang="ts">
import {switchValue} from './input-event'
import {computed} from 'vue'
import type {BoardingWork} from './boarding'
import {displayTime} from '../../../../../shared/k2'
import {careNames,careTypes,localClock} from '../../../../../shared/boarding-clock'
import BoardingTime from '../../components/BoardingTime.vue'
const props=defineProps<{work:BoardingWork}>()
const emit=defineEmits<{(e:'close'):void;(e:'admit'):void;(e:'appointment',id:string):void,(e:'pay',order:string,batch:string):void}>()
const w=props.work
const {row,rows,order,siblings,admission,hasDeclined,checkout,care,view,next,loaded,busy,loading,error,info,listError,rate,rateReason,matches,quote}=w
async function back(){
 if(busy.value)return
 if(rateOpen.value){w.closeRate();return}
 if(admission.value){const r=await uni.showModal({title:'返回寄养记录？',content:'本页尚未提交的入住内容不会保存。'});if(r.confirm&&!busy.value)emit('close');return}
 if(row.value&&(care.value||checkout.value)){
  const id=row.value.boarding_id;const r=await uni.showModal({title:'返回寄养详情？',content:'尚未提交的内容不会保存；已落账的原记录不变。'})
  if(r.confirm&&!busy.value&&row.value?.boarding_id===id)await w.open(id);return
 }
 if(row.value){await w.browse(view.value);return}
 emit('close')
}
const {rateOpen}=w
const originalConfirmations=computed(()=>{
 const f=checkout.value;if(!f?.settlement)return []
 return siblings.value.filter(s=>s.settlement_id===f.settlement&&f.items.some(p=>p.id===s.boarding_id)).map(s=>({id:s.boarding_id,name:w.petName(s.pet_id),at:s.boarding_checkout_confirmed_at}))
})
const selectedCount=computed(()=>checkout.value?.items.filter(p=>p.selected).length ?? 0)
const todayPublic=computed(()=>{const day=localClock().slice(0,10);return row.value?.care_timeline.filter(e=>e.boarding_event_visibility==='customer_visible'&&localClock(e.occurred_at).slice(0,10)===day).length ?? 0})
const incident=computed(()=>{
 const d=care.value,r=row.value
 if(!d?.id||!d.wasAbnormal||!r)return null
 return r.care_timeline.find(e=>e.boarding_id===r.boarding_id&&e.boarding_event_id===d.id&&e.row_version===d.version&&!!e.boarding_abnormal_handling_status)||null
})
const pendingCare=computed(()=>rows.value.flatMap(s=>s.care_timeline.filter(e=>e.boarding_abnormal_handling_status==='pending').map(e=>({id:e.boarding_event_id,stay:s.boarding_id,pet:w.petName(s.pet_id),label:careNames[e.boarding_event_type],at:e.occurred_at}))))
const tabs=[{key:'in_store',name:'在住'},{key:'pending_settlement',name:'已离店待结'},{key:'history',name:'寄养历史'}] as const
function checked(event:unknown,key:string,previous:boolean){
  const values=(event as {detail?:{value?:unknown}} | undefined)?.detail?.value
  if(!Array.isArray(values))return previous
  if(!values.length)return false
  return values.length===1 && values[0]===key?true:previous
}
const tabName=computed(()=>tabs.find(t=>t.key===view.value)?.name)
const status={in_store:'在住',checked_out:'已离店',cancelled:'已取消'}
const payNames={pending:'待结算',paid:'已收款',waived:'已免单',cancelled:'已取消'}
const checkLabels=['请选择检查结果','未见明显异常','发现异常','无法检查'],checks=['','no_obvious_issue','abnormal','unable_to_check'] as const
const healthLabels=['未填写','已提供','未提供','待核实'],healthKeys=['','provided','not_provided','unverified'] as const
const belongings=[{key:'food',name:'主粮'},{key:'bowl',name:'碗'},{key:'bed',name:'窝'},{key:'leash',name:'牵引绳'},{key:'toy',name:'玩具'},{key:'medicine',name:'药品'}] as const
const batchPets=(ids:string[])=>siblings.value.filter(p=>ids.includes(p.boarding_id)).map(p=>w.petName(p.pet_id)).join('、')
const belongingNames=(keys:ReadonlyArray<string>)=>belongings.filter(item=>keys.includes(item.key)).map(item=>item.name).join('、')
const checkoutBelongings=(id:string)=>belongingNames(siblings.value.find(p=>p.boarding_id===id)?.boarding_belongings || [])
function setAbnormal(value:boolean){
  if(!care.value)return
  care.value.abnormal=value
  if(value)care.value.notify=true
}
</script>
