package com.newpet;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

import java.security.SecureRandom;
import java.time.Clock;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashMap;
import java.util.Map;
import java.util.Objects;
import javax.sql.DataSource;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.Banner;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.jdbc.init.DataSourceScriptDatabaseInitializer;
import org.springframework.boot.web.server.WebServerFactory;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.support.GenericApplicationContext;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockServletContext;
import org.springframework.scheduling.TaskScheduler;
import org.springframework.scheduling.annotation.ScheduledAnnotationBeanPostProcessor;
import org.springframework.web.context.WebApplicationContext;
import org.springframework.web.context.support.GenericWebApplicationContext;

/** Run the real Spring entrypoint/scan. No web server, task execution, database or Redis. */
class IntegrationRoleTest {
    private final DataSource db = mock(DataSource.class);
    private final RedisConnectionFactory redis = mock(RedisConnectionFactory.class);
    private final TaskScheduler scheduler = mock(TaskScheduler.class);

    private static MockEnvironment environment(String role, String optIn) {
        var values = new HashMap<String, Object>();
        if (role != null) values.put("NEWPET_TEST_ROLE", role);
        if (optIn != null) values.put("NEWPET_TEST_WORKER_ENABLED", optIn);
        if ("integration-api".equals(role)) {
            values.put("NEWPET_TEST_APPID","wx7100000000000011");
            values.put("NEWPET_TEST_APP_SECRET","integration-fixture");
        }
        var random = new SecureRandom();
        values.put("NEWPET_AUTH_KEY", Base64.getEncoder().encodeToString(random.generateSeed(32)));
        values.put("NEWPET_SESSION_EPOCH", Base64.getEncoder().encodeToString(random.generateSeed(16)));
        values.put("NEWPET_DB_URL", "jdbc:mysql://db.test.invalid:3306/isolated?connectionTimeZone=UTC"
                + "&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY");
        values.put("NEWPET_DB_USER", "fixture");
        values.put("NEWPET_DB_PASSWORD", "synthetic");
        values.put("NEWPET_REDIS_HOST", "redis.test.invalid");
        values.put("NEWPET_REDIS_PORT", "16380");
        values.put("SPRING_DATA_REDIS_SSL_ENABLED", "true");
        values.put("SPRING_DATA_REDIS_USERNAME", "fixture");
        values.put("SPRING_DATA_REDIS_PASSWORD", "synthetic");
        values.put("SPRING_FLYWAY_ENABLED", "false");
        values.put("SPRING_SQL_INIT_MODE", "never");
        var env = new MockEnvironment();
        env.getPropertySources().addLast(new SystemEnvironmentPropertySource("systemEnvironment", values));
        env.setActiveProfiles(role == null ? "local" : "integration");
        env.setProperty("newpet.auth.environment", role == null ? "local" : "integration");
        env.setProperty("newpet.auth.mock-auth-enabled", role == null ? "true" : "false");
        return env;
    }

    private ConfigurableApplicationContext start(String role, String optIn) {
        var app = NewPetApplication.application(role, optIn);
        app.setEnvironment(environment(role, optIn).withProperty("spring.config.location", "classpath:/application.yml"));
        app.setBannerMode(Banner.Mode.OFF);
        app.setLogStartupInfo(false);
        app.setRegisterShutdownHook(false);
        app.setApplicationContextFactory(type -> switch (type) {
            case SERVLET -> new GenericWebApplicationContext(new MockServletContext());
            case NONE -> new GenericApplicationContext();
            default -> throw new AssertionError(type);
        });
        when(scheduler.getClock()).thenReturn(Clock.systemUTC());
        app.addInitializers(context -> {
            var beans = context.getBeanFactory();
            beans.registerSingleton("dataSource", db);
            beans.registerSingleton("redisConnectionFactory", redis);
            beans.registerSingleton("taskScheduler", scheduler);
        });
        return app.run();
    }

