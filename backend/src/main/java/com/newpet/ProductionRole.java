package com.newpet;

import com.newpet.auth.SyntheticAuthGuard;
import java.util.Base64;
import java.util.List;
import java.util.Set;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.WebApplicationType;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.core.env.Environment;
import org.springframework.web.context.WebApplicationContext;

enum ProductionRole {
    API("production-api", "false", WebApplicationType.SERVLET, NewPetApplication.class),
    WORKER("production-worker", "true", WebApplicationType.NONE, IntegrationRole.Worker.class);

    private static final List<String> LEGACY_SETTINGS = List.of(
            "NEWPET_CUSTOMER_APPID", "NEWPET_STAFF_APPID",
            "NEWPET_CUSTOMER_APP_SECRET", "NEWPET_STAFF_APP_SECRET");
    private final String name;
    private final String workerEnabled;
    private final WebApplicationType webType;
    private final Class<?> source;

    ProductionRole(String name, String workerEnabled, WebApplicationType webType, Class<?> source) {
        this.name = name;
        this.workerEnabled = workerEnabled;
        this.webType = webType;
        this.source = source;
    }

    static ProductionRole select(String name, String workerEnabled) {
        for (var role : values()) {
            if (role.name.equals(name) && role.workerEnabled.equals(workerEnabled)) return role;
        }
        throw new IllegalStateException("Invalid production role / worker opt-in");
    }

    SpringApplication application() {
        var application = new SpringApplication(source);
        application.setWebApplicationType(webType);
        application.addInitializers(new SyntheticAuthGuard(), context -> verify(application, context));
        return application;
    }

    private void verify(SpringApplication application, ConfigurableApplicationContext context) {
        var env = context.getEnvironment();
        require(List.of(env.getActiveProfiles()).equals(List.of("production"))
                && "production".equals(env.getProperty("newpet.auth.environment"))
                && "false".equals(env.getProperty("newpet.auth.mock-auth-enabled")), "profile / authentication");
        require(name.equals(env.getProperty("newpet.production.role"))
                && workerEnabled.equals(env.getProperty("newpet.production.worker.enabled"))
                && !env.containsProperty("newpet.test.role")
                && !env.containsProperty("newpet.test.worker.enabled")
                && LEGACY_SETTINGS.stream().noneMatch(env::containsProperty)
                && !env.containsProperty("NEWPET_TEST_APPID") && !env.containsProperty("NEWPET_TEST_APP_SECRET")
                && !env.containsProperty("NEWPET_TEST_CUSTOMER_APPID")
                && !env.containsProperty("NEWPET_TEST_STAFF_APPID"), "role overrides");
        require(application.getAllSources().equals(Set.of(source))
                && application.getWebApplicationType() == webType
                && (context instanceof WebApplicationContext) == (this == API), "application source / web mode");
        require("false".equals(env.getProperty("spring.flyway.enabled"))
                && "never".equals(env.getProperty("spring.sql.init.mode")), "external migration required");
        require(RuntimeDependencies.databaseUsesVerifiedTls(env), "private database TLS");
        require(RuntimeDependencies.redisUsesTls(env), "private Redis TLS");
        require(validBase64(env.getProperty("NEWPET_AUTH_KEY", ""), 32)
                && validBase64(env.getProperty("NEWPET_SESSION_EPOCH", ""), 16), "session configuration");
        require(!env.containsProperty("management.server.port"), "separate management port");
        checkForwarded(env,this == API);
        if (this == API) {
            require(privateIpv4(env.getProperty("server.address", "")), "API bind address");
            require("health".equals(env.getProperty("management.endpoints.web.exposure.include"))
                    && "never".equals(env.getProperty("management.endpoint.health.show-details")),
                    "restricted management endpoints");
            require(validApiWechat(env), "one approved application identity and API credential required");
        } else {
            require(List.of("NEWPET_APPID","NEWPET_APP_SECRET").stream().noneMatch(env::containsProperty), "Worker cannot receive API credentials");
        }
    }

    static void checkForwarded(Environment env, boolean api) {
        var strategy = env.getProperty("server.forward-headers-strategy", "none");
        if ("none".equals(strategy)) return;
        require(api && "native".equals(strategy)
                && "127.0.0.1".equals(env.getProperty("server.address"))
                && "127\\.0\\.0\\.1".equals(env.getProperty("server.tomcat.remoteip.internal-proxies"))
                && env.getProperty("server.tomcat.remoteip.trusted-proxies", "").isBlank()
                && "X-Forwarded-For".equals(env.getProperty("server.tomcat.remoteip.remote-ip-header"))
                && "X-Forwarded-Proto".equals(env.getProperty("server.tomcat.remoteip.protocol-header")),
                "only a trusted same-host API reverse proxy may supply forwarding headers");
    }

    private static boolean validApiWechat(Environment env) {
        String app = env.getProperty("NEWPET_APPID", "");
        return app.matches("wx[0-9a-f]{16}") && !blockedIdentity(app)
                && !env.getProperty("NEWPET_APP_SECRET", "").isBlank();
    }

    private static boolean blockedIdentity(String app) {
        try (var input = ProductionRole.class.getResourceAsStream("/wechat/development-appids.json")) {
            if (input == null) return true;
            var registry = new com.fasterxml.jackson.databind.ObjectMapper().readTree(input);
            for (String name : List.of("known_test_appids", "synthetic_appids")) {
                var values = registry.path(name);
                if (!values.isArray() || values.isEmpty()) return true;
                for (var value : values) {
                    if (!value.isTextual() || !value.asText().matches("wx[0-9a-f]{16}") || app.equals(value.asText())) return true;
                }
            }
            return false;
        } catch (java.io.IOException e) { return true; }
    }

    private static boolean privateIpv4(String address) {
        if (!address.matches("(?:0|[1-9][0-9]{0,2})(?:\\.(?:0|[1-9][0-9]{0,2})){3}")) return false;
        String[] parts = address.split("\\.");
        for (String part : parts) {
            if (Integer.parseInt(part) > 255) return false;
        }
        int first = Integer.parseInt(parts[0]);
        int second = Integer.parseInt(parts[1]);
        return "127.0.0.1".equals(address) || first == 10
                || (first == 172 && second >= 16 && second <= 31)
                || (first == 192 && second == 168);
    }

    private static boolean validBase64(String value, int length) {
        try {
            return Base64.getDecoder().decode(value).length == length;
        } catch (IllegalArgumentException invalid) {
            return false;
        }
    }

    private static void require(boolean valid, String field) {
        if (!valid) throw new IllegalStateException("Production startup rejected: " + field);
    }
}
