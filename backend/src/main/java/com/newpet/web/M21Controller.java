package com.newpet.web;

import static com.newpet.core.Data.id;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.appointment.AppointmentActions;
import com.newpet.appointment.AppointmentViews;
import com.newpet.auth.Authentication;
import com.newpet.auth.Sessions;
import com.newpet.auth.Sessions.Actor;
import com.newpet.auth.Sessions.Lock;
import com.newpet.auth.StaffMemberships;
import com.newpet.auth.Traffic;
import com.newpet.boarding.*;
import com.newpet.catalog.Directory;
import com.newpet.catalog.StoreCustomers;
import com.newpet.catalog.StoreSettings;
import com.newpet.catalog.Workbench;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.message.Inbox;
import com.newpet.order.OrderViews;
import com.newpet.order.SettlementActions;
import com.newpet.service.QuickServiceOrders;
import com.newpet.service.ServiceActions;

import jakarta.servlet.http.HttpServletRequest;

import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation = Isolation.READ_COMMITTED)
class M21Controller {
    private final HttpServletRequest request;
    private final Authentication auth;
    private final Sessions sessions;
    private final StaffMemberships team;
    private final StoreSettings settings;
    private final Directory directory;
    private final StoreCustomers customers;
    private final Workbench workbench;
    private final AppointmentActions appts;
    private final AppointmentViews appointmentViews;
    private final Pages pages;
    private final Traffic traffic;
    private final QuickServiceOrders quickServices;
    private final ServiceActions serviceActions;
    private final OrderViews orderViews;
    private final SettlementActions settlementActions;
    private final BoardingViews boardings;
    private final BoardingAdmission boardingAdmission;
    private final BoardingCheckout boardingCheckout;
    private final BoardingCare boardingCare;
    private final Inbox inbox;

    M21Controller(
            HttpServletRequest request,
            Authentication auth,
            Sessions sessions,
            StaffMemberships team,
            StoreSettings settings,
            Directory directory,
            StoreCustomers customers,
            Workbench workbench,
            AppointmentActions appts,
            AppointmentViews appointmentViews,
            Pages pages,
            Traffic traffic,
            QuickServiceOrders quickServices,
            ServiceActions serviceActions,
            OrderViews orderViews,
            SettlementActions settlementActions,
            BoardingViews boardings, BoardingAdmission boardingAdmission,
            BoardingCheckout boardingCheckout, BoardingCare boardingCare, Inbox inbox) {
        this.request = request;
        this.auth = auth;
        this.sessions = sessions;
        this.team = team;
        this.settings = settings;
        this.directory = directory;
        this.customers = customers;
        this.workbench = workbench;
        this.appts = appts;
        this.appointmentViews = appointmentViews;
        this.pages = pages;
        this.traffic = traffic;
        this.quickServices = quickServices;
        this.serviceActions = serviceActions;
        this.orderViews = orderViews;
        this.settlementActions = settlementActions;
        this.boardings = boardings;
        this.boardingAdmission = boardingAdmission;
        this.boardingCheckout = boardingCheckout;
        this.boardingCare = boardingCare;
        this.inbox = inbox;
    }

    private String requestId() {
        return RequestIdFilter.requestId(request);
    }

    private String authorization() {
        return request.getHeader(HttpHeaders.AUTHORIZATION);
    }

    private String audience() {
        return request.getHeader("X-Miniapp-Client");
    }

    private ResponseEntity<?> response(int status, Object data) {
        return ResponseEntity.status(status)
                .cacheControl(CacheControl.noStore())
                .body(com.newpet.core.Data.map("data", data, "request_id", requestId()));
    }

    private Actor get(String role) {
        return sessions.require(authorization(), audience(), role);
    }

    private Actor write(String audience, String role, boolean owner, Lock lock) {
        var actor = sessions.require(authorization(), audience(), role, lock);
        if (owner && !"merchant_owner".equals(actor.role()))
            throw new Fault(403, "ACTION_FORBIDDEN");
        traffic.limit("write-" + audience, actor.user(), 60, 60, false);
        return actor;
    }

    private Actor owner() {
        return write("staff", "staff", true, Lock.NONE);
    }

    private Actor ownerRead() {
        var actor = get("staff");
        if (!"merchant_owner".equals(actor.role())) throw new Fault(403, "ACTION_FORBIDDEN");
        return actor;
    }

