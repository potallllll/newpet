package com.newpet.media;

import static com.newpet.media.ServicePhotoCapability.*;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import java.net.URI;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.Set;
import java.util.function.Supplier;
import java.util.regex.Pattern;

/** Service-photo policy for the three frozen A_MEDIA routes; not a Spring bean. */
public final class ServicePhotoAccess {
    private static final Duration UPLOAD_WINDOW = Duration.ofMinutes(10);
    private static final Duration DOWNLOAD_WINDOW = Duration.ofSeconds(60);
    // Initial service-photo pilot, matching the current authorized customer reader.
    // This intentionally does not narrow the shared MediaIntentInput schema.
    private static final int PILOT_MAX_BYTES = 10 * 1024 * 1024;
    private static final Pattern APPID = Pattern.compile("wx[0-9a-fA-F]{16}");
    private static final Pattern SHA_256 = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern NON_WS = Pattern.compile("\\S", Pattern.UNICODE_CHARACTER_CLASS);

    private final ServicePhotoCapability port;
    private final Clock clock;
    private final URI gatewayOrigin;

    public ServicePhotoAccess(ServicePhotoCapability port, Clock clock, URI gatewayOrigin) {
        this.port = Objects.requireNonNull(port);
        this.clock = Objects.requireNonNull(clock);
        if (!secureLink(gatewayOrigin) || gatewayOrigin.getRawQuery() != null
                || !Set.of("", "/").contains(gatewayOrigin.getRawPath()))
            throw new IllegalArgumentException("A trusted HTTPS gateway origin is required");
        this.gatewayOrigin = gatewayOrigin;
    }

    public record Upload(String id, Link capability) {}

    public Upload create(Actor actor, SessionRef ref, MediaIntentInput input, String key) {
        Writes.validateKey(key);
        if (input.purpose() != MediaIntentInput.Purpose.SERVICE_PHOTO) throw Fault.unavailable();
        if (!activeStaff(actor)) throw new Fault(403, "ACTION_FORBIDDEN");
        var subject = subject(actor, ref);
        var intent = call(() -> port.reserve(subject, input, key));
        Instant now = clock.instant();
        if (!valid(intent, now) || !sameOrigin(subject, intent) || !input.equals(intent.input()))
            throw Fault.unavailable();
        Instant deadline = deadline(intent);
        if (intent.state() != State.PENDING || !now.isBefore(deadline)) throw stateConflict();
        var url = link(call(() -> port.upload(subject, intent, deadline)), deadline, subject);
        return new Upload(intent.mediaId(), url);
    }

    public void complete(Actor actor, SessionRef ref, String mediaId, String key) {
        Writes.validateKey(key);
        checkMediaReference(mediaId);
        if (!canonicalId(mediaId)) throw Fault.missing();
        if (!activeStaff(actor)) throw Fault.missing();
        var subject = subject(actor, ref);
        var intent = call(() -> port.ownedIntent(subject, mediaId)).orElseThrow(Fault::missing);
        Instant now = clock.instant();
        if (!valid(intent, now) || !mediaId.equals(intent.mediaId()) || !sameOrigin(subject, intent)
                || intent.state() == State.REVOKED) throw Fault.missing();
        if (intent.state() == State.PENDING && !now.isBefore(deadline(intent))) throw stateConflict();
        if (!pilotedPhoto(intent.input())) throw new Fault(422, "BUSINESS_RULE_VIOLATION");
        var receipt = call(() -> port.complete(subject, intent, key));
        if (receipt == null || !sameIntent(intent, receipt.intent())
                || !verified(receipt.intent(), receipt.evidence(), clock.instant())) throw Fault.unavailable();
    }

