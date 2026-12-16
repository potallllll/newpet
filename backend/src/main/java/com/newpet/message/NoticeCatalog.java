package com.newpet.message;

import com.newpet.order.ProductScenarios;
import com.newpet.coupon.LocalOrdinaryInvites;
import com.newpet.coupon.InviteCandidateGate;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

import static com.newpet.core.Data.map;

import java.util.*;
import java.util.stream.Collectors;

/** Only known business transitions with an authorized, actual customer fact may be projected. */
@Component
final class NoticeCatalog {
    private final Map<String,Notice> events;

    NoticeCatalog(Environment env) {
        var candidate = new HashMap<>(DEFAULTS);
        if (InviteCandidateGate.enabled(env))
            candidate.put(LocalOrdinaryInvites.EVENT,
                    normal(Source.ORDINARY_INVITE, "已领取优惠券", "请在本店的钱包或消费历史查看。"));
        events=Map.copyOf(candidate);
    }
    Notice notice(String kind){return events.get(kind);}

    record Notice(Source source, String title, String summary, String priority) {
        String summary(Object credited, Object after, Object originalGiftCount) {
            if (source != Source.RECHARGE) return summary;
            long count = ((Number) originalGiftCount).longValue();
            return "本次到账 " + credited + " 元，入账后余额 " + after + " 元"
                    + (count == 0 ? "" : "，赠券 " + count + " 张");
        }
    }
    static final String RECHARGE_CREDIT = "l.principal_delta+l.bonus_delta";
    static final String RECHARGE_AFTER = "l.principal_after+l.bonus_after";
    // Count the original issuance, not available coupons. Removing, redeeming or expiring an
    // instance never erases its source; a later template edit cannot alter this notice either.
    static final String RECHARGE_GIFTS = """
            (SELECT COUNT(*) FROM coupon_instance i WHERE i.store_id=r.store_id
                AND i.source_recharge_id=r.recharge_id AND i.source_wallet_id=r.wallet_account_id
                AND i.customer_id=w.customer_id AND i.coupon_source_type='recharge_gift')
            """;

