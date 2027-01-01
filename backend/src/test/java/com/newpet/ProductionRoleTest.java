package com.newpet;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import java.time.Clock;
import java.time.Duration;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashMap;
import java.util.List;
import java.util.concurrent.ScheduledFuture;
import javax.sql.DataSource;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.Banner;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.jdbc.init.DataSourceScriptDatabaseInitializer;
import org.springframework.boot.web.server.WebServerFactory;
import org.springframework.context.support.GenericApplicationContext;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockServletContext;
import org.springframework.scheduling.TaskScheduler;
import org.springframework.scheduling.annotation.ScheduledAnnotationBeanPostProcessor;
import org.springframework.web.context.WebApplicationContext;
import org.springframework.web.context.support.GenericWebApplicationContext;

/** Real boot sources and scheduled job registration, with no external services or job execution. */
class ProductionRoleTest {
    private final DataSource db = mock(DataSource.class);
    private final RedisConnectionFactory redis = mock(RedisConnectionFactory.class);
    private final TaskScheduler scheduler = mock(TaskScheduler.class);

    private static MockEnvironment environment(boolean worker) {
        var values = new HashMap<String, Object>();
        values.put("NEWPET_PRODUCTION_ROLE", worker ? "production-worker" : "production-api");
        values.put("NEWPET_PRODUCTION_WORKER_ENABLED", String.valueOf(worker));
        values.put("NEWPET_AUTH_ENVIRONMENT", "production");
        values.put("NEWPET_MOCK_AUTH_ENABLED", "false");
        values.put("NEWPET_AUTH_KEY", Base64.getEncoder().encodeToString(new byte[32]));
        values.put("NEWPET_SESSION_EPOCH", Base64.getEncoder().encodeToString(new byte[16]));
        values.put("NEWPET_DB_URL", "jdbc:mysql://db.local.invalid:3306/newpet_fixture?connectionTimeZone=UTC"
                + "&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY");
        values.put("NEWPET_DB_USER", worker ? "fixture_worker" : "fixture_api");
        values.put("NEWPET_DB_PASSWORD", "fixture");
        values.put("NEWPET_REDIS_HOST", "redis.local.invalid");
        values.put("NEWPET_REDIS_PORT", "16380");
        values.put("SPRING_DATA_REDIS_SSL_ENABLED", "true");
        values.put("SPRING_DATA_REDIS_USERNAME", worker ? "fixture_worker" : "fixture_api");
        values.put("SPRING_DATA_REDIS_PASSWORD", "fixture");
        values.put("SPRING_FLYWAY_ENABLED", "false");
        values.put("SPRING_SQL_INIT_MODE", "never");
        if (!worker) {
            values.put("NEWPET_APPID", "wxa000000000000001");
            values.put("NEWPET_APP_SECRET", "customer-fixture");
        }
        var env = new MockEnvironment();
        env.getPropertySources().addLast(new SystemEnvironmentPropertySource("systemEnvironment", values));
        env.setActiveProfiles("production");
        return env.withProperty("spring.config.location", "classpath:/application.yml");
    }

    @Test
    void forwardingIsExplicitAndOnlyForTheExactLoopbackApiProxy() {
        var env = new MockEnvironment();
        ProductionRole.checkForwarded(env, false);
        env.setProperty("server.forward-headers-strategy", "native");
        assertThatThrownBy(() -> ProductionRole.checkForwarded(env, true)).isInstanceOf(IllegalStateException.class);
        env.setProperty("server.address", "127.0.0.1");
        env.setProperty("server.tomcat.remoteip.internal-proxies", "127\\.0\\.0\\.1");
        env.setProperty("server.tomcat.remoteip.remote-ip-header", "X-Forwarded-For");
        env.setProperty("server.tomcat.remoteip.protocol-header", "X-Forwarded-Proto");
        ProductionRole.checkForwarded(env, true);
        assertThatThrownBy(() -> ProductionRole.checkForwarded(env, false)).isInstanceOf(IllegalStateException.class);
        env.setProperty("server.tomcat.remoteip.trusted-proxies", ".*");
        assertThatThrownBy(() -> ProductionRole.checkForwarded(env, true)).isInstanceOf(IllegalStateException.class);
    }

    private SpringApplication application(boolean worker) {
        var app = NewPetApplication.application(null, null,
                worker ? "production-worker" : "production-api", String.valueOf(worker));
        app.setEnvironment(environment(worker));
        app.setBannerMode(Banner.Mode.OFF);
        app.setLogStartupInfo(false);
        app.setRegisterShutdownHook(false);
        return app;
    }