    private void noIo(ConfigurableApplicationContext context) throws Exception {
        assertThat(context.getBeansOfType(Flyway.class)).isEmpty();
        assertThat(context.getBeansOfType(DataSourceScriptDatabaseInitializer.class)).isEmpty();
        assertThat(context.containsBean("appointmentExpiry")).isTrue();
        assertThat(context.containsBean("appointments")).isTrue();
        verify(db, never()).getConnection();
        verify(db, never()).getConnection(any(), any());
        verify(redis, never()).getConnection();
    }

    @Test
    void apiKeepsControllersAndBusinessBeansWithoutBackgroundJobs() throws Exception {
        try (var context = start("integration-api", "false")) {
            assertThat(context).isInstanceOf(WebApplicationContext.class);
            assertThat(context.containsBean("k2Controller")).isTrue();
            assertThat(context.containsBean("requestIdFilter")).isTrue();
            assertThat(context.getBeansOfType(ScheduledAnnotationBeanPostProcessor.class)).isEmpty();
            assertThat(context.containsBean("localSyntheticAuthentication")).isFalse();
            verifyNoInteractions(scheduler);
            noIo(context);
        }
    }

    private void scheduledMethods(ConfigurableApplicationContext context) {
        var jobs = context.getBean(ScheduledAnnotationBeanPostProcessor.class).getScheduledTasks();
        // Spring tracks outcomes around the runnable. Its public task description identifies the method.
        assertThat(jobs).extracting(job -> job.getTask().toString()).containsExactlyInAnyOrder(
                "com.newpet.appointment.AppointmentExpiry.reap",
                "com.newpet.auth.Authentication.clearExpiredChallenges",
                "com.newpet.auth.StaffMemberships.clearExpiredReplaySecrets",
                "com.newpet.message.MessageOutbox.distribute",
                "com.newpet.message.MessageOutbox.recoverExpired",
                "com.newpet.order.ProductExpiration.scan");
        assertThat(mockingDetails(scheduler).getInvocations().stream()
                .filter(i -> i.getMethod().getName().startsWith("schedule"))).hasSize(6);
    }

    @Test
    void workerRegistersExactlyTheSixNonLocalJobsWithoutAnyWebComponents() throws Exception {
        try (var context = start("integration-worker", "true")) {
            assertThat(context).isNotInstanceOf(WebApplicationContext.class);
            assertThat(context.getBeansOfType(WebServerFactory.class)).isEmpty();
            assertThat(Arrays.stream(context.getBeanDefinitionNames()).map(context::getType)
                    .filter(Objects::nonNull).filter(t -> t.getName().startsWith("com.newpet.web."))).isEmpty();
            assertThat(context.getBeansOfType(NewPetApplication.class)).isEmpty();
            assertThat(context.containsBean("localSyntheticAuthentication")).isFalse();
            scheduledMethods(context);
            noIo(context);
        }
    }

    @Test
    void localSyntheticBootStillCombinesApiAndScheduling() throws Exception {
        try (var context = start(null, null)) {
            assertThat(context.containsBean("localSyntheticAuthentication")).isTrue();
            assertThat(context.containsBean("k2Controller")).isTrue();
            scheduledMethods(context);
            noIo(context);
        }
    }

    @ParameterizedTest
    @CsvSource({"integration-api,true", "integration-api,", "integration-worker,false", "integration-worker,",
            "integration-worker,yes", "integration-migrate,false", "other,false", "'',false", ",true", ",false"})
    void invalidOrPartialProcessChoicesAreRejectedBeforeBoot(String role, String optIn) {
        assertThatThrownBy(() -> NewPetApplication.application(role, optIn)).isInstanceOf(IllegalStateException.class);
    }

