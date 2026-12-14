package com.newpet.auth;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Fault;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.http.MediaType;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

class WeChatTest {
    @Test
    void useSelectedCredentialsAndVerifyWatermarkBeforeReturningTheNumber() {
        String app = "wx0000000000000001";
        var env =
                new MockEnvironment()
                        .withProperty("newpet.auth.environment", "integration")
                        .withProperty("NEWPET_TEST_CUSTOMER_APPID", app)
                        .withProperty("NEWPET_CUSTOMER_APP_SECRET", "fixture-secret");
        var builder = RestClient.builder().baseUrl("https://api.weixin.qq.com");
        var upstream = MockRestServiceServer.bindTo(builder).build();
        var provider = new WeChat(env, new ObjectMapper(), builder.build(), null);
        upstream.expect(queryParam("appid", app))
                .andExpect(queryParam("js_code", "fresh-code"))
                .andRespond(
                        withSuccess(
                                "{\"openid\":\"fixture-openid\",\"unionid\":\"issuer-proof\"}",
                                MediaType.TEXT_PLAIN));
        upstream.expect(requestTo("https://api.weixin.qq.com/cgi-bin/stable_token"))
                .andExpect(
                        content()
                                .json(
                                        "{\"grant_type\":\"client_credential\",\"appid\":\""
                                                + app
                                                + "\",\"secret\":\"fixture-secret\"}"))
                .andRespond(
                        withSuccess(
                                "{\"access_token\":\"upstream-token\",\"expires_in\":7200}",
                                MediaType.APPLICATION_JSON));
        String phoneUrl =
                "https://api.weixin.qq.com/wxa/business/getuserphonenumber?access_token=upstream-token";
        String data =
                "{\"phone_info\":{\"watermark\":{\"appid\":\"%s\"},\"countryCode\":\"86\",\"purePhoneNumber\":\"19900000001\"}}";
        upstream.expect(requestTo(phoneUrl))
                .andExpect(content().json("{\"code\":\"phone-proof\"}"))
                .andRespond(withSuccess(data.formatted(app), MediaType.TEXT_PLAIN));
        upstream.expect(requestTo(phoneUrl))
                .andRespond(
                        withSuccess(data.formatted("different-app"), MediaType.APPLICATION_JSON));
        assertEquals(app, provider.app("customer"));
        assertEquals("issuer-proof", provider.exchange("customer", app, "fresh-code").unionid());
        assertEquals("+8619900000001", provider.phone("customer", app, "phone-proof"));
        assertEquals(
                "INVALID_AUTH_PROOF",
                assertThrows(Fault.class, () -> provider.phone("customer", app, "other-code"))
                        .code);
        upstream.verify();
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "{}", "{\"unionid\":null}", "{\"unionid\":\"\"}", "{\"unionid\":\"   \"}",
        "{\"unionid\":7}", "{\"unionid\":false}", "{\"unionid\":[]}", "{\"unionid\":{}}"
    })
    void incompleteOptionalSubjectLeavesNormalLoginAppScoped(String optional) throws Exception {
        var mapper = new ObjectMapper();
        var response = (com.fasterxml.jackson.databind.node.ObjectNode) mapper.readTree(optional);
        response.put("openid", "app-local-subject");
        var env = new MockEnvironment().withProperty("NEWPET_CUSTOMER_APP_SECRET", "mock-only");
        var builder = RestClient.builder().baseUrl("https://provider.invalid");
        var upstream = MockRestServiceServer.bindTo(builder).build();
        upstream.expect(queryParam("js_code", "offline-case"))
                .andRespond(withSuccess(response.toString(), MediaType.APPLICATION_JSON));
        var provider = new WeChat(env, mapper, builder.build(), null);
        var proof = provider.exchange("customer", "local-app-slot", "offline-case");
        assertEquals("app-local-subject", proof.openid());
        assertNull(proof.unionid());
        upstream.verify();
    }

    @Test
    void preservesTheExactOpaqueSubjectAndDoesNotNormalizeIt() throws Exception {
        var mapper = new ObjectMapper();
        var evidence = mapper.createObjectNode().put("openid", "a").put("unionid", "ABC.case-7");
        assertEquals("ABC.case-7", WeChat.Identity.fromEvidence(evidence).unionid());
        evidence.put("unionid", "abc.case-7");
        assertEquals("abc.case-7", WeChat.Identity.fromEvidence(evidence).unionid());
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"openid\":null}", "{\"openid\":\"\"}",
        "{\"openid\":\" \"}", "{\"openid\":1}"})
    void aMissingAppLocalSubjectStillDoesNotAuthenticate(String body) throws Exception {
        var evidence = new ObjectMapper().readTree(body);
        assertEquals("INVALID_AUTH_PROOF", assertThrows(
                Fault.class, () -> WeChat.Identity.fromEvidence(evidence)).code);
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"identity_evidence_version\":null}",
        "{\"identity_evidence_version\":2}", "{\"identity_evidence_version\":\"1\"}"})
    void legacyOrUnknownSealedFormatRetainsOnlyAppLocalSubject(String fields) throws Exception {
        var proof = (com.fasterxml.jackson.databind.node.ObjectNode) new ObjectMapper().readTree(fields);
        proof.put("openid", "app-local-subject").put("unionid", "previously-serialized-text");
        var restored = Authentication.proofInChallenge(proof);
        assertEquals("app-local-subject", restored.openid());
        assertNull(restored.unionid());
    }

    @Test
    void aNewSealedContextPreservesTheValidatedSubject() {
        var proof = new WeChat.Identity("app-local-subject", "opaque-case.A");
        var encoded = new ObjectMapper().valueToTree(Authentication.challengeProof(proof));
        assertEquals(proof, Authentication.proofInChallenge(encoded));
    }
}
