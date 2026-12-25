<template>
  <view class="screen">
    <view v-if="phase!=='ready'" class="card"><text>{{message || '正在核对工作台身份…'}}</text>
      <button class="secondary" @click="refresh">重试</button><button class="secondary" @click="home">返回顾客端</button></view>
    <template v-if="phase==='ready' && context?.staff_context">
      <view v-if="refundTarget && refundReadable" id="staff-refund"><StaffRefunds :work="refund"/></view>
      <view v-if="staffTab==='workbench'" class="card">
        <view class="heading">工作台</view>
        <button class="secondary" @click="showBoardings('in_store')">寄养：在住、离店与待结批次</button>
        <button class="secondary" @click="manage.run(manage.loadDesk)">查看门店待办</button>
        <template v-if="desk">
          <view v-for="entry in desk.pending_appointment" :key="entry.resource_id" class="row" @click="open(entry.resource_id)">待确认预约 · {{displayTime(entry.occurred_at)}}</view>
          <view v-for="entry in desk.active_boarding" :key="'stay'+entry.resource_id" class="row" @click="openTask(entry)">在住寄养 · 实际入住 {{displayTime(entry.occurred_at)}}</view>
          <view v-for="entry in desk.exception_and_due" :key="entry.kind+entry.resource_id" class="row" @click="openTask(entry)">
            {{entry.kind==='appointment'?(entry.order_id?'营业变动 · 查看原单':'预约待处理'):entry.kind==='boarding'?'寄养预计离店，请核对':entry.kind==='settlement'?'原批次待收款':'服务待结算'}} · {{displayTime(entry.occurred_at)}}
          </view>
          <view v-if="!desk.pending_appointment.length && !desk.exception_and_due.length">暂无待确认或待结算</view>
        </template>
      </view>
      <view v-if="staffTab==='quick' || staffTab==='customers'" class="card">
        <view class="heading">{{staffTab==='quick'?'快捷入口':'客户'}}</view>
        <template v-if="staffTab==='quick'">
          <button class="secondary" @click="toggleQuick('temporary')">临时开单</button>
          <button class="secondary" @click="toggleQuick('member')">会员开单</button>
          <QuickServiceForm v-if="quickMode" :key="quickMode" :api="api" :mode="quickMode"
            @created="openQuickOrder" @appointment="leaveForAppointment"/>
          <button class="secondary" @click="selectStaffTab('customers')">顾客查询／现场寄养入住</button>
        </template>
        <template v-else>
          <input v-model="query" placeholder="姓名、电话、微信或宠物名"/>
          <button class="secondary" @click="manage.run(manage.findCustomers)">查询本店顾客</button>
          <button v-for="row in people" :key="row.customer_id" class="secondary" @click="manage.run(()=>manage.openCustomer(row.customer_id))">
            {{row.customer_name}} · {{row.pets.map(p=>p.pet_name).join('、')}}
          </button>
          <button class="secondary" @click="addingCustomer=!addingCustomer">{{addingCustomer?'收起':'新增顾客'}}</button>
          <view v-if="addingCustomer">
            <input v-model="newCustomer" placeholder="顾客称呼"/>
            <input v-model="newPhone" placeholder="手机号"/>
            <input v-model="newWechat" placeholder="微信号"/>
            <button :disabled="manageBusy" @click="manage.run(manage.saveCustomer)">保存顾客</button>
          </view>
          <view v-if="person">
            <button class="secondary" @click="openWallet(person.customer_id,person.customer_name)">顾客钱包与充值记录</button>
            <button class="secondary" @click="couponCustomerId=couponCustomerId===person.customer_id?'':person.customer_id">会员资产 · 优惠券</button>
            <StaffCustomerCoupons v-if="couponCustomerId===person.customer_id" :key="context.platform_user_id+':'+context.staff_context.store_id+':'+context.staff_context.staff_id+':'+context.staff_context.role_key+':'+person.customer_id"
              :api="api" :store="context.staff_context.store_id" :customer="{id:person.customer_id,name:person.customer_name}"/>
            <view class="heading">{{person.customer_name}}</view>
            <view>{{person.customer_contact_mobile || ''}}　{{person.customer_contact_wechat || ''}}</view>
            <checkbox-group @change="selectedPets=$event.detail.value">
              <label v-for="p in person.pets" :key="p.pet_id" class="row"><checkbox :value="p.pet_id"/>{{p.pet_name}} · {{p.pet_breed || '不详'}}</label>
            </checkbox-group>
            <button class="secondary" @click="addingPet=!addingPet">{{addingPet?'收起':'新增宠物'}}</button>
            <view v-if="addingPet">
              <input v-model="newPet" placeholder="宠物昵称"/>
              <picker :range="['狗','猫','其他']" @change="newPetType=Number($event.detail.value)">{{['狗','猫','其他'][newPetType]}}</picker>
              <input v-model="newBreed" placeholder="品种（不明确可填不详）"/>
              <button :disabled="manageBusy" @click="manage.run(manage.savePet)">保存宠物</button>
            </view>
            <picker mode="date" :value="arrivalDay" @change="arrivalDay=$event.detail.value">到店日期　{{arrivalDay}}</picker>
            <picker mode="time" :value="arrivalTime" @change="arrivalTime=$event.detail.value">到店时间　{{arrivalTime}}</picker>
            <button class="secondary" @click="manage.run(manage.lookupAppointment)">查同次到店预约</button>
            <button class="secondary" v-for="match in matches" :key="match.appointment_id" @click="open(match.appointment_id)">打开原预约 · {{displayTime(match.confirmed_start_at || match.requested_start_at)}}</button>
            <view v-if="matchReady && !matches.length">未找到对应的已确认预约</view>
            <button class="secondary" :disabled="!selectedPets.length" @click="beginWalkin">为所选宠物办理现场寄养</button>
          </view>
        </template>
      </view>
      <view v-if="staffTab==='business' && !stockPanel && !productOrderPanel" class="card">
        <view class="heading">商品处理</view>
        <button class="secondary" @click="openWallet()">订单与收银 · 充值记录</button>
        <button class="secondary" @click="showProductOrders()">商品需求 · 待处理与待付款</button>
        <button class="secondary" @click="showProductOrders(undefined,true)">柜台商品开单</button>
        <button class="secondary" @click="showStock">商品管理 · 分类、入库与库存纠错</button>
      </view>
      <StaffWallet v-if="walletOpen" ref="walletPane" :key="context.staff_context.store_id+':'+(walletCustomer?.id||'all')" :api="api"
        :customer="walletCustomer" :store="context.staff_context.store_id" :writable="walletWritable" :resume="walletResume" :refund-readable="refundReadable" @refund="openRechargeRefund" @receipt="rememberWalletReceipt" @close="closeWallet"/>
      <StaffStock v-if="staffTab==='business' && stockPanel" :work="stock" @close="closeStock"/>
      <StaffProductOrders v-if="staffTab==='business' && productOrderPanel" :work="productOrders" @close="closeProductOrders" @pay="payProductOrder"/>
      <view v-if="staffTab==='business' && !stockPanel && !productOrderPanel" class="card">
        <view class="heading">预约管理</view>
        <picker :range="labels" @change="switchView">{{ labels[views.indexOf(view)] }}</picker>
        <picker :range="typeLabels" @change="filterType">预约类型　{{ typeLabels[typeKeys.indexOf(typeFilter)] }}</picker>
        <picker mode="date" :value="dateFilter" @change="filterDate">预约日期　{{ dateFilter || (view==='day_slots'?'今天':'全部日期') }}</picker>
        <button class="secondary" v-if="dateFilter" @click="dateFilter='';load()">清除日期</button>
        <button class="secondary" @click="refresh">刷新预约</button>
        <view v-for="item in appointments" :key="item.appointment_id" class="row" @click="open(item.appointment_id)">
          {{ displayTime(item.confirmed_start_at || item.requested_start_at) }}　{{ item.customer_name }} · {{ item.items.map(p=>p.pet_name).join('、') }}
        </view>
        <text v-if="!loading && !error && !appointments.length">暂无此类预约</text>
      </view>
      <view id="staff-appointment" v-if="detail" class="card">
        <view class="heading">{{ detail.customer_name }}的预约</view>
        <view>{{ statusLabel(detail.appointment_status) }} · {{ displayTime(detail.confirmed_start_at || detail.requested_start_at) }}</view>
        <view v-if="detail.boarding_checkout_at">预计离店　{{ displayTime(detail.boarding_checkout_at) }}</view>
        <view v-for="pet in detail.items" :key="pet.pet_id" class="row">
          {{ pet.pet_name }} · {{ pet.pet_breed || petTypes[pet.pet_type] }} · {{ pet.service_item_id ? serviceNames[pet.service_item_id] || '项目 '+pet.service_item_id : '寄养' }}
        </view>
        <view v-if="detail.customer_contact_mobile" class="row" @click="dial">电话　{{ detail.customer_contact_mobile }}</view>
        <view v-if="detail.customer_contact_wechat">微信　{{ detail.customer_contact_wechat }}</view>
        <view v-if="detail.special_request">本次要求　{{ detail.special_request }}</view>
        <view v-if="detail.appointment_status==='pending'">共享提醒暂不可用，可继续。</view>
        <view v-if="detail.store_response_reason">门店说明　{{detail.store_response_reason}}</view>
        <view v-if="detail.appointment_cancel_reason==='no_show'">未到店</view>
        <view v-if="detail.active_proposal">
          <view>建议到店　{{displayTime(detail.active_proposal.requested_start_at)}}</view>
          <view>回应截止　{{displayTime(detail.active_proposal.reschedule_proposal_expires_at)}}</view>
          <view v-if="detail.active_proposal.boarding_checkout_at">建议离店　{{displayTime(detail.active_proposal.boarding_checkout_at)}}</view>
          <view v-for="pet in detail.active_proposal.items" :key="pet.pet_id" class="row">
            {{proposalPetNames[pet.pet_id] || '宠物 '+pet.pet_id}} · {{pet.service_item_id ? serviceNames[pet.service_item_id] || '项目 '+pet.service_item_id : '寄养'}}
          </view>
          <template v-if="detail.active_proposal.reschedule_proposed_by_actor_type==='customer'">
            <button :disabled="changeBusy" @click="appointmentAction('accept')">同意改期</button>
            <button class="secondary" :disabled="changeBusy" @click="appointmentAction('decline')">拒绝改期</button>
          </template>
          <button v-else class="secondary" :disabled="changeBusy" @click="appointmentAction('withdraw')">撤回建议</button>
        </view>
        <view v-if="appointmentEditable">
          <input v-model="changeNote" placeholder="说明（选填）" maxlength="255"/>
          <button v-if="!detail.confirmed_start_at" class="secondary" :disabled="changeBusy" @click="appointmentAction('reject')">拒绝预约</button>
          <button v-else class="secondary" :disabled="changeBusy" @click="confirmAppointmentAction('cancel','取消这笔预约？')">取消预约</button>
          <button v-if="canMarkNoShow" class="secondary" :disabled="changeBusy" @click="confirmAppointmentAction('mark-no-show','已核实顾客未到店？')">标记未到店</button>
          <button v-if="!detail.active_proposal" class="secondary" @click="beginReschedule">{{showReschedule?'收起改期':'建议新时间'}}</button>
          <template v-if="showReschedule">
            <picker mode="date" :value="changeDay" @change="changeDay=$event.detail.value">新到店日期　{{changeDay}}</picker>
            <picker mode="time" :value="changeTime" @change="changeTime=$event.detail.value">新到店时间　{{changeTime}}</picker>
            <template v-if="detail.appointment_type==='boarding'">
              <picker mode="date" :value="changeEndDay" @change="changeEndDay=$event.detail.value">新离店日期　{{changeEndDay}}</picker>
              <picker mode="time" :value="changeEndTime" @change="changeEndTime=$event.detail.value">新离店时间　{{changeEndTime}}</picker>
            </template>
            <button :disabled="changeBusy" @click="appointmentAction('reschedule-proposals')">发送改期建议</button>
          </template>
        </view>
        <text v-if="changeError" class="notice">{{changeError}}</text>
        <button v-if="detail.appointment_status==='pending'" :disabled="busy" @click="confirm">确认预约</button>
        <button v-if="appointmentEditable && detail.confirmed_start_at && detail.appointment_type==='boarding'" class="secondary" @click="beginVisitBoarding">从本预约办理实际入住</button>
        <button v-if="appointmentEditable && detail.confirmed_start_at && detail.appointment_type!=='boarding' && !serviceIds.length" :disabled="serviceBusy" @click="convertVisit">到店转服务单</button>
        <button v-for="(id,index) in serviceIds" :key="id" class="secondary" :disabled="serviceBusy" @click="selectService(id)">{{detail.items[index]?.pet_name || '宠物'}} · 查看服务</button>
      </view>
      <view v-if="staffTab==='business' && !stockPanel && !productOrderPanel" class="card">
        <view class="heading">业务</view>
        <button class="secondary" @click="showBoardings('in_store')">寄养管理</button>
        <button class="secondary" @click="showBoardings('pending_settlement')">已离店待结（无须先挂单）</button>
        <picker :range="businessLabels" @change="business.select(businessViews[Number($event.detail.value)])">
          {{businessLabels[businessViews.indexOf(businessTab)]}}
        </picker>
        <template v-if="businessTab==='holds'">
          <input v-model="businessPhone" placeholder="手机号、微信、宠物昵称或订单号"/>
          <picker :range="['未解除','已解除']" @change="holdsState=Number($event.detail.value)?'released':'open';business.load()">
            {{holdsState==='open'?'未解除':'已解除'}}
          </picker>
        </template>
        <template v-else>
          <input v-model="businessPhone" placeholder="顾客手机号（选填）"/>
          <picker :range="['全部结算状态','未收款','已收款','已免单','部分退款','已退款']"
            @change="businessPayment=paymentFilters[Number($event.detail.value)]">
            结算状态　{{paymentLabel[businessPayment] || '全部'}}
          </picker>
          <picker mode="date" :value="businessFrom" @change="businessFrom=$event.detail.value">开始日期　{{businessFrom || '默认'}}</picker>
          <picker mode="date" :value="businessTo" @change="businessTo=$event.detail.value">结束日期　{{businessTo || '默认'}}</picker>
          <button v-if="businessFrom || businessTo" class="secondary" @click="businessFrom='';businessTo=''">清除日期</button>
        </template>
        <picker :range="businessTypes" @change="pickBusinessType(Number($event.detail.value))">
          业务类型　{{businessTypes[businessTypeKeys.indexOf(businessType)] || '全部'}}
        </picker>
        <picker v-if="businessTab==='history'" :range="['全部服务状态','已完成','已取消','已中止']"
          @change="businessStatus=['','completed','cancelled','interrupted'][Number($event.detail.value)]">
          服务状态　{{serviceStatus[businessStatus] || '全部'}}
        </picker>
        <button :disabled="businessBusy" class="secondary" @click="business.load()">查询</button>
        <template v-if="businessTab==='holds'">
          <button v-for="row in holdRows" :key="row.settlement_id" class="secondary" @click="cashier.open(row.order_id,row.settlement_id)">
            {{row.order_held_at?displayTime(row.order_held_at):'挂单时间待核对'}} · {{business.person(business.orderFor(row.order_id))}} · 订单 {{row.order_id}}
            · {{paymentLabel[row.payment_status]}} · 应收 ¥{{row.final_receivable_amount ?? '待确认'}}
          </button>
        </template>
        <template v-else-if="businessTab==='orders'">
          <button v-for="row in businessOrders" :key="row.order.order_id" class="secondary" @click="openBusinessOrder(row)">
            {{displayTime(row.order.created_at)}} · {{business.person(row)}} · {{row.items.map(item=>item.item_name).join('、')}}<text v-if="productScenario(row)"> · {{productScenario(row)}}</text>
            · 应收 ¥{{row.order.final_receivable_amount ?? '待确认'}} · 实收 ¥{{row.order.paid_amount}}
          </button>
        </template>
        <template v-else>
          <button v-for="row in businessServices" :key="row.service_record_id" class="secondary" @click="openBusinessService(row)">
            {{orderTime(row.order_id)}}
            · {{business.person(business.orderFor(row.order_id))}} / {{business.pet(row)}} · {{itemLabel(row)}}
            · {{serviceStatus[row.service_internal_status]}} · {{paymentLabel[business.orderFor(row.order_id)?.order.payment_status||''] || '待核对'}}
            · 整单应收 ¥{{business.orderFor(row.order_id)?.order.final_receivable_amount ?? '待确认'}}
          </button>
        </template>
        <button v-if="businessNext" :disabled="businessBusy" class="secondary" @click="business.load(true)">更多记录</button>
        <text v-if="businessLoaded && !businessBusy && !(businessTab==='holds'?holdRows:businessTab==='orders'?businessOrders:businessServices).length">暂无记录</text>
        <text v-if="businessError" class="notice">{{businessError}}</text>
      </view>
      <StaffBoarding id="staff-boarding" v-if="boardPanel" :work="boarding" @pay="cashier.open" @appointment="leaveForAppointment"/>
      <MessageCenter v-if="staffTab==='workbench' || staffTab==='me'" :inbox="inbox"/>
      <view id="staff-service" v-if="service" class="card">
        <view class="heading">{{serviceLabels[service.service_type]}} · {{serviceStatus[service.service_internal_status]}}</view>
        <button v-if="!detail && serviceIds.length>1" v-for="(id,index) in serviceIds" :key="id"
          class="secondary" @click="selectService(id)">宠物 {{index+1}} · 查看服务</button>
        <view v-for="part in (service.service_type==='other'?careChecks:parts)" :key="part.key" class="row">
          <picker v-if="service.service_internal_status==='not_started'" :range="part.tags" @change="work.choose(part.key,Number($event.detail.value))">
            {{part.label}}　{{checkLabel(part.key)}}
          </picker>
          <text v-else>{{part.label}}　{{checkLabel(part.key)}}</text>
          <input v-if="service.service_internal_status==='not_started' && checks[part.key]" v-model="checks[part.key].note" maxlength="500" :placeholder="checks[part.key].result==='no_obvious_issue'?'说明（选填）':'检查情况（必填）'"/>
          <text v-else-if="checks[part.key]?.note">{{checks[part.key].note}}</text>
        </view>
        <view v-if="hasFlags">主人决定　{{decision==='continue'?'同意继续':decision==='stop'?'停止':'请选择'}}</view>
        <picker v-if="hasFlags && service.service_internal_status==='not_started'" :range="['同意继续','停止']" @change="decision=Number($event.detail.value)===0?'continue':'stop'">选择主人决定</picker>
        <button v-if="service.service_internal_status==='not_started'" :disabled="serviceBusy" @click="startSelected">开始服务</button>
        <template v-if="service.service_internal_status==='in_progress'">
          <picker :range="['未发现新增异常','有新增异常']" @change="abnormal=Number($event.detail.value)===1">复检　{{abnormal===null?'请选择':abnormal?'有新增异常':'无新增异常'}}</picker>
          <textarea v-if="abnormal" v-model="postNote" maxlength="500" placeholder="新增异常说明"/>
          <textarea v-model="serviceSummary" maxlength="2500" placeholder="服务小结（选填）"/>
          <button :disabled="serviceBusy" @click="completeSelected">完成服务</button>
        </template>
        <view v-if="service.service_internal_status==='completed'">复检　{{abnormal?'有新增异常':'无新增异常'}}　{{postNote}}<view v-if="serviceSummary">{{serviceSummary}}</view></view>
        <input v-if="['not_started','in_progress','completed'].includes(service.service_internal_status)"
          v-model="serviceReason" placeholder="操作原因（选填）" maxlength="255"/>
        <button v-if="service.service_internal_status==='not_started'" class="secondary" :disabled="serviceBusy" @click="serviceEdit('cancel')">取消服务</button>
        <button v-if="service.service_internal_status==='in_progress'" class="secondary" :disabled="serviceBusy" @click="serviceEdit('interrupt')">中止服务</button>
        <template v-if="service.service_internal_status==='completed'">
          <textarea v-model="serviceSummary" maxlength="2500" placeholder="更正普通说明（可清空）"/>
          <button class="secondary" :disabled="serviceBusy" @click="serviceEdit('result')">保存普通说明或补图</button>
          <button v-if="!settlement || settlement.order_id!==service.order_id || settlement.settlement_status==='pending'"
            class="secondary" :disabled="serviceBusy" @click="serviceEdit('reopen')">重新处理</button>
        </template>
        <template v-if="service.service_type!=='other' && ['not_started','in_progress','completed'].includes(service.service_internal_status)
          && (!settlement || settlement.order_id!==service.order_id || settlement.settlement_status==='pending')">
          <button class="secondary" :disabled="serviceBusy" @click="toggleCare">追加护理</button>
          <template v-if="showCare && careFor===service.service_record_id">
            <picker :range="careItems" range-key="service_item_name" @change="selectCare(Number($event.detail.value))">
              护理项目　{{careItems.find(item=>item.service_item_id===careProject)?.service_item_name || '请选择'}}
            </picker>
            <input v-model="carePrice" type="digit" maxlength="20" placeholder="护理项目原价（元）"/>
            <button :disabled="serviceBusy || payBusy" @click="addCare" :loading="serviceBusy">加入原单</button>
          </template>
        </template>
        <button class="secondary" :disabled="payBusy" @click="cashier.open(service.order_id)">查看原单与收款</button>
        <view class="heading">洗护前后照片（选填）</view>
        <view v-for="part in photoParts" :key="part.key" class="row">
          <text>{{part.label}}</text>
          <view v-for="side in stages" :key="side">
            <text>{{side==='before'?'洗前':'洗后'}}　{{photoSlot(part.key,side)}}</text>
            <template v-if="['not_started','in_progress','completed'].includes(service.service_internal_status)">
              <button class="secondary" size="mini" :disabled="serviceBusy" @click="work.choosePhoto(part.key,side)">选图</button>
              <button v-if="photoDrafts[service.service_record_id]?.[part.key+':'+side]" class="secondary" size="mini" :disabled="serviceBusy" @click="work.removePhoto(part.key,side)">移除</button>
            </template>
          </view>
        </view>
      </view>
        <view id="staff-batches" v-if="bill?.order.order_type==='boarding'" class="card">
          <view class="heading">寄养原单 {{bill.order.order_id}} · 分批离店</view>
          <text v-if="!bill.settlements.length">尚未确认离店批次，没有可收款项。</text>
          <button v-for="b in bill.settlements" :key="b.settlement_id" class="secondary" @click="cashier.open(b.order_id,b.settlement_id)">
            批次 {{b.settlement_id}} · {{b.boarding_ids.length}} 只 · {{paymentLabel[b.payment_status]}} · 应收 ¥{{b.final_receivable_amount ?? '待确认'}}
          </button>
          <button v-for="id in bill.boarding_ids" :key="id" class="secondary" @click="openBoardRow(id)">打开寄养记录 {{id}}</button>
        </view>
        <view id="staff-settlement" v-if="bill && settlement" class="card">
          <view class="heading">订单 {{bill.order.order_id}}{{settlement.settlement_scope==='boarding_batch'?' · 本次离店批次 '+settlement.settlement_id:''}}</view>
          <view v-if="settlement.settlement_scope==='boarding_batch'">只处理本批 {{settlement.boarding_ids.length}} 只宠物，不结其他批次。</view>
          <view v-if="settlement.coupon_instance_id && settlement.settlement_status==='pending' && !cExtended">本批已锁券，请先按原单流程核对，不能绕过券锁更改应收。</view>
          <view v-if="settlement.coupon_instance_id && settlement.settlement_status!=='pending'">本批已核销优惠券 {{settlement.coupon_instance_id}}</view>
          <view>应收 ¥{{settlement.final_receivable_amount ?? '待确认'}}　实收 ¥{{settlement.paid_amount}}</view>
          <LocalSupplement v-if="supplementVisible" :work="supplement"/>
          <button v-if="refundReadable" class="secondary" @click="openRefund('order',bill.order.order_id,settlement.settlement_id)">核对本批原路退款</button>
          <view v-if="settlement.order_held_at">挂单时间　{{displayTime(settlement.order_held_at)}}</view>
          <view v-if="settlement.order_hold_released_at">解除时间　{{displayTime(settlement.order_hold_released_at)}}</view>
          <template v-if="settlement.settlement_status==='pending' && (bill.order.order_type!=='product' || dueForPayment)">
            <input type="digit" v-model="newReceivable" placeholder="新的整单或本批应收" maxlength="20"/>
            <input v-model="settlementReason" :placeholder="bill.order.order_type==='product'?'更改应收原因（选填）':'改应收／挂单原因（选填）'" maxlength="255"/>
            <button class="secondary" :disabled="cashierBlocked || couponBlocked || !!settlement.coupon_instance_id" @click="cashier.change('receivable')">保存应收</button>
            <button v-if="bill.order.order_type!=='product' && !settlement.order_on_hold && dueForPayment && settlement.final_receivable_amount!==null"
              class="secondary" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="cashier.change('hold')">挂单</button>
            <template v-if="bill.order.order_type!=='product' && settlement.order_on_hold">
              <picker mode="date" :value="contactDay" @change="contactDay=$event.detail.value">联系日期　{{contactDay || '选填'}}</picker>
              <picker mode="time" :value="contactTime" @change="contactTime=$event.detail.value">联系时间　{{contactTime || '选填'}}</picker>
              <input v-model="contactNote" placeholder="沟通备注（仅本店）" maxlength="500"/>
              <button class="secondary" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="cashier.change('hold-contact')">登记人工联系</button>
              <button class="secondary" :disabled="cashierBlocked || (cExtended && !!settlement.coupon_instance_id) || couponBlocked" @click="cashier.change('release-hold')">解除挂单</button>
            </template>
          </template>
          <view v-if="cExtended && bill.customer_id && dueForPayment && settlement.settlement_status==='pending'" class="row">
            <view class="heading">本批优惠券</view>
            <view v-if="quoted && cQuote">已锁券 {{settlement.coupon_instance_id}} · 锁定至 {{quoteExpiry(cQuote)}}</view>
            <view v-if="couponBlocked" class="notice">锁券凭证不在当前会话或已过期。请刷新原单，不能按未用券结算。</view>
            <button v-if="quoted" class="secondary" :disabled="cashierBlocked" @click="cashier.releaseCoupon()">释放已选券</button>
            <button class="secondary" :disabled="cashierBlocked" @click="cashier.listCoupons()">查看可用优惠券</button>
            <button class="secondary" :disabled="payBusy" @click="cashier.refreshOriginal()">刷新结算原单</button>
            <template v-if="couponOpen">
              <text v-if="couponLoading">正在核对本批适用的券…</text>
              <text v-if="couponError" class="notice">{{couponError}}</text>
              <text v-if="couponLoaded && !candidateCoupons.length && !couponError">当前没有其他可选优惠券。</text>
              <button v-for="c in candidateCoupons" :key="c.coupon_instance_id" class="secondary" :disabled="cashierBlocked || couponBlocked"
                @click="cashier.selectCoupon(c.coupon_instance_id)">选用 {{c.coupon_name}} · {{formatCouponTerms(c.terms)}} · 有效至 {{displayTime(c.valid_until)}}</button>
              <button v-if="couponNext" class="secondary" :disabled="cashierBlocked || couponLoading" @click="cashier.listCoupons(true)">更多可用券</button>
            </template>
          </view>
          <template v-if="settlement.settlement_status==='pending' && dueForPayment && settlement.final_receivable_amount && settlement.final_receivable_amount!=='0.00'">
            <template v-if="cExtended">
              <picker :range="cModeOptions.map(m=>collectionLabels[collectionModes.indexOf(m)])" :value="cModeOptions.indexOf(cMode)" :disabled="cashierBlocked"
                @change="cashier.setMode(cModeOptions[Number($event.detail.value)])">结算方式　{{collectionLabels[collectionModes.indexOf(cMode)]}}</picker>
              <view v-if="cMode!=='single' && bill.customer_id">
                <text v-if="cWallet">当前钱包 ¥{{cWallet.available_balance}}（本金 ¥{{cWallet.principal_balance}} · 赠送 ¥{{cWallet.bonus_balance}}）</text>
                <text v-if="cWalletError" class="notice">{{cWalletError}}</text>
                <button class="secondary" :disabled="cWalletLoading || cashierBlocked" @click="cashier.loadWallet()">{{cWalletLoading?'读取钱包中…':'刷新会员余额'}}</button>
              </view>
              <view v-if="cMode==='wallet'">本次从会员钱包实扣 ¥{{settlement.final_receivable_amount}}，先本金后赠送金，以服务端记账为准。</view>
              <template v-else>
                <view>{{cMode==='combo'?'渠道一实收（元）':'本单实收（元）'}}</view>
                <input type="digit" v-model="receivedAmount" placeholder="填写实收金额" maxlength="20" :disabled="cashierBlocked"/>
                <picker :range="cMode==='combo'&&bill.customer_id?extendedLabels:methodLabels" :value="method<0?0:method" :disabled="cashierBlocked"
                  @change="method=Number($event.detail.value)">实际收款渠道　{{(cMode==='combo'&&bill.customer_id?extendedLabels:methodLabels)[method] || '请选择'}}</picker>
              </template>
              <template v-if="cMode==='combo'">
                <view>渠道二实收（元）</view>
                <input type="digit" v-model="cSecondAmount" placeholder="填写第二渠道实收" maxlength="20" :disabled="cashierBlocked"/>
                <picker :range="bill.customer_id?extendedLabels:methodLabels" :value="cSecondMethod<0?0:cSecondMethod" :disabled="cashierBlocked"
                  @change="cSecondMethod=Number($event.detail.value)">第二收款渠道　{{(bill.customer_id?extendedLabels:methodLabels)[cSecondMethod] || '请选择'}}</picker>
              </template>
            </template>
            <template v-else>
              <view>本单实收（元）</view>
              <input type="digit" v-model="receivedAmount" placeholder="填写本单实收" maxlength="20"/>
              <picker :range="methodLabels" :value="method<0?0:method" @change="method=Number($event.detail.value)">实际收款渠道　{{methodLabels[method] || '请选择'}}</picker>
            </template>
            <template v-if="!cExtended || cMode!=='wallet'">
              <picker mode="date" :value="payDay" :disabled="cashierBlocked" @change="payDay=$event.detail.value">实际线下收款日期　{{payDay}}</picker>
              <picker mode="time" :value="payTime" :disabled="cashierBlocked" @change="payTime=$event.detail.value">实际线下收款时间　{{payTime}}</picker>
            </template>
            <button :disabled="cashierBlocked || couponBlocked" @click="cashier.record()">{{cExtended?'确认结算':'登记已收款'}} ¥{{settlement.final_receivable_amount}}</button>
          </template>
          <template v-else-if="settlement.settlement_status==='pending' && dueForPayment && settlement.final_receivable_amount==='0.00'">
            <view>当前应收为 0 元，尚未结算。</view>
            <textarea v-model="waiverReason" :disabled="cashierBlocked || couponBlocked" placeholder="免单原因（必填）" maxlength="255"/>
            <view v-if="bill.order.order_type==='product'">确认免单即成交，并一次出库。不登记虚假付款。</view>
            <button :disabled="cashierBlocked || !waiverReason.trim() || couponBlocked" @click="cashier.waive()">确认免单</button>
          </template>
          <view v-else-if="settlement.settled_at">{{settlement.settlement_status==='waived'?'已免单':'已结算'}}　{{displayTime(settlement.settled_at)}}</view>
          <view v-else-if="settlement.settlement_status==='pending'">{{bill.order.order_type==='product'?'门店确认预占并核对应收后才可收款或免单':'完成本单业务并确认应收后才可收款或免单'}}</view>
        </view>
        <view v-if="cPending && cExtended" class="card">
          <text>结果尚未确认，请核实订单 {{cPending.orderId}} 的上次操作，不要重新登记。</text>
          <button :disabled="payBusy" @click="cashier.retry()">核实上次结算操作</button>
          <button class="secondary" :disabled="payBusy" @click="cashier.refreshOriginal()">刷新原单状态</button>
        </view>
        <view v-if="cReceipt && cConfirmed" class="card">
          <view>{{cReceipt}}</view>
          <view>订单 {{cConfirmed.order_id}} · 结算 {{cConfirmed.settlement_id}} · 实收 ¥{{cConfirmed.paid_amount}}</view>
          <button class="secondary" :disabled="payBusy" @click="cashier.refreshOriginal()">刷新原单详情</button>
        </view>
        <text v-if="payError" class="notice">{{payError}}</text>
      <OrderAttribution v-if="attributionOrder" :key="perfIdentity+':'+attributionOrder.order.order_id" :api="api" :order="attributionOrder" @fresh="syncAttribution"/>
      <StaffPerformance v-if="staffTab==='me'" surface="me" :key="perfIdentity+':me'" :api="api" @order="openQuickOrder"/>
      <view v-if="staffTab==='me'" class="card">
        <button class="secondary" @click="leaveWorkbench">返回顾客端</button>
        <view class="heading">我的称呼</view>
        <input v-model="newName" :placeholder="context.staff_context.staff_display_name || '填写称呼'" maxlength="64"/>
        <button class="secondary" :disabled="manageBusy" @click="manage.run(manage.rename)">保存我的称呼</button>
        <button class="secondary" @click="signOut">退出登录</button>
      </view>
      <view v-if="staffTab==='me' && context.staff_context.role_key==='merchant_owner'" class="card">
        <view class="heading">老板管理</view>
        <StaffPerformance surface="store" :key="perfIdentity+':store'" :api="api" @order="openQuickOrder"/>
        <button class="secondary" @click="panel=panel==='coupons'?'':'coupons'">优惠券管理</button>
        <OwnerCouponTemplates v-if="panel==='coupons'" :key="context.platform_user_id+':'+context.staff_context.store_id+':'+context.staff_context.staff_id" :api="api" :store="context.staff_context.store_id"/>
        <button class="secondary" @click="ownerMenu('team',manage.loadTeam)">员工管理</button>
        <button class="secondary" @click="ownerMenu('hours',manage.loadHours)">营业与预约设置</button>
        <button class="secondary" @click="ownerMenu('items',manage.loadItems)">服务项目</button>
        <view v-if="panel==='team'">
          <button :disabled="manageBusy" @click="manage.run(manage.createInvite)">邀请员工</button>
          <view v-if="invitation">
            <view>有效至 {{displayTime(invitation.staff_invitation_expires_at)}}，每份邀请限一人使用</view>
            <button id="newpet-recruitment-share" open-type="share">微信分享入职邀请</button>
            <button class="secondary" @click="copyInvite">复制邀请码</button>
          </view>
          <view v-for="row in team" :key="row.staff_id" class="row">
            <view>{{row.staff_display_name}}　{{row.verified_mobile}}　{{row.staff_status==='active'?'在职':'已停用'}}</view>
            <template v-if="row.staff_id!==context.staff_context.staff_id">
              <button class="secondary" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.changeMember(row,row.staff_status==='active'?'disable':'restore'))">{{row.staff_status==='active'?'停用':'恢复'}}</button>
              <button class="secondary" size="mini" :disabled="manageBusy" @click="removeEmployee(row)">移出</button>
            </template>
          </view>
        </view>
        <view v-if="panel==='hours' && hours">
          <view class="heading">营业时间</view>
          <view v-for="(row,index) in hours.store_business_hours" :key="row.weekday+row.local_start">
            {{weekdays[row.weekday-1]}}　{{row.local_start}}–{{row.local_end}}
            <button class="secondary" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.removeWindow(index,false))">移除</button>
          </view>
          <picker :range="weekdays" @change="weekday=Number($event.detail.value)+1">{{weekdays[weekday-1]}}</picker>
          <picker mode="time" :value="from" @change="from=$event.detail.value">开始　{{from}}</picker>
          <picker mode="time" :value="to" @change="to=$event.detail.value">结束　{{to}}</picker>
          <button class="secondary" :disabled="manageBusy" @click="manage.run(manage.addWindow)">添加营业时段</button>
          <view class="heading">临时关闭</view>
          <view v-for="(closure,index) in hours.store_temporary_closures" :key="closure.starts_at">
            {{displayTime(closure.starts_at)}} 至 {{displayTime(closure.ends_at)}}
            <button class="secondary" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.removeWindow(index,true))">移除</button>
          </view>
          <picker mode="date" :value="closedDay" @change="closedDay=$event.detail.value">临休日期　{{closedDay || '请选择'}}</picker>
          <picker mode="time" :value="closedFrom" @change="closedFrom=$event.detail.value">开始　{{closedFrom}}</picker>
          <picker mode="date" :value="closedEndDay || closedDay" @change="closedEndDay=$event.detail.value">结束日期　{{closedEndDay || closedDay || '同一天'}}</picker>
          <picker mode="time" :value="closedTo" @change="closedTo=$event.detail.value">结束　{{closedTo}}</picker>
          <button class="secondary" :disabled="manageBusy" @click="manage.run(manage.addClosure)">添加临休</button>
        </view>
        <view v-if="panel==='items'">
          <view v-for="row in catalog" :key="row.service_item_id" class="row">
            {{row.service_item_name}} · ¥{{row.reference_price}} · {{row.service_item_enabled?'启用':'停用'}}
            <button class="secondary" size="mini" @click="manage.edit(row)">编辑</button>
            <button class="secondary" size="mini" :disabled="manageBusy" @click="manage.run(()=>manage.toggleItem(row))">{{row.service_item_enabled?'停用':'恢复'}}</button>
          </view>
          <view class="heading">{{selectedItem?'修改服务项目':'新增服务项目'}}</view>
          <picker :range="categoryLabels" @change="category=Number($event.detail.value)">{{categoryLabels[category]}}</picker>
          <input v-model="itemName" placeholder="项目名称"/>
          <input v-model="itemPrice" type="digit" placeholder="参考价"/>
          <input v-model="itemDescription" placeholder="服务说明（选填）"/>
          <button :disabled="manageBusy" @click="manage.run(manage.saveItem)">保存项目</button>
          <button v-if="selectedItem" class="secondary" @click="manage.edit(null)">取消编辑</button>
        </view>
      </view>
      <view class="staff-nav">
        <button v-for="tab in staffTabs" :key="tab.id" :class="staffTab===tab.id?'active':'secondary'"
          @click="selectStaffTab(tab.id)">{{tab.label}}</button>
      </view>
    </template>
    <text v-if="manageError" class="notice">{{manageError}}</text>
    <text v-if="serviceError" class="notice">{{ serviceError }}</text>
    <text v-if="error" class="notice">{{ error }}</text>
  </view>
