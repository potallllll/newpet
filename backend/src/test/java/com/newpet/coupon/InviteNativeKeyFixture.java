package com.newpet.coupon;

import com.newpet.NewPetApplication;
import com.newpet.auth.SyntheticAuthGuard;
import com.newpet.core.Data;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.concurrent.atomic.AtomicReference;
import org.springframework.boot.SpringApplication;
import org.springframework.context.support.GenericApplicationContext;

/** Entry point under test-classes only; the actual Boot app keeps its own routes, DB, and auth. */
final class InviteNativeKeyFixture {
    public static void main(String[] args)throws Exception{
        if(args.length!=0)throw new IllegalArgumentException("No external fixture arguments");
        var clock=new AtomicReference<Instant>();
        var spring=new SpringApplication(NewPetApplication.class);
        spring.addInitializers(new SyntheticAuthGuard());
        spring.addInitializers(ac->{
            var ctx=(GenericApplicationContext)ac;
            ctx.registerBean("inviteNativeFixtureClock",InviteProbeClock.class,()->{
                var db=ctx.getBean(Data.class);
                return ()->{var simulated=clock.get();return simulated==null?db.now():simulated;};
            },bean->bean.setPrimary(true));
        });
        try(var context=spring.run();
            var in=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.US_ASCII))){
            var vault=context.getBean(LocalInviteVault.class);
            var keys=vault.fixtureKeys();
            var proofs=vault.fixtureProofKeys();
            ack("READY");
            String line;
            while((line=in.readLine())!=null){
                switch(line){
                    case "ROTATE" -> keys.rotate();
                    case "OFF" -> keys.available(false);
                    case "ON" -> keys.available(true);
                    case "RETIRE_1" -> keys.retire(1);
                    case "PROOF_ROTATE" -> proofs.rotate();
                    case "PROOF_OFF" -> proofs.available(false);
                    case "PROOF_ON" -> proofs.available(true);
                    case "PROOF_RETIRE_1" -> proofs.retire(1);
                    case "CLOCK_DB" -> clock.set(null);
                    default -> {
                        if(!line.startsWith("CLOCK "))throw new IllegalArgumentException("Unsupported synthetic fixture command");
                        clock.set(Instant.parse(line.substring("CLOCK ".length())));
                    }
                }
                ack(line.startsWith("CLOCK ")?"CLOCK":line);
            }
        }
    }
    private static void ack(String cmd){System.out.println("INVITE_FIXTURE_OK "+cmd);System.out.flush();}
}
