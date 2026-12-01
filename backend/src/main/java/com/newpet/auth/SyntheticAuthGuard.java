package com.newpet.auth;

import java.util.Arrays;
import java.util.Set;
import org.springframework.context.ApplicationContextInitializer;
import org.springframework.context.ConfigurableApplicationContext;

public final class SyntheticAuthGuard implements ApplicationContextInitializer<ConfigurableApplicationContext> {
    @Override
    public void initialize(ConfigurableApplicationContext context) {
        var environment = context.getEnvironment();
        if (!environment.getProperty("newpet.auth.mock-auth-enabled", Boolean.class, false)) {
            return;
        }
        var activeProfiles = Set.copyOf(Arrays.asList(environment.getActiveProfiles()));
        if (!activeProfiles.equals(Set.of("local"))
                || !"local".equals(environment.getProperty("newpet.auth.environment"))) {
            throw new IllegalStateException("Synthetic authentication requires the local profile and local auth environment.");
        }
    }
}
