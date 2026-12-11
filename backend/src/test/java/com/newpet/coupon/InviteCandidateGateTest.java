package com.newpet.coupon;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;
import com.newpet.core.Data;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.mock.env.MockEnvironment;

class InviteCandidateGateTest {
    @TempDir Path temp;

    private Path root(){return temp.resolve("synthetic-run-gate-test").resolve("db");}
    private MockEnvironment local(){
        var e=new MockEnvironment();
        e.setActiveProfiles("local");
        return e.withProperty("newpet.inviteprobe.enabled","true")
                .withProperty("newpet.inviteprobe.keyprovider","local-memory")
                .withProperty("newpet.inviteprobe.datadir",root().toAbsolutePath().toString())
                .withProperty("newpet.auth.environment","local")
                .withProperty("newpet.auth.mock-auth-enabled","true")
                .withProperty("server.address","127.0.0.1").withProperty("server.port","51103")
                .withProperty("spring.data.redis.host","127.0.0.1").withProperty("spring.data.redis.port","51102")
                .withProperty("spring.data.redis.password","fixture-only")
                .withProperty("spring.datasource.url","jdbc:mysql://127.0.0.1:51101/newpet_dev?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true")
                .withProperty("spring.datasource.username","newpet_dev").withProperty("spring.datasource.password","fixture-only");
    }
    @Test void explicitLocalOnlyAndDefaultOff() {
        assertFalse(InviteCandidateGate.enabled(new MockEnvironment()));
        assertTrue(InviteCandidateGate.enabled(local()));
        var e=local();e.setActiveProfiles("local","prod");assertFalse(InviteCandidateGate.enabled(e));
        e=local();e.setActiveProfiles("local","invite-extra");assertFalse(InviteCandidateGate.enabled(e));
        e=local();e.setActiveProfiles("production");assertFalse(InviteCandidateGate.enabled(e));
        assertFalse(InviteCandidateGate.enabled(local().withProperty("newpet.auth.mock-auth-enabled","false")));
        assertFalse(InviteCandidateGate.enabled(local().withProperty("newpet.auth.environment","preview")));
        assertFalse(InviteCandidateGate.enabled(local().withProperty("newpet.inviteprobe.enabled","false")));
    }

    @Test void absentOrUnrecognizedProviderNeverFallsBack(){
        for(String v:new String[]{"","kms","production","local-memory ","garbage"})
            assertFalse(InviteCandidateGate.enabled(local().withProperty("newpet.inviteprobe.keyprovider",v)));
    }
    @Test void remoteOrExistingDefaultEndpointsCannotActivate(){
        for(var guard:Map.ofEntries(
                Map.entry("server.address","0.0.0.0"),
                Map.entry("server.port","51101"),
                Map.entry("spring.data.redis.host","localhost"),
                Map.entry("spring.data.redis.port","6379"),
                Map.entry("spring.data.redis.password",""),
                Map.entry("spring.datasource.url","jdbc:mysql://127.0.0.1:3306/newpet_dev"),
                Map.entry("spring.datasource.username","root"),
                Map.entry("spring.datasource.password","")
        ).entrySet()){
            assertFalse(InviteCandidateGate.enabled(local().withProperty(guard.getKey(),guard.getValue())),guard.getKey());
        }
        for(String url: new String[]{"jdbc:mysql://127.0.0.1:51101,10.0.0.1:51101/newpet_dev",
                "jdbc:mysql://127.0.0.1:51101/newpet_dev?allowLoadLocalInfile=true",
                "jdbc:mysql://127.0.0.1:51101/newpet_dev?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&socketFactory=some.Other",
                "jdbc:mysql://127.0.0.1:65536/newpet_dev","jdbc:mysql://127.0.0.1:51101/store"}) {
            assertFalse(InviteCandidateGate.enabled(local().withProperty("spring.datasource.url",url)));
        }
    }
    @Test void dataPathFailsClosed(){
        var e=local();
        assertFalse(InviteCandidateGate.enabled(e.withProperty("newpet.inviteprobe.datadir","relative/synthetic-run-gate-test/db")));
        assertFalse(InviteCandidateGate.enabled(local().withProperty("newpet.inviteprobe.datadir",temp.resolve("ordinary-db").resolve("db").toString())));
        assertFalse(InviteCandidateGate.enabled(local().withProperty("newpet.inviteprobe.datadir",root().resolve("..").resolve("db").toString())));
    }
    @Test void verifiesTheActualTemporaryDatabase() throws IOException{
        Path physical=Files.createDirectories(root());
        Data db=mock(Data.class);
        when(db.one(anyString())).thenReturn(Map.of("datadir",physical.toString(),"sql_port",51101,
                "bind_address","127.0.0.1","schema_name","newpet_dev"));
        assertEquals(physical.toRealPath(),InviteCandidateGate.verifyTarget(local(),db).datadir().toRealPath());
        verify(db,times(1)).one(anyString());
    }
    @Test void actualEndpointAndDatadirCannotBeSubstituted() throws IOException{
        Path physical=Files.createDirectories(root()), other=Files.createDirectories(temp.resolve("synthetic-run-other").resolve("db"));
        for(var value: java.util.List.<Map<String,Object>>of(
                Map.of("datadir",physical.toString(),"sql_port",51102,"bind_address","127.0.0.1","schema_name","newpet_dev"),
                Map.of("datadir",physical.toString(),"sql_port",51101,"bind_address","0.0.0.0","schema_name","newpet_dev"),
                Map.of("datadir",physical.toString(),"sql_port",51101,"bind_address","127.0.0.1","schema_name","store"),
                Map.of("datadir",other.toString(),"sql_port",51101,"bind_address","127.0.0.1","schema_name","newpet_dev"))) {
            Data db=mock(Data.class);
            when(db.one(anyString())).thenReturn(value);
            assertThrows(IllegalStateException.class,()->InviteCandidateGate.verifyTarget(local(),db));
        }
    }
    @Test void absenceOfTestProviderDisablesRoutesEvenOnAValidDisposableConfiguration() {
        ClassLoader withoutTestKeys=new ClassLoader(InviteCandidateGate.class.getClassLoader()) {
            @Override protected Class<?> loadClass(String name,boolean resolve) throws ClassNotFoundException {
                if(name.equals("com.newpet.coupon.LocalInviteVault"))throw new ClassNotFoundException(name);
                return super.loadClass(name,resolve);
            }
        };
        assertTrue(InviteCandidateGate.enabled(local()));
        assertFalse(InviteCandidateGate.enabled(local(),withoutTestKeys));
    }
    @Test void syntheticKeyImplementationsStayOutOfMainOutput() throws Exception {
        Path main=Path.of(InviteCandidateGate.class.getProtectionDomain().getCodeSource().getLocation().toURI());
        Path tests=Path.of(LocalInviteVault.class.getProtectionDomain().getCodeSource().getLocation().toURI());
        assertNotEquals(main,tests);
        for(String name:new String[]{"LocalInviteVault","InviteCrossProcessFixture","InviteNativeKeyFixture","InviteSyntheticVault"}) {
            assertFalse(Files.exists(main.resolve("com/newpet/coupon/"+name+".class")),name);
            assertTrue(Files.exists(tests.resolve("com/newpet/coupon/"+name+".class")),name);
        }
    }

}
