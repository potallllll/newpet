package com.newpet;

import java.util.List;
import java.util.Objects;
import java.util.Set;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.AutoConfigurationExcludeFilter;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.context.TypeExcludeFilter;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.annotation.ComponentScan;
import org.springframework.context.annotation.FilterType;
import org.springframework.core.env.Environment;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.web.context.WebApplicationContext;

/** Selection precedes context creation; validation uses the final, resolved startup configuration. */
enum IntegrationRole {
    STANDALONE(null, null),
    API("integration-api", "false"),
    WORKER("integration-worker", "true");

    private final String role;
    private final String enabled;

    IntegrationRole(String role, String enabled) {
        this.role = role;
        this.enabled = enabled;
    }

    static IntegrationRole select(String role, String workerEnabled) {
        for (var candidate : values()) {
            if (Objects.equals(role, candidate.role) && Objects.equals(workerEnabled, candidate.enabled))
                return candidate;
        }
        throw new IllegalStateException("Invalid integration role / worker opt-in");
    }

    Class<?> source() {
        return this == WORKER ? Worker.class : NewPetApplication.class;
    }

    void verify(SpringApplication application, ConfigurableApplicationContext context) {
        var env = context.getEnvironment();
        var profiles = List.of(env.getActiveProfiles());
        boolean integration = "integration".equals(env.getProperty("newpet.auth.environment"));
        require(Objects.equals(role, env.getProperty("newpet.test.role"))
                && Objects.equals(enabled, env.getProperty("newpet.test.worker.enabled")), "role overrides");
        require(!env.containsProperty("newpet.production.role")
                && !env.containsProperty("newpet.production.worker.enabled")
                && !"production".equalsIgnoreCase(env.getProperty("newpet.auth.environment"))
                && (!env.matchesProfiles("prod", "production")
                    || profiles.contains("local") && "local".equals(env.getProperty("newpet.auth.environment"))),
                "explicit production process required");

        if (this == STANDALONE) {
            // The local C2 guard regression deliberately varies auth environment with mock off.
            require(!env.matchesProfiles("integration", "integration-api", "integration-worker")
                    && (!integration || profiles.equals(List.of("local"))), "missing integration role");
            return;
        }

        require(profiles.equals(List.of("integration")) && integration
                && "false".equals(env.getProperty("newpet.auth.mock-auth-enabled")), "profile / authentication");
        var expectedWebType = this == API ? WebApplicationType.SERVLET : WebApplicationType.NONE;
        require(application.getAllSources().equals(Set.of(source()))
                && application.getWebApplicationType() == expectedWebType
                && (context instanceof WebApplicationContext) == (this == API), "application source / web mode");
        require("false".equals(env.getProperty("spring.flyway.enabled"))
                && "never".equals(env.getProperty("spring.sql.init.mode")), "external migration required");
        require(List.of("NEWPET_CUSTOMER_APPID","NEWPET_STAFF_APPID","NEWPET_CUSTOMER_APP_SECRET","NEWPET_STAFF_APP_SECRET",
                "NEWPET_TEST_CUSTOMER_APPID","NEWPET_TEST_STAFF_APPID","NEWPET_APPID","NEWPET_APP_SECRET")
                .stream().noneMatch(env::containsProperty), "ambiguous or production credentials");
        require(this == API ? env.getProperty("NEWPET_TEST_APPID","").matches("wx[0-9a-f]{16}")
                && !env.getProperty("NEWPET_TEST_APP_SECRET","").isBlank()
                : !env.containsProperty("NEWPET_TEST_APPID") && !env.containsProperty("NEWPET_TEST_APP_SECRET"), "test credentials");
        require(this != API || "127.0.0.1".equals(env.getProperty("server.address")), "API loopback binding");
        require(!env.getProperty("NEWPET_AUTH_KEY", "").isBlank()
                && !env.getProperty("NEWPET_SESSION_EPOCH", "").isBlank(), "session configuration");
        require(RuntimeDependencies.databaseUsesVerifiedTls(env), "isolated database");
        require(RuntimeDependencies.redisUsesTls(env), "isolated Redis");
    }

    private static void require(boolean valid, String field) {
        if (!valid) throw new IllegalStateException("Integration startup rejected: " + field);
    }

    // Shared by both isolated and production Worker roles. Never scan it into the API.
    @EnableAutoConfiguration
    @EnableScheduling
    @ComponentScan(basePackageClasses = NewPetApplication.class, excludeFilters = {
        @ComponentScan.Filter(type = FilterType.CUSTOM,
                classes = {TypeExcludeFilter.class, AutoConfigurationExcludeFilter.class}),
        @ComponentScan.Filter(type = FilterType.ASSIGNABLE_TYPE, classes = NewPetApplication.class),
        @ComponentScan.Filter(type = FilterType.REGEX, pattern = "com\\.newpet\\.web\\..*")
    })
    static class Worker {}
}