    @Test
    void apiAndWorkerHaveSeparateLifecyclesAndOnlyWorkerSchedulesJobs() throws Exception {
        var api = application(false);
        api.setApplicationContextFactory(type -> new GenericWebApplicationContext(new MockServletContext()));
        var worker = application(true);
        when(scheduler.getClock()).thenReturn(Clock.systemUTC());
        var task = mock(ScheduledFuture.class);
        doReturn(task).when(scheduler).scheduleWithFixedDelay(any(Runnable.class), any(Duration.class));
        doReturn(task).when(scheduler).scheduleWithFixedDelay(
                any(Runnable.class), any(java.time.Instant.class), any(Duration.class));
        for (var app : List.of(api, worker)) {
            app.addInitializers(context -> {
                var beans = context.getBeanFactory();
                beans.registerSingleton("dataSource", db);
                beans.registerSingleton("redisConnectionFactory", redis);
                beans.registerSingleton("taskScheduler", scheduler);
            });
        }

        try (var apiContext = api.run(); var workerContext = worker.run()) {
            assertThat(apiContext).isInstanceOf(WebApplicationContext.class);
            assertThat(apiContext.containsBean("k2Controller")).isTrue();
            assertThat(apiContext.getBeansOfType(ScheduledAnnotationBeanPostProcessor.class)).isEmpty();
            assertThat(workerContext).isNotInstanceOf(WebApplicationContext.class);
            assertThat(workerContext.getBeansOfType(WebServerFactory.class)).isEmpty();
            assertThat(Arrays.stream(workerContext.getBeanDefinitionNames()).map(workerContext::getType)
                    .filter(type -> type != null && type.getName().startsWith("com.newpet.web."))).isEmpty();
            var scheduled = workerContext.getBean(ScheduledAnnotationBeanPostProcessor.class).getScheduledTasks();
            assertThat(scheduled).extracting(job -> job.getTask().toString()).containsExactlyInAnyOrder(
                    "com.newpet.appointment.AppointmentExpiry.reap",
                    "com.newpet.auth.Authentication.clearExpiredChallenges",
                    "com.newpet.auth.StaffMemberships.clearExpiredReplaySecrets",
                    "com.newpet.message.MessageOutbox.distribute",
                    "com.newpet.message.MessageOutbox.recoverExpired",
                    "com.newpet.order.ProductExpiration.scan");
            for (var context : List.of(apiContext, workerContext)) {
                assertThat(context.containsBean("localSyntheticAuthentication")).isFalse();
                assertThat(context.getBeansOfType(Flyway.class)).isEmpty();
                assertThat(context.getBeansOfType(DataSourceScriptDatabaseInitializer.class)).isEmpty();
            }
            workerContext.close();
            assertThat(workerContext.isActive()).isFalse();
            assertThat(apiContext.isActive()).isTrue();
            verify(task, atLeastOnce()).cancel(anyBoolean());
            try (var restartedWorker = worker.run()) {
                apiContext.close();
                assertThat(apiContext.isActive()).isFalse();
                assertThat(restartedWorker.isActive()).isTrue();
            }
        }
        verify(db, never()).getConnection();
        verify(db, never()).getConnection(any(), any());
        verify(redis, never()).getConnection();
    }

    @ParameterizedTest
    @CsvSource({"production-api,true", "production-api,", "production-worker,false",
            "production-worker,", "production-worker,yes", "integration-api,false", ",true"})
    void partialOrContradictoryProcessSettingsFailBeforeSpring(String role, String optIn) {
        assertThatThrownBy(() -> NewPetApplication.application(null, null, role, optIn))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("Invalid production role");
    }

    @Test
    void integrationAndProductionCannotShareAnEntry() {
        assertThatThrownBy(() -> NewPetApplication.application(
                "integration-api", "false", "production-api", "false"))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("cannot be combined");
    }

    @Test
    void productionProfileCannotFallBackToTheStandaloneEntry() {
        var app = NewPetApplication.application(null, null);
        app.setEnvironment(environment(false));
        app.addInitializers(context -> { throw new AssertionError("Initialization should have been rejected"); });
        assertThatThrownBy(app::run).isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("explicit production process required");
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "--spring.profiles.active=production,local", "--newpet.auth.environment=integration",
            "--newpet.production.worker.enabled=false", "--newpet.test.role=integration-worker",
            "--spring.flyway.enabled=true", "--spring.sql.init.mode=always",
            "--spring.datasource.url=jdbc:mysql://public.invalid:3306/db",
            "--spring.data.redis.ssl.enabled=false", "--NEWPET_SESSION_EPOCH=invalid",
            "--spring.main.web-application-type=servlet", "--management.server.port=9001",
            "--NEWPET_CUSTOMER_APP_SECRET=fixture"
    })
    void workerConfigurationIsGuardedBeforeAnyRefresh(String override) {
        rejectsBeforeRefresh(true, override);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "--server.address=0.0.0.0", "--server.address=203.0.113.1", "--server.address=10.999.0.1",
            "--management.endpoints.web.exposure.include=health,env",
            "--management.endpoint.health.show-details=always",
            "--NEWPET_APPID=YOUR_UNIFIED_APPID","--NEWPET_APPID=wx996b4e4167bd3809", "--NEWPET_STAFF_APPID=wxa000000000000001",
            "--NEWPET_APP_SECRET="
    })
    void apiConfigurationIsGuardedBeforeAnyRefresh(String override) {
        rejectsBeforeRefresh(false, override);
    }

    private void rejectsBeforeRefresh(boolean worker, String override) {
        var app = application(worker);
        app.setApplicationContextFactory(type -> worker
                ? new GenericApplicationContext() : new GenericWebApplicationContext(new MockServletContext()));
        app.addInitializers(context -> { throw new AssertionError("Initialization should have been rejected"); });
        assertThatThrownBy(() -> app.run(override))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("Production startup rejected");
    }
}