    @ParameterizedTest
    @CsvSource({"newpet.auth.environment,local", "newpet.auth.mock-auth-enabled,true",
            "spring.flyway.enabled,true", "spring.sql.init.mode,always", "newpet.test.role,integration-api",
            "newpet.test.worker.enabled,false", "spring.datasource.username,newpet_dev",
            "spring.datasource.username,root", "spring.datasource.password,''", "spring.datasource.url,invalid",
            "spring.data.redis.host,127.0.0.1", "spring.data.redis.ssl.enabled,false",
            "spring.data.redis.url,invalid", "spring.data.redis.password,''",
            "NEWPET_AUTH_KEY,''", "NEWPET_SESSION_EPOCH,''"})
    void configurationMismatchRejectedBeforeRefresh(String key, String value) {
        var app = NewPetApplication.application("integration-worker", "true");
        try (var context = new GenericApplicationContext()) {
            var env = environment("integration-worker", "true");
            env.getPropertySources().addFirst(new MapPropertySource("settings", Map.of(
                    "spring.datasource.url", env.getProperty("NEWPET_DB_URL"),
                    "spring.datasource.username", "fixture", "spring.datasource.password", "synthetic",
                    "spring.data.redis.host", "redis.test.invalid")));
            context.setEnvironment(env);
            IntegrationRole.WORKER.verify(app, context);
            env.getPropertySources().addFirst(new MapPropertySource("override", Map.of(key, value)));
            assertThatThrownBy(() -> IntegrationRole.WORKER.verify(app, context)).isInstanceOf(IllegalStateException.class);
            assertThat(context.isActive()).isFalse();
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {"--spring.flyway.enabled=true", "--spring.sql.init.mode=always",
            "--spring.main.web-application-type=servlet", "--spring.profiles.active=integration,local",
            "--newpet.test.worker.enabled=false"})
    void actualBootOverridesAreRejectedBeforeAnyRefresh(String override) {
        var app = NewPetApplication.application("integration-worker", "true");
        app.setEnvironment(environment("integration-worker", "true")
                .withProperty("spring.config.location", "classpath:/application.yml")
                .withProperty("logging.level.root", "OFF"));
        app.setRegisterShutdownHook(false);
        app.setBannerMode(Banner.Mode.OFF);
        app.addInitializers(context -> { throw new AssertionError("Reached the end of initialization"); });
        assertThatThrownBy(() -> app.run(override)).isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("Integration startup rejected");
    }

    @Test
    void integrationCannotFallBackToCombinedBootAndLocalC2VariantsRemainAccepted() {
        var app = NewPetApplication.application(null, null);
        try (var context = new GenericWebApplicationContext()) {
            var env = environment(null, null).withProperty("newpet.auth.mock-auth-enabled", "false")
                    .withProperty("newpet.auth.environment", "integration");
            context.setEnvironment(env);
            IntegrationRole.STANDALONE.verify(app, context);
            env.setActiveProfiles("integration");
            assertThatThrownBy(() -> IntegrationRole.STANDALONE.verify(app, context)).isInstanceOf(IllegalStateException.class);
            env.setProperty("newpet.auth.environment", "local");
            for (var prod : new String[]{"prod", "production"}) {
                env.setActiveProfiles("local", prod);
                IntegrationRole.STANDALONE.verify(app, context);
            }
        }
    }

    @Test
    void mixedProfileOrWebOverrideCannotTurnWorkerIntoServer() {
        var app = NewPetApplication.application("integration-worker", "true");
        try (var context = new GenericApplicationContext()) {
            var env = environment("integration-worker", "true");
            context.setEnvironment(env);
            env.setActiveProfiles("integration", "local");
            assertThatThrownBy(() -> IntegrationRole.WORKER.verify(app, context)).hasMessageContaining("profile");
            env.setActiveProfiles("integration");
            app.setWebApplicationType(WebApplicationType.SERVLET);
            assertThatThrownBy(() -> IntegrationRole.WORKER.verify(app, context)).hasMessageContaining("web mode");
            app.setWebApplicationType(WebApplicationType.NONE);
            app.setSources(java.util.Set.of(NewPetApplication.class.getName()));
            assertThatThrownBy(() -> IntegrationRole.WORKER.verify(app, context)).hasMessageContaining("source");
        }
    }
}
