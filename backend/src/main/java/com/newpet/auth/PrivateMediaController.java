package com.newpet.auth;

import com.newpet.core.*;
import com.newpet.media.localpilot.PrivateFilesystemStore;
import com.newpet.media.localpilot.UnixClamdGeneration;
import java.net.URI;
import java.nio.file.Path;
import java.util.Set;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.web.bind.annotation.*;

/** Opt-in release adapter. No client-selectable path, authority or scanner; closed by default. */
@RestController @org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication(type=org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication.Type.SERVLET) @ConditionalOnProperty(name="newpet.media.enabled",havingValue="true")
@RequestMapping("/api/v1")
final class PrivateMediaController extends MediaHttpEndpoints {
    PrivateMediaController(Data db,Writes w,Sessions sessions,Secrets secrets,PlatformTransactionManager tm,Environment e){
        super(sessions,"/api/v1/media/private",()->open(db,w,secrets,tm,e));
    }
    @org.springframework.context.event.EventListener(org.springframework.boot.context.event.ApplicationReadyEvent.class)
    void checkAfterStartup(){Thread.startVirtualThread(()->{try{readyIo();}catch(Fault unavailable){/* warning emitted once per outage */}});}
    private static Runtime open(Data db,Writes w,Secrets secrets,PlatformTransactionManager tm,Environment e)throws Exception{
        URI origin=URI.create(e.getRequiredProperty("newpet.media.origin"));
        if(!"https".equals(origin.getScheme())||origin.getHost()==null||origin.getUserInfo()!=null||!origin.getRawPath().isEmpty()
                ||origin.getRawQuery()!=null||origin.getRawFragment()!=null||origin.getPort()>65535||origin.getPort()==0)
            throw new IllegalArgumentException("Expected exact HTTPS origin");
        var scan=new UnixClamdGeneration(Path.of(e.getRequiredProperty("newpet.media.scanner.manifest")),
                e.getRequiredProperty("newpet.media.scanner.manifest-sha256"));
        var prior=com.newpet.media.TrustedMediaBindings.retained(e);
        var fs=new PrivateFilesystemStore(Path.of(e.getRequiredProperty("newpet.media.root")),16_000_000L,
                e.getRequiredProperty("newpet.media.quota-bytes",Long.class),e.getRequiredProperty("newpet.media.max-entries",Integer.class),
                e.getRequiredProperty("newpet.media.reserve-free-bytes",Long.class),scan);
        return new Runtime(new SqlMediaAuthority(db,w,secrets,tm,fs,scan.policy(),prior,scan.builtAt(),scan.expiresAt()),fs,origin,scan::available);
    }
}
