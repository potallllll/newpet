package com.newpet.message;

import static com.newpet.core.Data.map;

import com.newpet.core.Data;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
class MessageProjection {
    private record Notice(String kind, String title, String summary, boolean important, boolean staffCopy) {}
    private static final Map<String, Notice> NOTICES = Map.ofEntries(
            Map.entry("appointment.create", new Notice("appointment", "预约已提交", "请等待门店确认。", false, true)),
            Map.entry("appointment.confirm", new Notice("appointment", "门店已确认预约", "请查看原预约时间。", true, false)),
            Map.entry("appointment.propose", new Notice("appointment", "预约时间有变更建议", "请到原预约查看并回应。", true, true)),
            Map.entry("appointment.decision_accept", new Notice("appointment", "预约改期已确认", "请查看原预约时间。", true, true)),
            Map.entry("appointment.decision_reject", new Notice("appointment", "预约改期未接受", "请查看原预约的当前安排。", true, true)),
            Map.entry("appointment.decision_withdraw", new Notice("appointment", "预约改期建议已撤回", "请查看原预约的当前安排。", false, false)),
            Map.entry("appointment.reject", new Notice("appointment", "门店未接受预约", "请查看原预约。", true, false)),
            Map.entry("appointment.cancel", new Notice("appointment", "预约已取消", "请查看原预约。", true, true)),
            Map.entry("appointment.mark_no_show", new Notice("appointment", "预约已结束", "请查看原预约状态。", false, false)),
            Map.entry("appointment.expire", new Notice("appointment", "预约已过期", "请查看原预约状态。", false, false)),
            Map.entry("appointment.business_hours_changed", new Notice("appointment", "门店营业安排有变动", "请查看受影响的原预约。", true, true)),
            Map.entry("service.start", new Notice("service", "服务已开始", "可查看本次服务进度。", false, false)),
            Map.entry("service.complete", new Notice("service", "服务已完成", "请查看本次服务结果。", true, false)),
            Map.entry("boarding.check_in", new Notice("boarding", "宠物已入住", "可查看本次寄养。", false, false)),
            Map.entry("boarding.check_out", new Notice("boarding", "宠物已离店", "请查看寄养和原单结算状态。", true, false)),
            Map.entry("boarding.care", new Notice("boarding", "寄养动态已更新", "请查看本人寄养时间轴。", false, false)),
            Map.entry("payment.initial", new Notice("order", "门店已登记收款", "请查看原单和收款记录。", true, false)));

    static final Set<String> KNOWN;
    static {
        var events = new TreeSet<>(NOTICES.keySet());
        events.add("appointment.convert");
        KNOWN = Collections.unmodifiableSet(events);
    }

    private final Data db;
    MessageProjection(Data db) { this.db = db; }

    // False means there is still an unbound customer who can be resolved after a safe binding.
    boolean project(Map<String, Object> event) {
        String type = event.get("event_type").toString();
        Notice notice = NOTICES.get(type);
        if (notice == null || event.get("store_id") == null) return true;
        String store = event.get("store_id").toString(), subject = event.get("subject_id").toString();
        var audience = switch (notice.kind()) {
            case "appointment" -> db.rows("""
SELECT customer_id FROM appointment WHERE store_id=? AND appointment_id=?
""", store, subject);
            case "service" -> db.rows("""
SELECT o.customer_id FROM service_record r JOIN consumption_order o
  ON o.store_id=r.store_id AND o.order_id=r.order_id
WHERE r.store_id=? AND r.service_record_id=?
""", store, subject);
            case "boarding" -> type.equals("boarding.care") ? db.rows("""
SELECT b.customer_id,CAST(e.boarding_id AS CHAR) boarding_id
FROM boarding_care_event e JOIN boarding_stay b ON b.store_id=e.store_id AND b.boarding_id=e.boarding_id
WHERE e.store_id=? AND e.boarding_event_id=? AND e.boarding_event_visibility='customer_visible' FOR SHARE OF e
""", store, subject) : db.rows("""
SELECT customer_id,CAST(boarding_id AS CHAR) boarding_id FROM boarding_stay WHERE store_id=? AND boarding_id=?
""", store, subject);
            default -> db.rows("SELECT customer_id FROM consumption_order WHERE store_id=? AND order_id=?", store, subject);
        };
        if (audience.isEmpty()) return true;
        var resource = audience.getFirst();
        Object customer = resource.get("customer_id");
        String field = switch (notice.kind()) {
            case "appointment" -> "appointment_id";
            case "service" -> "service_record_id";
            case "boarding" -> "boarding_id";
            default -> "order_id";
        };
        var target = map("kind", notice.kind(), "store_id", store, field,
                resource.getOrDefault("boarding_id", subject));
        boolean abnormal = type.equals("boarding.care") && db.decode(event.get("event_payload")).path("important").asBoolean();
        if (notice.staffCopy()) {
            String title = type.equals("appointment.create") ? "门店收到新预约" : notice.title();
            String summary = type.equals("appointment.create") ? "请在工作台处理预约。" : notice.summary();
            for (var staff : db.rows("""
SELECT platform_user_id FROM staff WHERE store_id=? AND staff_status='active' ORDER BY staff_id
""", store))
                insert(event, store, staff.get("platform_user_id"), "staff."+type, "staff", null, title, summary,
                        notice.important(), target);
        }
        if (customer == null) return true;
        var bindings = db.rows("""
SELECT platform_user_id,binding_state FROM store_customer WHERE store_id=? AND customer_id=? FOR SHARE
""", store, customer);
        if (bindings.isEmpty()) return true;
        var binding = bindings.getFirst();
        if (!"bound".equals(binding.get("binding_state")) || binding.get("platform_user_id") == null) return false;
        insert(event, store, binding.get("platform_user_id"), type, "customer", customer,
                abnormal ? "寄养情况有更新" : notice.title(), notice.summary(), notice.important() || abnormal, target);
        return true;
    }

    private void insert(Map<String, Object> event, String store, Object user, String type, String channel, Object customer,
                        String title, String summary, boolean important, Map<String, Object> target) {
        db.write("""
INSERT INTO in_app_message(outbox_event_id,store_id,recipient_user_id,message_type,message_priority,visible_payload,created_at)
VALUES(?,?,?,?,?,?,UTC_TIMESTAMP(3))
ON DUPLICATE KEY UPDATE message_id=message_id
""", event.get("id"), store, user, type, important ? "important" : "normal",
                db.encode(map("audience", channel, "customer_id", customer, "message_title", title,
                        "message_summary", summary, "jump_target", target)));
    }
}
