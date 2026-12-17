package com.newpet.web;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.newpet.appointment.Appointments;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import jakarta.servlet.http.HttpServletRequest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** Deterministic guards for APP-02, independent of the timing of the MySQL booking race. */
@ExtendWith(MockitoExtension.class)
class AppointmentSubmissionLockTest {
    @Mock Sessions sessions;
    @Mock Traffic traffic;
    @Mock Appointments appointments;
    @Mock HttpServletRequest request;
    @InjectMocks K2Controller controller;

    @Test
    void firstBindingDoesNotTakeRepeatableReadGapLocks() throws Exception {
        var endpoint = K2Controller.class.getDeclaredMethod("submit", String.class, JsonNode.class, String.class);
        assertEquals(Isolation.READ_COMMITTED, endpoint.getAnnotation(Transactional.class).isolation());
    }

    @Test
    void sameCustomerIsSerializedBeforeFirstBindingAndStillRateLimited() {
        var customer = new Sessions.Actor("15", "customer", null, null, null, null, null);
        when(request.getHeader("Authorization")).thenReturn("session");
        when(request.getHeader("X-Miniapp-Client")).thenReturn("customer");
        when(request.getAttribute(RequestIdFilter.ATTRIBUTE)).thenReturn("request");
        when(sessions.require("session", "customer", "customer", Sessions.Lock.USER)).thenReturn(customer);
        var body = JsonNodeFactory.instance.objectNode();
        assertEquals(201, controller.submit("910001", body, "booking-key").getStatusCode().value());
        var order = inOrder(sessions, traffic, appointments);
        order.verify(sessions).require("session", "customer", "customer", Sessions.Lock.USER);
        order.verify(traffic).limit("write-customer", "15", 60, 60, false);
        order.verify(appointments).submit(customer, "910001", body, "booking-key", "request");
        order.verifyNoMoreInteractions();
    }
}
