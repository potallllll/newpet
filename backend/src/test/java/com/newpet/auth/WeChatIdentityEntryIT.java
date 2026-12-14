package com.newpet.auth;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.*;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.ApplicationContextInitializer;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.annotation.*;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

/**
 * Optional loopback integration check. The runner supplies a freshly owned, randomly named
 * database and a private Redis. All upstream exchanges terminate in memory; no provider I/O.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {"server.address=127.0.0.1", "newpet.auth.environment=local",
                "newpet.auth.mock-auth-enabled=false"})
@ContextConfiguration(initializers = WeChatIdentityEntryIT.Isolation.class)
@Import(WeChatIdentityEntryIT.MockProvider.class)
class WeChatIdentityEntryIT {
    private static final String CUSTOMER = "wx0000000000000001", STAFF = "wx0000000000000002";
    private static final String BASE = "https://provider.invalid";
    private static final String OFFLINE = "offline-test-only";
    private final ObjectMapper json = new ObjectMapper();
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(
            java.time.Duration.ofSeconds(5)).build();

    public static final class Isolation
            implements ApplicationContextInitializer<ConfigurableApplicationContext> {
        @Override public void initialize(ConfigurableApplicationContext context) {
            var env = context.getEnvironment();
            String nonce = env.getProperty("NEWPET_WX_IDENTITY_IT", "");
            String schema = "wxit_" + nonce;
            if (!nonce.matches("[0-9a-f]{16}") ||
                    !env.getProperty("spring.datasource.url", "").matches(
                        "jdbc:mysql://127\\.0\\.0\\.1:[1-9][0-9]{3,4}/"+schema+
                        "\\?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true") ||
                    !schema.equals(env.getProperty("spring.datasource.username")) ||
                    !"127.0.0.1".equals(env.getProperty("spring.data.redis.host")) ||
                    !env.getProperty("spring.data.redis.port", "").matches("[1-9][0-9]{3,4}")) {
                throw new IllegalStateException("A disposable loopback fixture is required");
            }
        }
    }

    static final class Transport {
        final RestClient.Builder builder = RestClient.builder().baseUrl(BASE);
        final MockRestServiceServer mock = MockRestServiceServer.bindTo(builder).build();
        void login(String app, String code, String open, String union) {
            var data = new ObjectMapper().createObjectNode().put("openid", open);
            if (union != null) data.put("unionid", union);
            mock.expect(requestTo(org.hamcrest.Matchers.startsWith(BASE + "/sns/jscode2session?")))
                    .andExpect(method(HttpMethod.GET)).andExpect(queryParam("appid", app))
                    .andExpect(queryParam("js_code", code))
                    .andRespond(withSuccess(data.toString(), MediaType.APPLICATION_JSON));
        }
        void phone(String app, String code, boolean newApp) {
            if (newApp) {
                mock.expect(requestTo(BASE + "/cgi-bin/stable_token"))
                        .andExpect(method(HttpMethod.POST))
                        .andExpect(content().json("{\"appid\":\""+app+"\"}"))
                        .andRespond(withSuccess("{\"access_token\":\"stub\",\"expires_in\":7200}",
                                MediaType.APPLICATION_JSON));
            }
            mock.expect(requestTo(BASE + "/wxa/business/getuserphonenumber?access_token=stub"))
                    .andExpect(method(HttpMethod.POST))
                    .andExpect(content().json("{\"code\":\""+code+"\"}"))
                    .andRespond(withSuccess("{\"phone_info\":{\"watermark\":{\"appid\":\""+app+
                            "\"},\"countryCode\":\"1\",\"purePhoneNumber\":\"2025550148\"}}",
                            MediaType.APPLICATION_JSON));
        }
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class MockProvider {
        @Bean Transport upstream() { return new Transport(); }
        @Bean @Primary WeChat offlineProvider(Transport t, ObjectMapper mapper) {
            var env = new MockEnvironment()
                    .withProperty("newpet.auth.environment", "integration")
                    .withProperty("NEWPET_TEST_CUSTOMER_APPID", CUSTOMER)
                    .withProperty("NEWPET_TEST_STAFF_APPID", STAFF)
                    .withProperty("NEWPET_CUSTOMER_APP_SECRET", OFFLINE)
                    .withProperty("NEWPET_STAFF_APP_SECRET", OFFLINE);
            return new WeChat(env, mapper, t.builder.build(), null);
        }
    }

    @Autowired Transport upstream;
    @Autowired JdbcTemplate db;
    @LocalServerPort int port;
    int successfulRequests, revokedSessions;

    private JsonNode api(String audience, String path, String token, Map<String,?> body)
            throws Exception {
        return api(audience,path,token,body,200);
    }
    private JsonNode api(String audience, String path, String token, Map<String,?> body, int status)
            throws Exception {
        var req = HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+"/api/v1"+path))
                .timeout(java.time.Duration.ofSeconds(10)).header("X-Miniapp-Client", audience);
        if (token != null) req.header("Authorization", "Bearer "+token);
        if ("/auth/wechat/rebind".equals(path)) req.header("Idempotency-Key","wxit-confirm-01");
        if (body != null) req.header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body)));
        else req.GET();
        var response = client.send(req.build(), HttpResponse.BodyHandlers.ofString());
        assertEquals(status, response.statusCode(), path);
        assertEquals("no-store", response.headers().firstValue("Cache-Control").orElse(""));
        var envelope = json.readTree(response.body());
        assertEquals(response.headers().firstValue("X-Request-Id").orElseThrow(),
                envelope.required("request_id").asText());
        assertFalse(envelope.toString().contains("fixture-shared-subject"));
        assertFalse(envelope.toString().contains("fixture-c-open"));
        assertFalse(envelope.toString().contains("fixture-s-open"));
        if (status == 200) {
            successfulRequests++;
            return envelope.required("data");
        }
        assertFalse(envelope.has("data"));
        if (status == 401 && "SESSION_REVOKED".equals(envelope.path("code").asText())) revokedSessions++;
        return envelope;
    }
    private JsonNode login(String audience, String code) throws Exception {
        return api(audience, "/auth/wechat/exchange", null, Map.of("wx_login_code", code));
    }
    private JsonNode phone(String audience, JsonNode challenge, String code) throws Exception {
        assertEquals("mobile_required", challenge.required("state").asText());
        return api(audience, "/auth/wechat/phone", challenge.required("challenge_token").asText(),
                Map.of("wx_phone_code", code));
    }
    private int n(String sql) { return db.queryForObject(sql, Integer.class); }
    private void state(int bindings, int groups, int links) {
        assertEquals(bindings, n("SELECT COUNT(*) FROM wechat_binding"));
        assertEquals(groups, n("SELECT COUNT(*) FROM auth_wechat_group WHERE group_state='active'"));
        assertEquals(links, n("SELECT COUNT(*) FROM auth_wechat_binding_group"));
        assertEquals(0, n("SELECT COUNT(*) FROM outbox_channel_delivery"));
        assertEquals(0, n("SELECT COUNT(*) FROM in_app_message"));
        assertEquals(0, n("SELECT COUNT(*) FROM outbox_event"));
    }

    @Test void localEvidenceAndVerifiedSameNamespaceGroupingViaPublicEntries() throws Exception {
        state(0,0,0);
        db.update("INSERT INTO auth_wechat_app(appid,app_audience,open_platform_namespace,enabled)"
                +" VALUES(?, 'customer','wxit-namespace',TRUE),(?,'staff','wxit-namespace',TRUE)",
                CUSTOMER,STAFF);
        String u = "fixture-shared-subject", c = "fixture-c-open", s = "fixture-s-open";
        upstream.login(CUSTOMER,"c-first",c,"  ");
        upstream.phone(CUSTOMER,"c-phone",true);
        upstream.login(STAFF,"s-unconfirmed",s,null);
        upstream.phone(STAFF,"s-phone-1",true);
        upstream.login(CUSTOMER,"c-observed",c,u);
        upstream.login(STAFF,"s-observed",s,u);
        upstream.phone(STAFF,"s-phone-2",false);
        upstream.login(CUSTOMER,"c-again",c,null);
        String nextSubject = "fixture-replacement-subject";
        upstream.login(CUSTOMER,"c-changed","fixture-new-c",nextSubject);
        upstream.phone(CUSTOMER,"c-phone-2",false);
        upstream.login(STAFF,"s-changed","fixture-new-s",nextSubject);
        upstream.phone(STAFF,"s-phone-3",false);

        JsonNode first = phone("customer",login("customer","c-first"),"c-phone");
        assertEquals("authenticated", first.required("state").asText());
        String uid = first.required("context").required("platform_user_id").asText();
        state(1,0,0);

        JsonNode incomplete = phone("staff",login("staff","s-unconfirmed"),"s-phone-1");
        assertEquals("rebind_required", incomplete.required("state").asText());
        assertFalse(incomplete.has("access_token"));
        state(1,0,0);

        JsonNode one = login("customer","c-observed");
        assertEquals(uid, one.required("context").required("platform_user_id").asText());
        state(1,1,1);
        JsonNode second = login("staff","s-observed");
        state(1,1,1); // No shortcut: the first binding on this app still awaits phone verification.
        JsonNode two = phone("staff",second,"s-phone-2");
        assertEquals("authenticated", two.required("state").asText());
        assertEquals(uid, two.required("context").required("platform_user_id").asText());
        assertEquals("customer", two.required("context").required("entry_mode").asText());
        state(2,1,2);
        assertEquals(1,n("SELECT COUNT(DISTINCT wechat_group_id) FROM auth_wechat_binding_group"));
        assertEquals(2,n("SELECT COUNT(DISTINCT appid) FROM auth_wechat_binding_group"));
        JsonNode later = login("customer","c-again");
        assertEquals(uid,later.required("context").required("platform_user_id").asText());
        for (var entry : Map.of("customer",one,"staff",two).entrySet()) {
            JsonNode context = api(entry.getKey(),"/auth/session",
                    entry.getValue().required("access_token").asText(),null);
            assertEquals(uid,context.required("platform_user_id").asText());
        }
        state(2,1,2);
        JsonNode change = phone("customer",login("customer","c-changed"),"c-phone-2");
        assertEquals("rebind_required",change.required("state").asText());
        state(2,1,2);
        JsonNode replacement = api("customer","/auth/wechat/rebind",
                change.required("challenge_token").asText(),Map.of("confirmed",true));
        assertEquals("authenticated",replacement.required("state").asText());
        assertEquals(uid,replacement.required("context").required("platform_user_id").asText());
        state(1,1,1);
        assertEquals(1,n("SELECT COUNT(*) FROM auth_wechat_group WHERE group_state='revoked'"));
        assertEquals(1,n("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'"));
        for (var entry : Map.of("customer",one,"staff",two).entrySet()) {
            JsonNode expired = api(entry.getKey(),"/auth/session",
                    entry.getValue().required("access_token").asText(),null,401);
            assertEquals("SESSION_REVOKED",expired.required("code").asText());
        }
        JsonNode newStaff = login("staff","s-changed");
        state(1,1,1); // Explicit confirmation on customer did not silently bind staff.
        JsonNode restored = phone("staff",newStaff,"s-phone-3");
        assertEquals(uid,restored.required("context").required("platform_user_id").asText());
        assertEquals("customer",restored.required("context").required("entry_mode").asText());
        state(2,1,2);
        assertEquals(15,successfulRequests);
        assertEquals(2,revokedSessions);
        upstream.mock.verify();
    }
}
