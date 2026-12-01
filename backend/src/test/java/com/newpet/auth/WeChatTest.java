package com.newpet.auth;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Fault;

import org.junit.jupiter.api.Test;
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
}
