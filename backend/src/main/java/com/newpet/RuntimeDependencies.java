package com.newpet;

import java.util.Locale;
import org.springframework.core.env.Environment;

final class RuntimeDependencies {
    private RuntimeDependencies() {}

    // The target's private routing and certificate issuance are checked outside the JVM.
    static boolean databaseUsesVerifiedTls(Environment env) {
        String url = env.getProperty("spring.datasource.url", "");
        String user = env.getProperty("spring.datasource.username", "").strip();
        return url.matches("jdbc:mysql://[a-zA-Z0-9.-]+\\.[a-zA-Z][a-zA-Z0-9-]*:[0-9]{1,5}/[a-zA-Z0-9_]+"
                        + "\\?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY")
                && !url.toLowerCase(Locale.ROOT).contains("/newpet_dev?")
                && !user.isBlank() && !"root".equalsIgnoreCase(user) && !"newpet_dev".equalsIgnoreCase(user)
                && !env.getProperty("spring.datasource.password", "").isBlank()
                && !env.containsProperty("spring.datasource.jndi-name")
                && !env.containsProperty("spring.datasource.hikari.jdbc-url");
    }

    static boolean redisUsesTls(Environment env) {
        return env.getProperty("spring.data.redis.host", "").matches("[a-zA-Z0-9.-]+\\.[a-zA-Z][a-zA-Z0-9-]*")
                && "true".equals(env.getProperty("spring.data.redis.ssl.enabled"))
                && !env.containsProperty("spring.data.redis.url")
                && !env.getProperty("spring.data.redis.username", "").isBlank()
                && !env.getProperty("spring.data.redis.password", "").isBlank();
    }
}