</template>
<script setup lang="ts">
import {ref,watch,computed} from 'vue'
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
const api=miniapp('staff')
const refund=refundWork(api),{target:refundTarget,enabled:refundReadable}=refund
async function openRefund(kind:'order'|'recharge',parent:string,id:string){
  await refund.open(kind,parent,id)
  const t=refund.target.value
  if(t)await focusOpened(true,'staff-refund',()=>refund.target.value===t&&refund.enabled.value)
}
function openRechargeRefund(customer:string,recharge:string){return openRefund('recharge',customer,recharge)}
const walletOpen=ref(false),walletCustomer=ref<{id:string,name:string}|null>(null)
const walletPane=ref<{blocked:()=>boolean}|null>(null)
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
function closeWallet(){if(walletPane.value?.blocked()||walletResume.value)return false;walletOpen.value=false;walletCustomer.value=null;return true}
function openWallet(id?:string,name?:string){if(!closeWallet())return;walletCustomer.value=id?{id,name:name||id}:null;walletOpen.value=true}
const stock=stockWork(api),stockPanel=ref(false)
const productOrders=staffProductOrders(api),productOrderPanel=ref(false)
const business=businessWork(api)
const {view:businessTab,services:businessServices,orders:businessOrders,holds:holdRows,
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
const staffTabs=[{id:'workbench',label:'工作台'},{id:'business',label:'业务'},
  {id:'quick',label:'快捷入口'},{id:'customers',label:'客户'},{id:'me',label:'我的'}] as const
const staffTab=ref<typeof staffTabs[number]['id']>('workbench')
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
  && phase.value==='ready' && staffTab.value==='me' && panel.value==='team'
  && context.value?.staff_context?.role_key==='merchant_owner' && invitation.value
  ? {title:'门店入职邀请',path:'/pages/index/index?invite_token='+encodeURIComponent(invitation.value.invite_token)}
  : {title:'NewPet',path:'/pages/index/index'})
