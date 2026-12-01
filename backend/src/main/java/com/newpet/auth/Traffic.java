package com.newpet.auth;

import com.newpet.core.Fault;

import org.springframework.core.env.Environment;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.util.*;

@Component
public class Traffic {
    private final StringRedisTemplate redis;
    private final Secrets secrets;
    private final String prefix;
    private static final DefaultRedisScript<Long> COUNT =
            new DefaultRedisScript<>(
                    "local n=redis.call('incr',KEYS[1]); if n==1 then"
                            + " redis.call('expire',KEYS[1],ARGV[1]) end; return n",
                    Long.class);
    private long localEnd;
    private int localCount;

    Traffic(StringRedisTemplate redis, Secrets secrets, Environment env) {
        this.redis = redis;
        this.secrets = secrets;
        prefix = "np:" + env.getProperty("newpet.auth.environment") + ":v1:rate:";
    }

    public void limit(String domain, String subject, int maximum, int seconds, boolean sensitive) {
        String key = prefix + domain + ":" + secrets.tag("limits", subject);
        try {
            Long count = redis.execute(COUNT, List.of(key), String.valueOf(seconds));
            if (count == null) throw Fault.unavailable();
            if (count > maximum) throw new Fault(429, "TOO_MANY_REQUESTS");
        } catch (DataAccessException e) {
            if (sensitive) throw Fault.unavailable();
            synchronized (this) {
                long now = System.nanoTime();
                if (now >= localEnd) {
                    localEnd = now + 1_000_000_000L;
                    localCount = 0;
                }
                if (++localCount > 8) throw new Fault(429, "TOO_MANY_REQUESTS");
            }
        }
    }
}
