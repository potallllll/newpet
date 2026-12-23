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
        application(
                System.getenv("NEWPET_TEST_ROLE"), System.getenv("NEWPET_TEST_WORKER_ENABLED"),
                System.getenv("NEWPET_PRODUCTION_ROLE"), System.getenv("NEWPET_PRODUCTION_WORKER_ENABLED"))
                .run(args);
    }

    static SpringApplication application(String integrationRole, String integrationWorkerEnabled,
            String productionRole, String productionWorkerEnabled) {
        if (productionRole == null && productionWorkerEnabled == null) {
            return application(integrationRole, integrationWorkerEnabled);
        }
        if (integrationRole != null || integrationWorkerEnabled != null) {
            throw new IllegalStateException("Production and integration role settings cannot be combined");
        }
        return ProductionRole.select(productionRole, productionWorkerEnabled).application();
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

    // Combined scheduling is for the local fixture. Explicit HTTP roles never import it.
    @Configuration(proxyBeanMethods = false)
    @Profile("!integration & (!production | local)")
    @EnableScheduling
    static class StandaloneScheduling {}
}