    enum Source {
        APPOINTMENT("appointment", "appointment_id", "a.appointment_id",
                "appointment a", "a", "a.customer_id", "TRUE", "TRUE"),
        SERVICE("service", "service_record_id", "r.service_record_id",
                """
                service_record r
                JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
                JOIN store_pet p ON p.store_id=r.store_id AND p.store_pet_id=r.store_pet_id AND p.customer_id=o.customer_id
                """, "r", "o.customer_id", "p.owner_platform_user_id=c.platform_user_id AND p.owner_pet_id IS NOT NULL", "TRUE"),
        BOARDING("boarding", "boarding_id", "b.boarding_id",
                """
                boarding_stay b
                JOIN store_pet p ON p.store_id=b.store_id AND p.customer_id=b.customer_id AND p.store_pet_id=b.store_pet_id
                """, "b", "b.customer_id", "p.owner_platform_user_id=c.platform_user_id AND p.owner_pet_id IS NOT NULL", "TRUE"),
        PUBLIC_CARE("boarding", "boarding_id", "b.boarding_id",
                """
                boarding_care_event x
                JOIN boarding_stay b ON b.store_id=x.store_id AND b.boarding_id=x.boarding_id
                JOIN store_pet p ON p.store_id=b.store_id AND p.customer_id=b.customer_id AND p.store_pet_id=b.store_pet_id
                """, "x", "b.customer_id", "p.owner_platform_user_id=c.platform_user_id AND p.owner_pet_id IS NOT NULL",
                "x.boarding_event_visibility='customer_visible'"),
        PRODUCT("order", "order_id", "o.order_id", "consumption_order o", "o", "o.customer_id", "TRUE",
                "o.order_type='product' AND " + ProductScenarios.ALLOWED
                + " AND CAST(o.order_id AS CHAR) = (e.event_payload->>'$.order_id')"),
        WAIVER("order", "order_id", "o.order_id",
                """
                consumption_order o JOIN order_settlement s ON s.store_id=o.store_id AND s.order_id=o.order_id
                """, "o", "o.customer_id", "TRUE",
                """
                s.settlement_status='waived' AND s.final_receivable_amount=0 AND s.settled_at IS NOT NULL
                AND CAST(s.settlement_id AS CHAR) = (e.event_payload->>'$.settlement_id')
                AND NOT EXISTS (SELECT 1 FROM payment_record pay WHERE pay.store_id=s.store_id
                  AND pay.order_id=s.order_id AND pay.settlement_id=s.settlement_id)
                """),
        PAYMENT("order", "order_id", "o.order_id",
                """
                consumption_order o
                JOIN payment_record pay ON pay.store_id=o.store_id AND pay.order_id=o.order_id
                  AND pay.customer_scope_id=o.customer_scope_id AND pay.record_kind='initial_settlement'
                JOIN order_settlement s ON s.store_id=o.store_id AND s.order_id=o.order_id AND s.settlement_id=pay.settlement_id
                """, "o", "o.customer_id", "TRUE",
                """
                s.settlement_status='paid'
                AND CAST(pay.payment_record_id AS CHAR) = (e.event_payload->>'$.payment_record_id')
                AND CAST(s.settlement_id AS CHAR) = (e.event_payload->>'$.settlement_id')
                """),
        RECHARGE(null, "recharge_id", "r.recharge_id",
                """
                wallet_recharge r
                JOIN wallet_account w ON w.store_id=r.store_id AND w.wallet_account_id=r.wallet_account_id
                JOIN wallet_ledger l ON l.store_id=r.store_id AND l.wallet_account_id=r.wallet_account_id
                    AND l.event_kind='recharge' AND l.fact_id=r.recharge_id
                """, "r", "w.customer_id", "TRUE",
                "l.principal_delta=r.recharge_paid_amount AND l.bonus_delta=r.recharge_bonus_amount"),
        ORDINARY_INVITE(null, "coupon_instance_id", "i.coupon_instance_id",
                """
                coupon_instance i
                JOIN invite_code v ON v.store_id=i.store_id AND v.invite_code_id=i.source_invite_code_id
                  AND v.invite_code_content_type='coupon' AND v.coupon_template_id=i.coupon_template_id
                JOIN audit_log aa ON aa.store_id=i.store_id AND aa.object_type='coupon_instance'
                  AND BINARY aa.object_id=BINARY CAST(i.coupon_instance_id AS CHAR) AND aa.actor_type='customer'
                  AND aa.action_key='invite.redeem' AND aa.audit_created_at=i.valid_from
                JOIN idempotency_record rr ON rr.scope_kind='store' AND rr.scope_id=i.store_id
                  AND rr.actor_kind='customer' AND rr.actor_id=aa.actor_id AND rr.action_key=aa.action_key
                  AND rr.record_state='completed' AND rr.result_code='OK' AND rr.result_object_type='audit_log'
                  AND BINARY rr.result_object_id=BINARY CAST(aa.audit_log_id AS CHAR) AND rr.completed_at=i.valid_from
                """, "i", "i.customer_id", "aa.actor_id=c.platform_user_id",
                """
                i.coupon_source_type='invite_code' AND i.entitlement_kind='coupon' AND i.valid_from=e.created_at
                AND JSON_LENGTH(e.event_payload)=1 AND JSON_TYPE(e.event_payload->'$.audit_log_id')='STRING'
                AND BINARY CAST(aa.audit_log_id AS CHAR)=BINARY (e.event_payload->>'$.audit_log_id')
                AND JSON_TYPE(aa.new_state->'$.coupon_instance_id')='STRING'
                AND BINARY (aa.new_state->>'$.coupon_instance_id')=BINARY e.subject_id
                AND e.stable_event_key=CONCAT(e.event_type,':',e.store_id,':',e.subject_id)
                """);

        final String kind, targetKey, target, subjectTable, subjectCol, factFrom, from, boundOwner, entitled, eligible;

