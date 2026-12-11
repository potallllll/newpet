package com.newpet.coupon;

import com.newpet.core.Data;
import java.time.Instant;
import org.springframework.context.annotation.Conditional;
import org.springframework.stereotype.Component;

/** The real local entry uses the DB UTC clock. Deterministic override exists only in test sources. */
@FunctionalInterface
interface InviteProbeClock { Instant now(); }

@Component
@Conditional(InviteCandidateGate.class)
final class DatabaseInviteProbeClock implements InviteProbeClock {
    private final Data db;
    DatabaseInviteProbeClock(Data db){this.db=db;}
    @Override public Instant now(){return db.now();}
}
