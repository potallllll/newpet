package com.newpet;

import java.util.List;
import java.util.Locale;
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
        require(this != API || "127.0.0.1".equals(env.getProperty("server.address")), "API loopback binding");
        require(!env.getProperty("NEWPET_AUTH_KEY", "").isBlank()
                && !env.getProperty("NEWPET_SESSION_EPOCH", "").isBlank(), "session configuration");
        checkStores(env);
    }

    // Reject development fallbacks. The independent target allowlist and migration receipt remain mandatory.
    private static void checkStores(Environment env) {
        String url = env.getProperty("spring.datasource.url", "");
        String user = env.getProperty("spring.datasource.username", "").strip();
        require(url.matches("jdbc:mysql://[a-zA-Z0-9.-]+\\.[a-zA-Z][a-zA-Z0-9-]*:[0-9]{1,5}/[a-zA-Z0-9_]+"
                        + "\\?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY")
                && !url.toLowerCase(Locale.ROOT).contains("/newpet_dev?") && !user.isBlank()
                && !"root".equalsIgnoreCase(user) && !"newpet_dev".equalsIgnoreCase(user)
                && !env.getProperty("spring.datasource.password", "").isBlank()
                && !env.containsProperty("spring.datasource.jndi-name")
                && !env.containsProperty("spring.datasource.hikari.jdbc-url"), "isolated database");
        var host = env.getProperty("spring.data.redis.host", "");
        require(host.matches("[a-zA-Z0-9.-]+\\.[a-zA-Z][a-zA-Z0-9-]*")
                && "true".equals(env.getProperty("spring.data.redis.ssl.enabled"))
                && !env.containsProperty("spring.data.redis.url")
                && !env.getProperty("spring.data.redis.username", "").isBlank()
                && !env.getProperty("spring.data.redis.password", "").isBlank(), "isolated Redis");
    }

    private static void require(boolean valid, String field) {
        if (!valid) throw new IllegalStateException("Integration startup rejected: " + field);
    }

    // A dedicated source, deliberately not a @Component: it must never be scanned into the API.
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
