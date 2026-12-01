package com.newpet.auth;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalStateException;

import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.core.env.MapPropertySource;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

class SyntheticAuthGuardTest {
    private final ApplicationContextRunner runner = new ApplicationContextRunner()
            .withUserConfiguration(LocalSyntheticAuthentication.class)
            .withBean(JdbcClient.class, () -> JdbcClient.create(new DriverManagerDataSource()));

    @Test
    void localFixtureRequiresLocalProfileAndExplicitSwitch() {
        runner.withPropertyValues("spring.profiles.active=local")
                .run(context -> assertThat(context).doesNotHaveBean(LocalSyntheticAuthentication.class));
        runner.withPropertyValues("spring.profiles.active=local", "newpet.auth.mock-auth-enabled=true")
                .run(context -> assertThat(context).hasSingleBean(LocalSyntheticAuthentication.class));
        runner.withPropertyValues("spring.profiles.active=integration", "newpet.auth.mock-auth-enabled=true")
                .run(context -> assertThat(context).doesNotHaveBean(LocalSyntheticAuthentication.class));
    }

    @Test
    void startupRejectsMockAuthOutsideTheExclusiveLocalEnvironment() {
        checkStartup("local", "local");
        assertThatIllegalStateException().isThrownBy(() -> checkStartup("production", "local"));
        assertThatIllegalStateException().isThrownBy(() -> checkStartup("local,production", "local"));
        assertThatIllegalStateException().isThrownBy(() -> checkStartup("local", "production"));
    }

    private static void checkStartup(String profiles, String mode) {
        try (var context = new AnnotationConfigApplicationContext()) {
            context.getEnvironment().setActiveProfiles(profiles.split(","));
            context.getEnvironment().getPropertySources().addFirst(new MapPropertySource("test", Map.of(
                    "newpet.auth.environment", mode, "newpet.auth.mock-auth-enabled", "true")));
            new SyntheticAuthGuard().initialize(context);
        }
    }
}