    public Link download(Actor actor, SessionRef ref, String mediaId) {
        checkMediaReference(mediaId);
        if (!canonicalId(mediaId)) throw Fault.missing();
        if (!"customer".equals(actor.audience()) && !activeStaff(actor)) throw Fault.missing();
        var subject = subject(actor, ref);
        var photo = call(() -> port.attachedPhoto(subject, mediaId)).orElseThrow(Fault::missing);
        if (!viewable(subject, mediaId, photo, clock.instant())) throw Fault.missing();
        Instant end = clock.instant().plus(DOWNLOAD_WINDOW);
        if (subject.validUntil().isBefore(end)) end = subject.validUntil();
        final Instant deadline = end;
        if (!clock.instant().isBefore(deadline)) throw revoked();
        var result = link(call(() -> port.download(subject, photo, deadline)), deadline, subject);
        if (!gatewayOrigin.getHost().equalsIgnoreCase(result.url().getHost())
                || httpsPort(gatewayOrigin) != httpsPort(result.url())) throw Fault.unavailable();
        return result;
    }

    private Subject subject(Actor actor, SessionRef ref) {
        if (ref == null || !matches(SHA_256, ref.tokenDigestHex())) throw revoked();
        var subject = call(() -> port.currentSubject(ref)).orElseThrow(ServicePhotoAccess::revoked);
        boolean staff = "staff".equals(actor.audience());
        if (!ref.equals(subject.session()) || !actor.user().equals(subject.user())
                || !actor.audience().equals(subject.audience()) || !matches(APPID, subject.appId())
                || !Objects.equals(staff ? actor.store() : null, subject.store())
                || !Objects.equals(staff ? actor.staff() : null, subject.staff())
                || subject.validUntil() == null || !clock.instant().isBefore(subject.validUntil())) throw revoked();
        return subject;
    }

    private static boolean activeStaff(Actor actor) {
        return "staff".equals(actor.audience()) && canonicalId(actor.store()) && canonicalId(actor.staff())
                && ("merchant_owner".equals(actor.role()) || "store_staff".equals(actor.role()));
    }

    private static boolean sameOrigin(Subject subject, Intent intent) {
        return new Origin(subject.store(), subject.user(), subject.staff(), subject.appId())
                .equals(intent.origin());
    }

    private static boolean sameIntent(Intent before, Intent after) {
        return after != null && before.mediaId().equals(after.mediaId())
                && before.origin().equals(after.origin()) && before.input().equals(after.input())
                && before.issuedAt().equals(after.issuedAt());
    }

    private static boolean valid(Intent intent, Instant now) {
        return intent != null && canonicalId(intent.mediaId()) && intent.origin() != null
                && canonicalId(intent.origin().store()) && canonicalId(intent.origin().user())
                && canonicalId(intent.origin().staff()) && matches(APPID, intent.origin().appId())
                && intent.input() != null && intent.input().purpose() == MediaIntentInput.Purpose.SERVICE_PHOTO
                && intent.state() != null && intent.issuedAt() != null && !intent.issuedAt().isAfter(now);
    }

    private static Instant deadline(Intent intent) {
        return intent.issuedAt().plus(UPLOAD_WINDOW);
    }

    private static boolean pilotedPhoto(MediaIntentInput input) {
        if (input.size() > PILOT_MAX_BYTES) return false;
        return switch (input.mime()) {
            case JPEG -> input.size() >= 3;
            case PNG -> input.size() >= 8;
            case WEBP -> false;
        };
    }

    private static boolean verified(Intent intent, Verification evidence, Instant now) {
        return valid(intent, now) && pilotedPhoto(intent.input())
                && intent.state() == State.VERIFIED && evidence != null
                && evidence.decoded() && evidence.scanPassed()
                && evidence.immutableVersion() != null && !evidence.immutableVersion().isBlank()
                && matches(SHA_256, evidence.sha256()) && evidence.actualMime() == intent.input().mime()
                && evidence.actualBytes() == intent.input().size() && evidence.verifiedAt() != null
                && !evidence.verifiedAt().isBefore(intent.issuedAt()) && !evidence.verifiedAt().isAfter(now)
                && evidence.verifiedAt().isBefore(deadline(intent));
    }

