package com.newpet.auth;

import static com.newpet.core.Data.map;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

class RestrictedSessionsTest {
    private final Secrets secrets=new Secrets(new MockEnvironment().withProperty("newpet.auth.mock-auth-enabled","true"));

    @Test void intrinsicContextNeverClaimsAPlatformUser() {
        assertEquals(Map.of("state","wechat_authenticated","phone_bound",false),RestrictedSessions.context());
    }

    @Test void cancellationHasBothCredentialPredicatesAndNoPrivilegeWrite() {
        String token=secrets.token(), challenge=secrets.token();
        byte[] digest=Secrets.digest(token);
        var calls=new AtomicInteger();
        var db=mock(Data.class, invocation -> {
            var sql=invocation.<String>getArgument(0);
            if(invocation.getMethod().getName().equals("rows")) {
                if(sql.contains("SELECT app.appid"))return List.of(map("appid","app"));
                assertTrue(sql.contains("s.session_epoch=?"));
                assertTrue(sql.contains("s.revoked_at IS NULL"));
                assertTrue(sql.contains("UTC_TIMESTAMP(3)<LEAST(s.idle_expires_at,s.hard_expires_at)"));
                assertTrue(sql.contains("JOIN auth_miniapp_issuer"));
                assertTrue(sql.contains("AND\ns.token_digest=?"));
                assertArrayEquals(digest,invocation.<byte[]>getArgument(2));
                return List.of(map("token_digest",digest,"appid","app"));
            }
            assertEquals("write",invocation.getMethod().getName());
            assertTrue(sql.startsWith("UPDATE auth_wechat_session SET rebind_token_digest=NULL"));
            assertTrue(sql.endsWith("WHERE token_digest=? AND rebind_token_digest=?"));
            assertArrayEquals(digest,invocation.<byte[]>getArgument(1));
            assertArrayEquals(Secrets.digest(challenge),invocation.<byte[]>getArgument(2));
            calls.incrementAndGet();
            return 0; // Missing, superseded, or already cancelled challenges are indistinguishable.
        });
        var restricted=new RestrictedSessions(db,secrets);
        restricted.cancelRebind(token,"customer",challenge);
        restricted.cancelRebind(token,"customer",challenge);
        assertEquals(2,calls.get());
    }

    @Test void unavailableRestrictedCredentialCannotCancelAnyProof() {
        var db=mock(Data.class);
        when(db.rows(anyString(), any(), any())).thenReturn(List.of());
        var restricted=new RestrictedSessions(db,secrets);
        assertEquals("SESSION_REVOKED",assertThrows(Fault.class,
            () -> restricted.cancelRebind(secrets.token(),"customer",secrets.token())).code);
        verify(db,never()).write(anyString(),any(),any());
    }
}
