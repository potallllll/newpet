package com.newpet.auth;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.web.bind.annotation.*;

/** No platform route here: V009 and independent review authorization have not landed. */
@RestController @org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication(type=org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication.Type.SERVLET) @ConditionalOnProperty(name="newpet.media.enabled",havingValue="true")
@RequestMapping("/api/v1/media/private/materials")
final class PrivateMaterialController extends MaterialReads {
    PrivateMaterialController(PrivateMediaController http,PlatformTransactionManager tm){super(http,tm);}
}
