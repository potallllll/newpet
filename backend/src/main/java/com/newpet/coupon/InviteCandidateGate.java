package com.newpet.coupon;

import com.newpet.core.Data;
import java.io.IOException;
import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;
import org.springframework.context.annotation.Condition;
import org.springframework.context.annotation.ConditionContext;
import org.springframework.core.env.Environment;
import org.springframework.core.type.AnnotatedTypeMetadata;

/** One gate for the isolated invite candidate. No real store / provider mode is declared. */
public final class InviteCandidateGate implements Condition {
    private static final String FLAG="newpet.inviteprobe.enabled";
    private static final String PROVIDER="newpet.inviteprobe.keyprovider";
    private static final String ROOT="newpet.inviteprobe.datadir";
    private static final String LOCAL="127.0.0.1";
    private static final String SCHEMA="newpet_dev";
    private static final Pattern URL=Pattern.compile(
            "jdbc:mysql://127[.]0[.]0[.]1:([0-9]{1,5})/newpet_dev(?:[?]connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true)?");
    record Scope(Path datadir,int sqlPort) {}

    static Optional<Scope> scope(Environment environment) {
        if(!"true".equalsIgnoreCase(environment.getProperty(FLAG))
                ||!"local-memory".equals(environment.getProperty(PROVIDER))
                ||!Set.copyOf(Arrays.asList(environment.getActiveProfiles())).equals(Set.of("local"))
                ||!"local".equals(environment.getProperty("newpet.auth.environment"))
                ||!"true".equalsIgnoreCase(environment.getProperty("newpet.auth.mock-auth-enabled"))
                ||!LOCAL.equals(environment.getProperty("server.address"))
                ||!LOCAL.equals(environment.getProperty("spring.data.redis.host"))
                ||!SCHEMA.equals(environment.getProperty("spring.datasource.username"))
                ||!nonempty(environment.getProperty("spring.datasource.password"))
                ||!nonempty(environment.getProperty("spring.data.redis.password")))return Optional.empty();

        var sql=URL.matcher(environment.getProperty("spring.datasource.url",""));
        if(!sql.matches())return Optional.empty();
        int sqlPort=port(sql.group(1)),webPort=port(environment.getProperty("server.port")),
            redisPort=port(environment.getProperty("spring.data.redis.port"));
        // Production/default service ports and sharing a port are never acceptable for this probe.
        if(sqlPort==0||sqlPort==3306||webPort==0||redisPort==0||redisPort==6379
                ||sqlPort==webPort||sqlPort==redisPort||webPort==redisPort)return Optional.empty();

        try {
            var where=Path.of(environment.getProperty(ROOT,""));
            if(!where.isAbsolute()||!where.normalize().equals(where)||!fixtureName(where))return Optional.empty();
            return Optional.of(new Scope(where,sqlPort));
        }catch(InvalidPathException malformed){return Optional.empty();}
    }
    // The disposable key provider is test-scoped. Even a misconfigured executable JAR
    // must not register invite writers or project invite-only messages on local flags alone.
    private static final String FIXTURE_TYPE="com.newpet.coupon.LocalInviteVault";
    static boolean enabled(Environment environment, ClassLoader loader) {
        return org.springframework.util.ClassUtils.isPresent(FIXTURE_TYPE,loader)
                && scope(environment).isPresent();
    }
    public static boolean enabled(Environment environment) {
        return enabled(environment,InviteCandidateGate.class.getClassLoader());
    }
    @Override public boolean matches(ConditionContext context, AnnotatedTypeMetadata metadata) {
        return enabled(context.getEnvironment());
    }
    private static boolean nonempty(String raw){return raw!=null&&!raw.isBlank();}
    private static int port(String raw){
        if(raw==null||!raw.matches("[0-9]{1,5}"))return 0;
        int p=Integer.parseInt(raw);return p>=1024&&p<=65535?p:0;
    }
    private static boolean fixtureName(Path d){
        Path parent=d.getParent();
        return parent!=null&&d.getFileName().toString().equals("db")&&parent.getFileName()!=null
                &&parent.getFileName().toString().startsWith("synthetic-run-")
                &&parent.getFileName().toString().length()>"synthetic-run-".length();
    }

    /** Verify the *actual* new candidate DB target once, before exposing an invite writer. */
    static Scope verifyTarget(Environment environment,Data db){
        Scope choice=scope(environment).orElseThrow(InviteCandidateGate::isolatedOnly);
        var live=db.one("SELECT @@datadir datadir, @@port sql_port, @@bind_address bind_address, DATABASE() schema_name");
        try{
            Path actual=Path.of((String)live.get("datadir")).toRealPath();
            if(!actual.equals(choice.datadir().toRealPath())||!fixtureName(actual)
                    ||!SCHEMA.equals(live.get("schema_name"))||!LOCAL.equals(live.get("bind_address"))
                    ||Integer.parseInt(live.get("sql_port").toString())!=choice.sqlPort())throw isolatedOnly();
        }catch(IOException|InvalidPathException mismatch){throw isolatedOnly();}
        return choice;
    }
    private static IllegalStateException isolatedOnly(){
        return new IllegalStateException("Invitation candidate requires its own disposable localhost fixture");
    }
}
