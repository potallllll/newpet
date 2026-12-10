package com.newpet.web;

import static com.newpet.core.Data.*;
import com.newpet.auth.Sessions;
import com.newpet.core.Fault;
import com.newpet.order.ConsumptionHistory;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class ConsumptionHistoryController {
    private static final Set<String> PARAMETERS = Set.of("order_type", "limit", "cursor");
    private final Sessions sessions;
    private final ConsumptionHistory history;

    ConsumptionHistoryController(Sessions sessions, ConsumptionHistory history) {
        this.sessions = sessions;
        this.history = history;
    }

    @GetMapping("/customer/stores/{store}/consumption-history")
    @Transactional(isolation = Isolation.REPEATABLE_READ, readOnly = true)
    public ResponseEntity<?> list(@PathVariable String store, HttpServletRequest http) {
        // Existing auth/store/link code takes short shared locks. Do not renew a session, bind a
        // customer or perform any other write from a history read.
        var actor = sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),
                http.getHeader("X-Miniapp-Client"), "customer", Sessions.Lock.NO_RENEWAL);
        http.getParameterMap().forEach((k, v) -> {
            if (!PARAMETERS.contains(k) || v.length != 1 || v[0].isBlank()) throw Fault.bad();
        });
        String type = http.getParameter("order_type"), rawLimit = http.getParameter("limit");
        int size = 20;
        if (rawLimit != null) {
            // Preserve existing decimal query compatibility: "05" is the same limit as "5".
            if (!rawLimit.matches("[0-9]{1,2}")) throw Fault.bad();
            size = Integer.parseInt(rawLimit);
            if (size < 1 || size > 50) throw Fault.bad();
        }
        var page = history.list(actor, id(store), type, http.getParameter("cursor"), size);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(map("data", page, "request_id", RequestIdFilter.requestId(http)));
    }
}