    private static boolean viewable(Subject who, String mediaId, Photo photo, Instant now) {
        if (photo == null || !verified(photo.asset(), photo.evidence(), now)
                || !mediaId.equals(photo.asset().mediaId())) return false;
        var attachment = photo.attachment();
        var service = photo.original();
        if (attachment == null || service == null || !attachment.active()
                || !canonicalId(attachment.attachmentId()) || !mediaId.equals(attachment.mediaId())
                || !mediaId.equals(service.slotMediaId()) || !canonicalId(service.serviceId())
                || !"service_record".equals(attachment.resourceKind())
                || !service.serviceId().equals(attachment.serviceId())
                || !canonicalId(service.orderId()) || !canonicalId(service.petId())
                || !photo.asset().origin().store().equals(attachment.store())
                || !attachment.store().equals(service.store()) || service.state() == null
                || service.resultRevision() < 0 || attachment.slot() == null
                || attachment.slot().group() == null || attachment.slot().side() == null
                || !attachment.slot().equals(service.slot())) return false;
        if ("staff".equals(who.audience())) return who.store().equals(service.store());
        if (!service.customerBound() || !who.user().equals(service.customerUser())
                || !who.user().equals(service.petOwner())) return false;
        return service.state() == ServiceState.COMPLETED
                || service.state() == ServiceState.IN_PROGRESS
                    && (service.resultRevision() == 0 || attachment.slot().side() == Side.BEFORE);
    }

    private Link link(Link issued, Instant deadline, Subject subject) {
        Instant now = clock.instant();
        if (!now.isBefore(subject.validUntil())) throw revoked();
        URI url = issued == null ? null : issued.url();
        if (!secureLink(url) || !deadline.equals(issued.expiresAt()) || !now.isBefore(deadline))
            throw Fault.unavailable();
        return issued;
    }

    private static boolean secureLink(URI url) {
        return url != null && "https".equalsIgnoreCase(url.getScheme()) && url.getHost() != null
                && url.getRawUserInfo() == null && url.getRawFragment() == null
                && httpsPort(url) >= 1 && httpsPort(url) <= 65535;
    }

    private static int httpsPort(URI url) { return url.getPort() == -1 ? 443 : url.getPort(); }

    private static boolean canonicalId(String id) {
        try { Data.id(id); return true; }
        catch (Fault bad) { return false; }
    }

    static void checkMediaReference(String ref) {
        // Frozen MediaId is an opaque string. Only actual V002 IDs can resolve
        // to this lane; do not coerce alternate forms into another resource.
        if (ref == null || ref.codePointCount(0, ref.length()) > 191 || !NON_WS.matcher(ref).find())
            throw Fault.bad();
    }

    private static boolean matches(Pattern pattern, String value) {
        return value != null && pattern.matcher(value).matches();
    }

    private static Fault stateConflict() { return new Fault(409, "STATE_CONFLICT"); }
    private static Fault revoked() { return new Fault(401, "SESSION_REVOKED"); }

    private static <T> T call(Supplier<T> operation) {
        try {
            return operation.get();
        } catch (Fault original) {
            // Do not emit details from storage, scanners or signing dependencies.
            boolean safe = switch (original.status) {
                case 401 -> "SESSION_REVOKED".equals(original.code);
                case 403 -> "ACTION_FORBIDDEN".equals(original.code);
                case 404 -> "NOT_FOUND".equals(original.code);
                case 409 -> Set.of("IDEMPOTENCY_CONFLICT", "STATE_CONFLICT").contains(original.code);
                case 422 -> "BUSINESS_RULE_VIOLATION".equals(original.code);
                case 429 -> "TOO_MANY_REQUESTS".equals(original.code);
                case 503 -> Set.of("DEPENDENCY_UNAVAILABLE", "REQUEST_OUTCOME_UNKNOWN").contains(original.code);
                default -> false;
            };
            throw safe ? new Fault(original.status, original.code) : Fault.unavailable();
        }
    }
}
