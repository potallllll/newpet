package com.newpet;

import com.newpet.auth.SyntheticAuthGuard;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
public class NewPetApplication {
    public static void main(String[] args) {
        application(System.getenv("NEWPET_TEST_ROLE"), System.getenv("NEWPET_TEST_WORKER_ENABLED"))
                .run(args);
    }

    static SpringApplication application(String role, String workerEnabled) {
        var selected = IntegrationRole.select(role, workerEnabled);
        var application = new SpringApplication(selected.source());
        if (selected == IntegrationRole.WORKER) {
            application.setWebApplicationType(WebApplicationType.NONE);
        }
        application.addInitializers(
                new SyntheticAuthGuard(), context -> selected.verify(application, context));
        return application;
    }

    // Keep local one-process fixtures unchanged. The integration API never imports scheduling.
    @Configuration(proxyBeanMethods = false)
    @Profile("!integration")
    @EnableScheduling
    static class StandaloneScheduling {}
}
