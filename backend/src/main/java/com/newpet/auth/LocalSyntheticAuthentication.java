package com.newpet.auth;

import java.util.Optional;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Component;

@Component
@Profile("local")
@ConditionalOnProperty(prefix = "newpet.auth", name = "mock-auth-enabled", havingValue = "true")
public final class LocalSyntheticAuthentication {
    private final JdbcClient jdbc;

    public LocalSyntheticAuthentication(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    public Optional<String> resolveFixtureUser(String appId, String syntheticOpenId) {
        return jdbc.sql("""
                SELECT CAST(account.platform_user_id AS CHAR)
                  FROM auth_wechat_app app
                  JOIN wechat_binding binding ON binding.appid = app.appid
                  JOIN platform_user account ON account.platform_user_id = binding.platform_user_id
                 WHERE app.appid = :appId AND binding.openid = :openId
                   AND app.enabled AND app.open_platform_namespace = 'newpet-k1-local'
                   AND account.account_status = 'active'
                   AND ((app.app_audience = 'customer' AND binding.openid = 'newpet-k1-customer')
                     OR (app.app_audience = 'staff' AND binding.openid = 'newpet-k1-owner'))
                """)
                .param("appId", appId)
                .param("openId", syntheticOpenId)
                .query(String.class)
                .optional();
    }
}
