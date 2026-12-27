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
        final MockEnvironment settings = new MockEnvironment().withProperty("newpet.auth.environment","integration")
                .withProperty("NEWPET_TEST_APPID",STAFF).withProperty("NEWPET_TEST_APP_SECRET",OFFLINE);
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
            phone(app,code,newApp,"2025550148");
        }
        void phone(String app, String code, boolean newApp,String number) {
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
                            "\"},\"countryCode\":\"1\",\"purePhoneNumber\":\""+number+"\"}}",
                            MediaType.APPLICATION_JSON));
        }
        void rejectedPhone(String code) {
            mock.expect(requestTo(BASE + "/wxa/business/getuserphonenumber?access_token=stub"))
                    .andExpect(method(HttpMethod.POST))
                    .andExpect(content().json("{\"code\":\""+code+"\"}"))
                    .andRespond(withSuccess("{\"errcode\":40163}", MediaType.APPLICATION_JSON));
        }
    }

    @TestConfiguration(proxyBeanMethods = false)
    static class MockProvider {
        @Bean Transport upstream() { return new Transport(); }
        @Bean @Primary WeChat offlineProvider(Transport t, ObjectMapper mapper) {
            return new WeChat(t.settings, mapper, t.builder.build(), null);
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
        assertEquals("wechat_authenticated", challenge.required("state").asText());
        return api(audience, "/auth/wechat/phone", challenge.required("access_token").asText(),
                Map.of("wx_phone_code", code));
    }
    private void cancel(String limited,String challenge,int status) throws Exception {
        var request=HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+"/api/v1/auth/wechat/rebind/cancel"))
                .header("X-Miniapp-Client","customer").header("Authorization","Bearer "+limited)
                .header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(
                    json.writeValueAsString(Map.of("challenge_token",challenge)))).build();
        var response=client.send(request,HttpResponse.BodyHandlers.ofString());
        assertEquals(status,response.statusCode());
        assertEquals("no-store",response.headers().firstValue("Cache-Control").orElse(""));
        if(status==204)assertEquals("",response.body());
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
        // First create authentic legacy evidence; one enabled issuer at any point.
        db.update("INSERT INTO auth_miniapp_issuer(singleton_id,appid) VALUES(1,?)",STAFF);
        String u="fixture-shared-subject", old="fixture-s-open", current="fixture-c-open";
        upstream.login(STAFF,"old-first",old,null);upstream.phone(STAFF,"old-phone",true);
        upstream.login(STAFF,"old-proof",old,u);
        upstream.login(CUSTOMER,"string-collision",old,null);upstream.phone(CUSTOMER,"collision-phone",true);
        upstream.login(CUSTOMER,"verified-link",current,u);upstream.phone(CUSTOMER,"verified-phone",false);
        upstream.login(CUSTOMER,"changed","fixture-new-c","fixture-other-subject");upstream.phone(CUSTOMER,"changed-phone",false);

        upstream.login(CUSTOMER,"fresh-account","fixture-new-account",null);
        upstream.phone(CUSTOMER,"fresh-phone",false,"2025550159");
        upstream.login(CUSTOMER,"new-wechat","fixture-rebind-account",null);
        upstream.login(CUSTOMER,"sibling","fixture-rebind-account",null);
        upstream.phone(CUSTOMER,"rebind-phone-first",false,"2025550159");
        upstream.phone(CUSTOMER,"rebind-phone-second",false,"2025550159");
        upstream.rejectedPhone("provider-refuses");
        upstream.phone(CUSTOMER,"rebind-phone-third",false,"2025550159");

        var limited=login("customer","old-first");
        assertEquals("wechat_authenticated",limited.required("state").asText());
        String limitedToken=limited.required("access_token").asText();
        assertEquals(0,n("SELECT COUNT(*) FROM platform_user"));
        assertEquals(limited.required("context"),api("customer","/auth/session",limitedToken,null));
        assertEquals(false,limited.required("context").required("phone_bound").asBoolean());
        assertFalse(limited.required("context").has("platform_user_id"));
        api("customer","/stores",limitedToken,null);
        assertEquals("PHONE_BINDING_REQUIRED",api("customer","/customer/pets",limitedToken,null,403).required("code").asText());
        assertEquals("PHONE_BINDING_REQUIRED",api("customer","/auth/session/switch",limitedToken,
                Map.of("target_context","staff"),403).required("code").asText());
        var original=phone("customer",limited,"old-phone");
        assertEquals("SESSION_REVOKED",api("customer","/auth/session",limitedToken,null,401).required("code").asText());
        String uid=original.required("context").required("platform_user_id").asText();
        state(1,0,0);
        var observed=login("customer","old-proof");state(1,1,1);
        db.update("UPDATE auth_miniapp_issuer SET appid=? WHERE singleton_id=1",CUSTOMER);
        upstream.settings.setProperty("NEWPET_TEST_APPID",CUSTOMER);
        for(var oldSession: java.util.List.of(original,observed)){
            var rejected=api("customer","/auth/session",oldSession.required("access_token").asText(),null,401);
            assertEquals("SESSION_REVOKED",rejected.required("code").asText());
        }
        var challenge=login("customer","string-collision");assertEquals("wechat_authenticated",challenge.required("state").asText());
        var conflict=api("customer","/auth/wechat/phone",challenge.required("access_token").asText(),
                Map.of("wx_phone_code","collision-phone"),409);
        assertEquals("ACCOUNT_BINDING_CONFLICT",conflict.required("code").asText());state(1,1,1);
        var linked=phone("customer",login("customer","verified-link"),"verified-phone");
        assertEquals(uid,linked.required("context").required("platform_user_id").asText());
        assertEquals("customer",linked.required("context").required("entry_mode").asText());state(2,1,2);
        assertEquals(1,n("SELECT COUNT(DISTINCT wechat_group_id) FROM auth_wechat_binding_group"));
        assertEquals(2,n("SELECT COUNT(DISTINCT appid) FROM auth_wechat_binding_group"));
        var cutover=login("customer","changed");
        var blocked=api("customer","/auth/wechat/phone",cutover.required("access_token").asText(),
                Map.of("wx_phone_code","changed-phone"),409);
        assertEquals("ACCOUNT_BINDING_CONFLICT",blocked.required("code").asText());state(2,1,2);
        var still=api("customer","/auth/session",linked.required("access_token").asText(),null);
        assertEquals(uid,still.required("platform_user_id").asText());
        assertEquals(0,n("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'"));
        assertEquals(3,revokedSessions);

        var fresh=phone("customer",login("customer","fresh-account"),"fresh-phone");
        String freshId=fresh.required("context").required("platform_user_id").asText();
        var candidate=login("customer","new-wechat");
        String candidateToken=candidate.required("access_token").asText();
        String siblingToken=login("customer","sibling").required("access_token").asText();
        String cancelledChallenge=phone("customer",candidate,"rebind-phone-first").required("challenge_token").asText();
        cancel(siblingToken,cancelledChallenge,204);
        assertEquals(1,n("SELECT COUNT(*) FROM auth_wechat_session WHERE rebind_token_digest IS NOT NULL"));
        cancel(candidateToken,cancelledChallenge,204);
        cancel(candidateToken,cancelledChallenge,204);
        assertEquals(0,n("SELECT COUNT(*) FROM auth_wechat_session WHERE rebind_token_digest IS NOT NULL"));
        assertEquals("INVALID_AUTH_PROOF",api("customer","/auth/wechat/rebind",cancelledChallenge,
                Map.of("confirmed",true),401).required("code").asText());
        String staleChallenge=phone("customer",candidate,"rebind-phone-second").required("challenge_token").asText();
        assertEquals(candidate.required("context"),api("customer","/auth/session",candidateToken,null));
        assertEquals("INVALID_AUTH_PROOF",api("customer","/auth/wechat/phone",candidateToken,
                Map.of("wx_phone_code","provider-refuses"),401).required("code").asText());
        assertEquals(candidate.required("context"),api("customer","/auth/session",candidateToken,null));
        assertEquals("INVALID_AUTH_PROOF",api("customer","/auth/wechat/rebind",staleChallenge,
                Map.of("confirmed",true),401).required("code").asText());
        String challengeToken=phone("customer",candidate,"rebind-phone-third").required("challenge_token").asText();
        cancel(candidateToken,staleChallenge,204);
        var changed=api("customer","/auth/wechat/rebind",challengeToken,Map.of("confirmed",true));
        assertEquals(freshId,changed.required("context").required("platform_user_id").asText());
        assertEquals("INVALID_AUTH_PROOF",api("customer","/auth/wechat/rebind",challengeToken,
                Map.of("confirmed",true),401).required("code").asText());
        for(String oldToken:java.util.List.of(candidateToken,siblingToken,fresh.required("access_token").asText()))
            assertEquals("SESSION_REVOKED",api("customer","/auth/session",oldToken,null,401).required("code").asText());
        cancel(candidateToken,challengeToken,401);
        assertEquals(2,n("SELECT COUNT(*) FROM platform_user"));
        state(3,1,2);
        assertEquals(1,n("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'"));
        assertEquals(6,revokedSessions);upstream.mock.verify();
    }
}
