package com.newpet.auth;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Fault;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.core.env.Environment;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.*;

import java.time.*;
import java.util.*;

@Component
class WeChat {
    record Identity(String openid, String unionid) {
        /** The optional cross-app subject is opaque. Absent or unusable proof cannot group accounts. */
        static Identity fromEvidence(JsonNode evidence) {
            String open = evidence.path("openid").textValue();
            if (open == null || open.isBlank()) throw Fault.invalidProof();
            String union = evidence.path("unionid").textValue();
            return new Identity(open, union == null || union.isBlank() ? null : union);
        }
    }

    record Access(String token, Instant expires) {}

    private final Map<String, Access> access = new HashMap<>();
    private final Environment env;
    private final RestClient api;
    private final ObjectMapper json;
    private final LocalSyntheticAuthentication fixtures;

    @org.springframework.beans.factory.annotation.Autowired
    WeChat(
            Environment env,
            ObjectMapper json,
            RestClient.Builder client,
            ObjectProvider<LocalSyntheticAuthentication> local) {
        this(env, json, configured(client), local.getIfAvailable());
    }

    private static RestClient configured(RestClient.Builder client) {
        var factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(3000);
        factory.setReadTimeout(5000);
        return client.baseUrl("https://api.weixin.qq.com").requestFactory(factory).build();
    }

    WeChat(
            Environment env,
            ObjectMapper json,
            RestClient api,
            LocalSyntheticAuthentication fixtures) {
        this.env = env;
        this.json = json;
        this.api = api;
        this.fixtures = fixtures;
    }

    boolean local() {
        return fixtures != null;
    }

    String app(String audience) {
        if (!Set.of("customer", "staff").contains(audience)) throw Fault.bad();
        String prefix =
                "integration".equals(env.getProperty("newpet.auth.environment"))
                        ? "NEWPET_TEST_"
                        : "NEWPET_";
        String configured = env.getProperty(prefix + audience.toUpperCase(Locale.ROOT) + "_APPID");
        if (local()) return "YOUR_" + audience.toUpperCase(Locale.ROOT) + "_APPID";
        if (configured == null || !configured.matches("wx[0-9a-fA-F]{16}"))
            throw Fault.unavailable();
        return configured;
    }

    private String secret(String audience) {
        String val = env.getProperty("NEWPET_" + audience.toUpperCase(Locale.ROOT) + "_APP_SECRET");
        if (val == null || val.isBlank()) throw Fault.unavailable();
        return val;
    }

    private JsonNode checked(String body) {
        if (body == null) throw Fault.unavailable();
        JsonNode response;
        try {
            response = json.readTree(body);
        } catch (JsonProcessingException e) {
            throw Fault.unavailable();
        }
        if (response == null || !response.isObject()) throw Fault.unavailable();
        int error = response.path("errcode").asInt(0);
        if (error == 40029 || error == 40163) throw Fault.invalidProof();
        if (error != 0) throw Fault.unavailable();
        return response;
    }

    Identity exchange(String audience, String app, String code) {
        if (local()) {
            return new Identity(
                    fixtures.exchange(audience, app, code).orElseThrow(Fault::invalidProof), null);
        }
        try {
            var result =
                    checked(
                            api.get()
                                    .uri(
                                            b ->
                                                    b.path("/sns/jscode2session")
                                                            .queryParam("appid", app)
                                                            .queryParam("secret", secret(audience))
                                                            .queryParam("js_code", "{code}")
                                                            .queryParam(
                                                                    "grant_type",
                                                                    "authorization_code")
                                                            .build(code))
                                    .retrieve()
                                    .body(String.class));
            return Identity.fromEvidence(result);
        } catch (RestClientException e) {
            throw Fault.unavailable();
        }
    }

    private synchronized String accessToken(String audience, String app) {
        var cached = access.get(app);
        if (cached != null && Instant.now().isBefore(cached.expires())) return cached.token();
        var result =
                checked(
                        api.post()
                                .uri("/cgi-bin/stable_token")
                                .body(
                                        Map.of(
                                                "grant_type",
                                                "client_credential",
                                                "appid",
                                                app,
                                                "secret",
                                                secret(audience)))
                                .retrieve()
                                .body(String.class));
        String token = result.path("access_token").asText("");
        if (token.isBlank()) throw Fault.unavailable();
        access.put(
                app,
                new Access(
                        token,
                        Instant.now()
                                .plusSeconds(
                                        Math.max(0, result.path("expires_in").asInt() - 120))));
        return token;
    }

    String phone(String audience, String app, String code) {
        if (local()) {
            return fixtures.verifyPhone(code).orElseThrow(Fault::invalidProof);
        }
        try {
            var result =
                    checked(
                                    api.post()
                                            .uri(
                                                    b ->
                                                            b.path(
                                                                            "/wxa/business/getuserphonenumber")
                                                                    .queryParam(
                                                                            "access_token",
                                                                            "{token}")
                                                                    .build(
                                                                            accessToken(
                                                                                    audience, app)))
                                            .body(Map.of("code", code))
                                            .retrieve()
                                            .body(String.class))
                            .path("phone_info");
            if (!app.equals(result.path("watermark").path("appid").asText("")))
                throw Fault.invalidProof();
            String number =
                    "+"
                            + result.path("countryCode").asText("")
                            + result.path("purePhoneNumber").asText("");
            if (!number.matches("\\+[1-9][0-9]{6,14}")) throw Fault.invalidProof();
            return number;
        } catch (RestClientException e) {
            throw Fault.unavailable();
        }
    }
}