        Source(String kind, String targetKey, String target, String facts, String subjectTable,
               String customer, String petOwner, String eligible) {
            this.kind = kind;
            this.targetKey = targetKey;
            this.target = target;
            this.subjectTable = subjectTable;
            this.subjectCol = subjectTable + "." + (subjectTable.equals("x") ? "boarding_event_id" : targetKey);
            this.factFrom = facts + " JOIN store_customer c ON c.store_id=" + subjectTable
                    + ".store_id AND c.customer_id=" + customer + " JOIN store st ON st.store_id=c.store_id";
            this.from = factFrom + " LEFT JOIN platform_user u ON u.platform_user_id=c.platform_user_id";
            this.boundOwner = "st.store_status='active' AND c.binding_state='bound' AND " + petOwner;
            this.entitled = boundOwner + " AND u.account_status='active'";
            this.eligible = eligible;
        }

        // The outbox subject is a string. Compare an exact canonical ID; never coerce a malformed
        // subject, take owner IDs from event JSON, or mix matching IDs from two different stores.
        String relation() {
            return subjectTable + ".store_id=e.store_id AND " + subjectCol + "=CAST(e.subject_id AS UNSIGNED)"
                    + " AND CAST(" + subjectCol + " AS CHAR)=e.subject_id AND " + eligible;
        }

        private String hint(String column) {
            return "(SELECT " + column + " FROM outbox_event e CROSS JOIN " + factFrom
                    + " WHERE e.outbox_event_id=? AND " + relation() + " LIMIT 1)";
        }

        String lockRecipientSql() {
            // Only the outer identity row is locked. The subquery is a lookup hint, not authority.
            return "SELECT CAST(u.platform_user_id AS CHAR) user_id,u.account_status FROM platform_user u"
                    + " WHERE u.platform_user_id=" + hint("c.platform_user_id") + " FOR SHARE OF u";
        }

        String lockWalletCustomerSql() {
            return "SELECT current_customer.customer_id FROM store_customer current_customer"
                    + " WHERE current_customer.customer_id=" + hint("c.customer_id") + " FOR SHARE OF current_customer";
        }

        String factSql() {
            // Lock actual business facts and the binding without reaching a new identity while
            // holding those locks. The projector compares this recipient with the locked identity.
            return "SELECT CAST(IF(" + boundOwner + ",c.platform_user_id,NULL) AS CHAR) recipient,"
                    + "CAST(" + target + " AS CHAR) target_id"
                    + (this == RECHARGE ? "," + RECHARGE_CREDIT + " credited," + RECHARGE_AFTER
                            + " balance_after," + RECHARGE_GIFTS + " original_gift_count" : "")
                    + " FROM outbox_event e CROSS JOIN " + factFrom
                    + " WHERE e.outbox_event_id=? AND " + relation() + " FOR SHARE";
        }

        String visible(boolean lock,String names) {
            return "(e.event_type IN (" + names + ") AND EXISTS (SELECT 1 FROM " + from
                    + " WHERE " + relation() + " AND " + entitled + " AND c.platform_user_id=m.recipient_user_id"
                    + (lock ? " FOR SHARE" : "") + "))";
        }

        Map<String, Object> target(String store, Object id) {
            if (kind == null) return null; // Fact identity is not a frontend destination.
            return map("kind", kind, "store_id", store, targetKey, id);
        }
    }

    static String rechargeValue(String expression) {
        var source = Source.RECHARGE;
        return "CASE WHEN e.event_type='wallet.recharged' THEN (SELECT " + expression
                + " FROM " + source.from + " WHERE " + source.relation()
                + " AND " + source.entitled + " AND c.platform_user_id=m.recipient_user_id) END";
    }

    private static Notice normal(Source s, String t, String summary) {
        return new Notice(s, t, summary, "normal");
    }

    private static Notice important(Source s, String t, String summary) {
        return new Notice(s, t, summary, "important");
    }