function copyInvite(){if(invitation.value)uni.setClipboardData({data:invitation.value.invite_token})}
function ownerMenu(menu:string,fn:()=>Promise<void>){panel.value=panel.value===menu?'':menu;if(panel.value)manage.run(fn)}
async function removeEmployee(row:S['StaffDirectoryEntry']){
  const actor=context.value?.staff_context,roster=team.value
  if(!actor || !roster.includes(row) || manageBusy.value)return
  if((await uni.showModal({title:'移出店员',content:'该员工将无法使用本店功能，原业务记录保留。'})).confirm
      && phase.value==='ready' && actor===context.value?.staff_context && panel.value==='team'
      && roster===team.value && roster.includes(row))await manage.run(()=>manage.changeMember(row,'remove'))
}
async function openTask(entry:S['WorkflowEntry']){
  if(entry.kind==='appointment')return open(entry.resource_id)
  if(entry.kind==='boarding')return openBoardRow(entry.resource_id)
  if(entry.order_id)await cashier.open(entry.order_id,entry.kind==='settlement'?entry.resource_id:undefined)
}
const cashier=settlementWork(api)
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
const serviceReason=ref(''),showCare=ref(false),careFor=ref(''),careProject=ref(''),carePrice=ref('')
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
  await cashier.open(id)
  return focusOpened(bill.value?.order.order_id===id && !!settlement.value,'staff-settlement',
    ()=>productOrderPanel.value && productOrders.order.value?.order.order_id===id)
}
function closeStock(){stockPanel.value=false;stock.reset()}
function selectStaffTab(tab:typeof staffTabs[number]['id']){
  if(tab!==staffTab.value){
    if(walletOpen.value&&!closeWallet())return
    closeStock();closeProductOrders();closeQuick();detailRequest++;detail.value=null;cashier.reset();work.reset();boardPanel.value=false;boarding.clearSelection()
    staffTab.value=tab
  }
}
function toggleQuick(mode:'temporary'|'member'){
  if(quickMode.value===mode){closeQuick();return}
  closeQuick()
  const member=api.context.value?.staff_context
  if(!member)return
  quickMode.value=mode
}
async function leaveForAppointment(id:string){selectStaffTab('business');await open(id)}
async function openQuickOrder(order:S['StaffOrder']){selectStaffTab('business');await openBusinessOrder(order)}
function orderTime(id:string){
  const row=business.orderFor(id)
  return row?displayTime(row.order.created_at):''
}
function itemLabel(row:S['StaffService']){
  return business.orderFor(row.order_id)?.items.find(item=>item.order_item_id===row.order_item_id)?.item_name || serviceLabels[row.service_type]
}
async function openBusinessOrder(order:S['StaffOrder'],id?:string){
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
  if(detail.value){await work.change(true);return}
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
  if(row && await work.change(false) && work.completedHere(row))await cashier.open(row.order_id)
}
async function serviceEdit(action:'cancel'|'interrupt'|'reopen'|'result'){
  const row=service.value
  if(!row)return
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
    serviceReason.value='';await cashier.open(row.order_id)
    if(businessLoaded.value)await business.load()
  }
}
function clearCare(){
  showCare.value=false;careFor.value='';careProject.value='';carePrice.value='';careItems.value=[]
}
async function toggleCare(){
  const id=service.value?.service_record_id
  if(showCare.value || !id){clearCare();return}
  careFor.value=id;showCare.value=true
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
  const currentSettlement=settlement.value
  const version=currentSettlement?.order_id===row.order_id ? currentSettlement.order_amount_version : row.order_amount_version
  if(await work.edit('care-items',{service_item_id:careProject.value,item_original_unit_price:price,order_amount_version:version})
      && service.value?.service_record_id===row.service_record_id){
    clearCare()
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
  if(!visit)return
  await work.convert(visit)
  const failure=serviceError.value
  if(failure && detail.value?.appointment_id===visit.appointment_id){
    await open(visit.appointment_id)
    if(!serviceIds.value.length)serviceError.value=failure
  }
}
async function selectService(id:string){try{await work.openService(id)}catch(e){error.value=(e as Error).message}}
const {phase,context,message}=api
const appointments=ref<S['StaffAppointmentSummary'][] >([]),detail=ref<S['StaffAppointmentDetail']|null>(null)
const proposalPetNames=ref<Record<string,string>>({})
const appointmentEditable=computed(()=>!!detail.value && ['pending','confirmed','awaiting_customer','awaiting_store'].includes(detail.value.appointment_status))
const canMarkNoShow=computed(()=>!!detail.value?.confirmed_start_at && Date.parse(detail.value.confirmed_start_at)<=Date.now() && !serviceIds.value.length)
function beginReschedule(){
  if(!detail.value)return
  showReschedule.value=!showReschedule.value
  if(showReschedule.value)change.setDates(detail.value)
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
  if(!row || changeBusy.value || busy.value)return
  const current=appointmentScope(row)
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
    error.value='';detail.value=null;proposalPetNames.value={};work.reset();cashier.reset();showReschedule.value=false;changeNote.value=''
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
  if(!current || previous?.staff_id!==current.staff_id || previous?.store_id!==current.store_id)clearPrivate(!!current&&previousUser===context.value?.platform_user_id)
  else if(hadProductPanel && productOrderPanel.value)await productOrders.load()
  else if(stockPanel.value && stockView){
    if(stockView==='intake') {await stock.open(); if(stock.activeId.value)await stock.resume()}
    else if(stockView==='categories')await stock.showCategories()
    else if(stockView==='history')await stock.showHistory()
    else await stock.showProducts()
  }
  if(inviteRoute && phase.value==='ready')inviteToken.value=inviteRoute
  await load()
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
function clearPrivate(keepWalletReceipts=false){couponCustomerId.value='';if(!keepWalletReceipts)walletReceipts.value={};walletOpen.value=false;walletCustomer.value=null;closeStock();closeProductOrders();boarding.reset();inbox.reset();boardPanel.value=false;manage.reset();panel.value='';closeQuick();business.reset();cashier.reset();if(!work.keepPhotoRecovery())work.reset();staffTab.value='workbench';revision++;detailRequest++;appointments.value=[];detail.value=null;proposalPetNames.value={};serviceNames.value={}}
watch(phase,p=>{if(p!=='ready' && p!=='checking')clearPrivate()})
function home(){return uni.reLaunch({url:'/pages/index/index'})}
async function leaveWorkbench(){try{await api.rotate('customer');clearPrivate();await home()}catch(e){error.value=(e as Error).message}}
onUnload(()=>{api.detach();clearPrivate()})
onShow(async()=>{await refresh()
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
.screen { padding-bottom: calc(124rpx + env(safe-area-inset-bottom)); }
.staff-nav {
  position: fixed; z-index: 5; left: 0; right: 0; bottom: 0;
  display: flex; padding: 8rpx 12rpx calc(8rpx + env(safe-area-inset-bottom));
  background: #fff; border-top: 1rpx solid #e2e8e3;
}
.staff-nav button { flex: 1; margin: 0 3rpx; padding: 0 4rpx; font-size: 28rpx; }
</style>