    private Actor staff() {
        return write("staff", "staff", false, Lock.NONE);
    }

    private Actor customer() {
        return write("customer", "customer", false, Lock.NONE);
    }

    private Actor entry(boolean changing) {
        var actor =
                sessions.require(
                        authorization(), audience(), null, changing ? Lock.USER : Lock.NONE);
        if (!"staff".equals(actor.audience())) throw new Fault(403, "APP_AUDIENCE_MISMATCH");
        traffic.limit("staff-entry", actor.user(), 30, 60, false);
        return actor;
    }

    @PostMapping("/auth/wechat/rebind")
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    ResponseEntity<?> rebind(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(
                200,
                auth.rebind(
                        authorization(),
                        audience(),
                        request.getRemoteAddr(),
                        body,
                        key,
                        requestId()));
    }

    @DeleteMapping("/auth/session")
    ResponseEntity<?> logout() {
        sessions.require(authorization(), audience(), null, Lock.SESSION);
        sessions.logout(authorization());
        return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build();
    }

    @PostMapping("/staff-invitations/preview")
    ResponseEntity<?> preview(@RequestBody JsonNode body) {
        return response(200, team.preview(entry(false), body));
    }

    @PostMapping("/staff-invitations/accept")
    ResponseEntity<?> accept(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, team.accept(entry(true), body, key, requestId()));
    }

    @PostMapping("/owner/store")
    ResponseEntity<?> register(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(201, team.register(entry(true), body, key, requestId()));
    }

    @PostMapping("/owner/staff-invitations")
    ResponseEntity<?> invite(@RequestHeader("Idempotency-Key") String key) {
        return response(201, team.createInvitation(owner(), key, requestId()));
    }

    @GetMapping("/owner/staff")
    ResponseEntity<?> team(
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(200, team.list(ownerRead(), cursor, pages.size(limit)));
    }

    @PostMapping("/owner/staff/{staff}/{change:disable|restore|remove}")
    ResponseEntity<?> member(
            @PathVariable String staff,
            @PathVariable String change,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(200, team.change(owner(), id(staff), change, body, key, requestId()));
    }

    @PatchMapping("/staff/me/display-name")
    ResponseEntity<?> displayName(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(
                200,
                team.ownName(write("staff", "staff", false, Lock.STAFF), body, key, requestId()));
    }

    @PostMapping(value = "/staff/me/display-name", headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> displayNameFromMiniapp(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return displayName(body, key);
    }

    @GetMapping("/stores/{store}/business-hours")
    ResponseEntity<?> publicHours(@PathVariable String store) {
        if (audience() != null && !java.util.Set.of("customer", "staff").contains(audience()))
            throw Fault.bad();
        traffic.limit("public-ip", request.getRemoteAddr(), 120, 60, false);
        return response(200, settings.hours(id(store), true));
    }

    @GetMapping("/owner/business-settings")
    ResponseEntity<?> hours() {
        return response(200, settings.hours(ownerRead().store(), false));
    }

    @PutMapping("/owner/business-settings")
    ResponseEntity<?> changeHours(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(
                200,
                settings.replace(
                        write("staff", "staff", true, Lock.STORE), body, key, requestId()));
    }

    @GetMapping("/staff/service-items")
    ResponseEntity<?> items(
            @RequestParam(required = false) String business_item_category,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(
                200,
                settings.listItems(
                        get("staff").store(), business_item_category, cursor, pages.size(limit)));
    }

    @PostMapping("/owner/service-items")
    ResponseEntity<?> createItem(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(201, settings.saveItem(owner(), null, null, body, key, requestId()));
    }

    @PutMapping("/owner/service-items/{item}")
    ResponseEntity<?> updateItem(
            @PathVariable String item,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(200, settings.saveItem(owner(), id(item), null, body, key, requestId()));
    }

    @PostMapping("/owner/service-items/{item}/{change:disable|restore}")
    ResponseEntity<?> changeItem(
            @PathVariable String item,
            @PathVariable String change,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(
                200,
                settings.saveItem(
                        owner(), id(item), change.equals("restore"), body, key, requestId()));
    }

    @PatchMapping("/customer/pets/{pet}")
    ResponseEntity<?> editPet(
            @PathVariable String pet,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(200, directory.editPet(customer(), id(pet), body, key, requestId()));
    }

    @PostMapping(value = "/customer/pets/{pet}", headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> editPetFromMiniapp(
            @PathVariable String pet,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return editPet(pet, body, key);
    }

    @GetMapping("/staff/customers")
    ResponseEntity<?> customers(
            @RequestParam(required = false) String query,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(
                200, customers.list(get("staff").store(), query, cursor, pages.size(limit)));
    }

    @PostMapping("/staff/customers")
    ResponseEntity<?> createCustomer(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(
                201,
                customers.create(
                        write("staff", "staff", false, Lock.STORE), body, key, requestId()));
    }

    @GetMapping("/staff/customers/{customer}")
    ResponseEntity<?> customerDetail(@PathVariable String customer) {
        return response(200, customers.detail(get("staff").store(), id(customer)));
    }

    @PostMapping("/staff/customers/{customer}/pets")
    ResponseEntity<?> createStorePet(
            @PathVariable String customer,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(201, customers.createPet(staff(), id(customer), body, key, requestId()));
    }

    @GetMapping("/staff/workbench")
    ResponseEntity<?> workbench() {
        return response(200, workbench.read(get("staff").store()));
    }

    @GetMapping("/customer/stores/{store}/appointments")
    ResponseEntity<?> appointments(
            @PathVariable String store,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(
                200,
                appointmentViews.ownList(
                        get("customer").user(), id(store), cursor, pages.size(limit)));
    }

    @PostMapping("/customer/stores/{store}/appointments/{appt}/cancel")
    ResponseEntity<?> customerCancel(
            @PathVariable String store,
            @PathVariable String appt,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(
                200,
                appts.terminate(
                        customer(),
                        id(store),
                        id(appt),
                        "customer_cancel",
                        body,
                        key,
                        requestId()));
    }

    @PostMapping("/staff/appointments/{appt}/{action:cancel|reject|mark-no-show}")
    ResponseEntity<?> staffTerminate(
            @PathVariable String appt,
            @PathVariable String action,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        var actor = staff();
        String operation =
                switch (action) {
                    case "cancel" -> "staff_cancel";
                    case "reject" -> "reject";
                    default -> "mark_no_show";
                };
        return response(
                200,
                appts.terminate(actor, actor.store(), id(appt), operation, body, key, requestId()));
    }

    @PostMapping("/customer/stores/{store}/appointments/{appt}/reschedule-proposals")
    ResponseEntity<?> customerPropose(
            @PathVariable String store,
            @PathVariable String appt,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(
                201, appts.propose(customer(), id(store), id(appt), body, key, requestId()));
    }

    @PostMapping("/staff/appointments/{appt}/reschedule-proposals")
    ResponseEntity<?> staffPropose(
            @PathVariable String appt,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        var actor = staff();
        return response(201, appts.propose(actor, actor.store(), id(appt), body, key, requestId()));
    }

    @PostMapping(
            "/customer/stores/{store}/appointments/{appt}/reschedule-proposals/{proposal}/decide")
    ResponseEntity<?> customerDecide(
            @PathVariable String store,
            @PathVariable String appt,
            @PathVariable String proposal,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(
                200,
                appts.decide(
                        customer(), id(store), id(appt), id(proposal), body, key, requestId()));
    }

    @PostMapping("/staff/appointments/{appt}/reschedule-proposals/{proposal}/decide")
    ResponseEntity<?> staffDecide(
            @PathVariable String appt,
            @PathVariable String proposal,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        var actor = staff();
        return response(
                200,
                appts.decide(actor, actor.store(), id(appt), id(proposal), body, key, requestId()));
    }

    @PostMapping("/staff/appointments/match")
    ResponseEntity<?> match(@RequestBody JsonNode body) {
        return response(200, appts.match(staff(), body));
    }

    @GetMapping("/staff/service-records")
    ResponseEntity<?> staffServices(@RequestParam(required = false) String view,
            @RequestParam(required = false) String service_type,
            @RequestParam(required = false) String payment_status,
            @RequestParam(required = false) String service_internal_status,
            @RequestParam(required = false) String date_from, @RequestParam(required = false) String date_to,
            @RequestParam(required = false) String customer_id, @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(200, serviceActions.list(get("staff"), view, service_type, payment_status,
                service_internal_status, date_from, date_to, customer_id, cursor, pages.size(limit)));
    }

    @PostMapping("/staff/service-orders")
    ResponseEntity<?> quickOrder(@RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(201, quickServices.create(staff(), body, key, requestId()));
    }

    @PostMapping("/staff/service-records/{service}/care-items")
    ResponseEntity<?> addCare(@PathVariable String service, @RequestBody JsonNode body,
                              @RequestHeader("Idempotency-Key") String key) {
        return response(200, serviceActions.addCare(staff(), id(service), body, key, requestId()));
    }

    @PatchMapping("/staff/service-records/{service}/result")
    ResponseEntity<?> editServiceResult(@PathVariable String service, @RequestBody JsonNode body,
                                        @RequestHeader("Idempotency-Key") String key) {
        return response(200, serviceActions.editResult(staff(), id(service), body, key, requestId()));
    }

    @PostMapping(value = "/staff/service-records/{service}/result", headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> editServiceResultViaPost(@PathVariable String service, @RequestBody JsonNode body,
                                               @RequestHeader("Idempotency-Key") String key) {
        return editServiceResult(service, body, key);
    }

    @PostMapping("/staff/service-records/{service}/cancel")
    ResponseEntity<?> cancelService(@PathVariable String service, @RequestBody JsonNode body,
                                   @RequestHeader("Idempotency-Key") String key) {
        return response(200, serviceActions.transition(staff(), id(service), body, key, requestId(),
                ServiceActions.Transition.CANCEL));
    }

    @PostMapping("/staff/service-records/{service}/interrupt")
    ResponseEntity<?> interruptService(@PathVariable String service, @RequestBody JsonNode body,
                                   @RequestHeader("Idempotency-Key") String key) {
        return response(200, serviceActions.transition(staff(), id(service), body, key, requestId(),
                ServiceActions.Transition.INTERRUPT));
    }

    @PostMapping("/staff/service-records/{service}/reopen")
    ResponseEntity<?> reopenService(@PathVariable String service, @RequestBody JsonNode body,
                                   @RequestHeader("Idempotency-Key") String key) {
        return response(200, serviceActions.transition(staff(), id(service), body, key, requestId(),
                ServiceActions.Transition.REOPEN));
    }

    @PostMapping("/customer/stores/{store}/service-records/{service}/viewed")
    ResponseEntity<?> acknowledgeService(@PathVariable String store, @PathVariable String service,
                                         @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, serviceActions.acknowledge(customer(), id(store), id(service), body, key, requestId()));
    }

    @GetMapping("/staff/orders")
    ResponseEntity<?> staffOrders(@RequestParam(required = false) String order_type,
            @RequestParam(required = false) String customer_id, @RequestParam(required = false) String payment_status,
            @RequestParam(required = false) String date_from, @RequestParam(required = false) String date_to,
            @RequestParam(required = false) String order_performance_staff_id,
            @RequestParam(required = false) String cursor, @RequestParam(required = false) Integer limit) {
        return response(200, orderViews.staffList(get("staff"), order_type, customer_id, payment_status,
                date_from, date_to, order_performance_staff_id, cursor, pages.size(limit)));
    }

    @GetMapping("/staff/holds")
    ResponseEntity<?> staffHolds(@RequestParam(required = false) String hold_state,
            @RequestParam(required = false) String order_type, @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(200, orderViews.staffHolds(get("staff"), hold_state, order_type, cursor, pages.size(limit)));
    }

    @PatchMapping("/staff/orders/{order}/settlements/{settlement}/receivable")
    ResponseEntity<?> adjustReceivable(@PathVariable String order, @PathVariable String settlement,
                 @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, settlementActions.mutate(staff(), id(order), id(settlement), body, key, requestId(),
                SettlementActions.Action.ADJUST));
    }

    @PostMapping(value = "/staff/orders/{order}/settlements/{settlement}/receivable",
            headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> adjustReceivableViaPost(@PathVariable String order, @PathVariable String settlement,
                 @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return adjustReceivable(order, settlement, body, key);
    }

    @PostMapping("/staff/orders/{order}/settlements/{settlement}/hold")
    ResponseEntity<?> holdSettlement(@PathVariable String order, @PathVariable String settlement,
                 @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, settlementActions.mutate(staff(), id(order), id(settlement), body, key, requestId(),
                SettlementActions.Action.HOLD));
    }

    @PostMapping("/staff/orders/{order}/settlements/{settlement}/release-hold")
    ResponseEntity<?> releaseHold(@PathVariable String order, @PathVariable String settlement,
                 @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, settlementActions.mutate(staff(), id(order), id(settlement), body, key, requestId(),
                SettlementActions.Action.RELEASE));
    }

    @PostMapping("/staff/orders/{order}/settlements/{settlement}/hold-contact")
    ResponseEntity<?> recordContact(@PathVariable String order, @PathVariable String settlement,
                 @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, settlementActions.mutate(staff(), id(order), id(settlement), body, key, requestId(),
                SettlementActions.Action.CONTACT));
    }


    @GetMapping("/staff/boardings")
    ResponseEntity<?> staffBoardings(@RequestParam(required = false) String view,
            @RequestParam(required = false) String cursor, @RequestParam(required = false) Integer limit) {
        return response(200, boardings.list(get("staff").store(), null, view, cursor, pages.size(limit)));
    }

    @GetMapping("/staff/boardings/{boarding}")
    ResponseEntity<?> staffBoarding(@PathVariable String boarding) {
        return response(200, boardings.detail(get("staff").store(), id(boarding), null));
    }

    @PostMapping("/staff/boarding-orders")
    ResponseEntity<?> createBoarding(@RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(201, boardingAdmission.create(staff(), body, key, requestId()));
    }

    @PatchMapping("/staff/boardings/{boarding}/daily-rate")
    ResponseEntity<?> boardingRate(@PathVariable String boarding, @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(200, boardingCheckout.rate(staff(), id(boarding), body, key, requestId()));
    }

    @PostMapping(value = "/staff/boardings/{boarding}/daily-rate", headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> boardingRateViaPost(@PathVariable String boarding, @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return boardingRate(boarding, body, key);
    }

    @PostMapping("/staff/boardings/{boarding}/care-events")
    ResponseEntity<?> recordBoardingCare(@PathVariable String boarding, @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(201, boardingCare.save(staff(), id(boarding), null, body, key, requestId()));
    }

    @PutMapping("/staff/boardings/{boarding}/care-events/{event}")
    ResponseEntity<?> editBoardingCare(@PathVariable String boarding, @PathVariable String event,
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, boardingCare.save(staff(), id(boarding), id(event), body, key, requestId()));
    }

    @PostMapping("/staff/orders/{order}/boarding-checkouts")
    ResponseEntity<?> confirmBoardingCheckout(@PathVariable String order, @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return response(201, boardingCheckout.confirm(staff(), id(order), null, body, key, requestId()));
    }

    @PatchMapping("/staff/orders/{order}/settlements/{settlement}/boarding-times")
    ResponseEntity<?> correctBoardingTimes(@PathVariable String order, @PathVariable String settlement,
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return response(200, boardingCheckout.confirm(staff(), id(order), id(settlement), body, key, requestId()));
    }

    @PostMapping(value = "/staff/orders/{order}/settlements/{settlement}/boarding-times",
            headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> correctBoardingTimesViaPost(@PathVariable String order, @PathVariable String settlement,
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return correctBoardingTimes(order, settlement, body, key);
    }

    @GetMapping("/customer/stores/{store}/boardings")
    ResponseEntity<?> ownBoardings(@PathVariable String store, @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return response(200, boardings.list(id(store), get("customer").user(), null, cursor, pages.size(limit)));
    }

    @GetMapping("/customer/stores/{store}/boardings/{boarding}")
    ResponseEntity<?> ownBoarding(@PathVariable String store, @PathVariable String boarding) {
        return response(200, boardings.detail(id(store), id(boarding), get("customer").user()));
    }



    @GetMapping("/messages")
    ResponseEntity<?> messages(@RequestParam(required = false) String store_id,
            @RequestParam(required = false) Boolean unread_only,
            @RequestParam(required = false) String message_priority,
            @RequestParam(required = false) String cursor, @RequestParam(required = false) Integer limit) {
        return response(200, inbox.list(get(null), store_id, unread_only, message_priority, cursor, pages.size(limit)));
    }

    @PostMapping("/messages/{message}/read")
    ResponseEntity<?> readMessage(@PathVariable String message, @RequestParam(required = false) String store_id,
            @RequestHeader("Idempotency-Key") String key) {
        var actor = get(null);
        traffic.limit("write-" + actor.audience(), actor.user(), 60, 60, false);
        return response(200, inbox.read(actor, store_id, id(message), key, requestId()));
    }
}