    private static final Map<String, Notice> DEFAULTS = Map.ofEntries(
            Map.entry("wallet.recharged", normal(Source.RECHARGE, "充值完成", "")),
            Map.entry("appointment.create", normal(Source.APPOINTMENT, "预约已提交", "门店收到预约，尚待人工确认。")),
            Map.entry("appointment.confirm", normal(Source.APPOINTMENT, "门店已确认预约", "请到预约详情查看到店安排。")),
            Map.entry("appointment.reject", normal(Source.APPOINTMENT, "门店未接受预约", "请到预约详情查看门店回复。")),
            Map.entry("appointment.customer_cancel", normal(Source.APPOINTMENT, "预约已取消", "本次预约已取消，可查看原预约记录。")),
            Map.entry("appointment.staff_cancel", normal(Source.APPOINTMENT, "门店已取消预约", "本次预约已取消，可查看原预约记录。")),
            Map.entry("appointment.mark_no_show", normal(Source.APPOINTMENT, "预约未到店", "门店已记录本次预约未到店。")),
            Map.entry("appointment.propose", important(Source.APPOINTMENT, "预约有修改提议", "请到预约详情查看提议。未接受前不视为已改期。")),
            Map.entry("appointment.decision_accept", important(Source.APPOINTMENT, "预约修改已接受", "新的预约安排请以原预约详情为准。")),
            Map.entry("appointment.decision_reject", normal(Source.APPOINTMENT, "预约修改未获接受", "请到原预约查看本次提议的处理结果。")),
            Map.entry("appointment.decision_withdraw", normal(Source.APPOINTMENT, "预约修改提议已撤回", "请到原预约查看当前安排。")),
            Map.entry("appointment.business_hours_changed", important(Source.APPOINTMENT, "门店营业安排有变", "门店需核对原时段。此提醒不代表预约已取消或改期。")),
            Map.entry("service.start", normal(Source.SERVICE, "宠物服务已开始", "可在本次服务记录查看进度。")),
            Map.entry("service.complete", important(Source.SERVICE, "宠物服务已完成", "本次服务结果已发布，可打开查看。")),
            Map.entry("boarding.checked_in", normal(Source.BOARDING, "宠物已办理入住", "门店已核实实际入住，可在寄养详情查看。")),
            Map.entry("boarding.checked_out", normal(Source.BOARDING, "宠物已办理离店", "该宠物已停止寄养计费。收款状态请以原单为准。")),
            Map.entry("boarding.care", normal(Source.PUBLIC_CARE, "有新的寄养动态", "可在寄养时间轴查看顾客可见的照护更新。")),
            Map.entry("product.request", normal(Source.PRODUCT, "购买需求已提交", "可在原单查看申请明细，此时尚未成交。")),
            Map.entry("product.confirm", important(Source.PRODUCT, "门店已确认商品需求", "请打开原单核对本次明细、保留时间与结算状态。")),
            Map.entry("product.edit", normal(Source.PRODUCT, "门店已调整商品数量", "可在原单核对申请数量及调整后的明细。")),
            Map.entry("product.cancel", normal(Source.PRODUCT, "商品需求已取消", "本次购买需求已取消，可查看原单记录。")),
            Map.entry("product.expire", normal(Source.PRODUCT, "商品保留时间已到", "未结算的商品需求已超时取消，可查看原单记录。")),
            Map.entry("settlement.waived", normal(Source.WAIVER, "已免单，实付0元", "本次结算已确认免单，未产生实际收款。可在原单核对。")),
            Map.entry("payment.initial", normal(Source.PAYMENT, "门店已登记收款", "本批次的实际收款已登记，可在原单核对。")));

    static final String STAFF_APPOINTMENT_TYPE = "staff.appointment.create";
    static final Notice STAFF_APPOINTMENT = normal(Source.APPOINTMENT, "门店收到新预约", "请在工作台处理预约。");

    String eventNames(Source source) {
        return events.entrySet().stream().filter(entry -> source == null || entry.getValue().source() == source)
                .map(entry -> "'" + entry.getKey() + "'").sorted().collect(Collectors.joining(","));
    }

    String visibility(boolean lock) {
        return Arrays.stream(Source.values()).filter(s -> !eventNames(s).isEmpty())
                .map(s -> s.visible(lock,eventNames(s))).collect(Collectors.joining(" OR ", "(", ")"));
    }
}
