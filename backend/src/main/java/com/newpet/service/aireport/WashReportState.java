package com.newpet.service.aireport;

import java.time.Instant;
import java.util.Objects;
import java.util.UUID;
import java.util.regex.Pattern;

/** Internal aggregate snapshot. This is neither a database mapping nor an HTTP object. */
record WashReportState(Attempt attempt, long revision, Phase phase, HandoffFence fence, Terminal terminal) {
    private static final Pattern ID = Pattern.compile("[1-9][0-9]{0,19}");
    private static final Pattern REF = Pattern.compile("[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,190}");
    private static final int MAX_CONTENT_CODE_POINTS = 100_000;

    enum Phase {
        QUEUED, HANDOFF_FENCED, NEEDS_REVIEW, REVOKED_BEFORE_HANDOFF, REVOKED_AFTER_HANDOFF, FAILED, READY
    }

    record Subject(String storeId, String orderId, String platformUserId) {
        Subject {
            if (!positiveId(storeId) || !positiveId(orderId) || !positiveId(platformUserId))
                throw new IllegalArgumentException("Invalid internal report subject");
        }
    }

    record Grant(String ledgerGrantRef, String issuanceEvidenceRef) {
        Grant {
            requireRef(ledgerGrantRef);
            requireRef(issuanceEvidenceRef);
        }
    }

    record Input(String inputSnapshotRef, String originalConsentEvidenceRef) {
        Input {
            requireRef(inputSnapshotRef);
            requireRef(originalConsentEvidenceRef);
        }
    }

    // The provider request ID is supplied by the server before the first handoff and never changed by recovery.
    record Attempt(Subject subject, long number, UUID requestId, UUID customerActionId, Grant grant, Input input) {
        Attempt {
            Objects.requireNonNull(subject);
            if (number < 1) throw new IllegalArgumentException("Invalid attempt number");
            Objects.requireNonNull(requestId);
            Objects.requireNonNull(customerActionId);
            Objects.requireNonNull(grant);
            Objects.requireNonNull(input);
        }
    }

    record HandoffFence(UUID leaseId, Instant expiresAt) {
        HandoffFence {
            Objects.requireNonNull(leaseId);
            Objects.requireNonNull(expiresAt);
        }

        boolean activeAt(Instant now) {
            return now.isBefore(expiresAt);
        }
    }

    // Only the verifier's narrow evidence reference and a checked report projection can be stored here.
    record Terminal(String evidenceRef, String content) {
        Terminal {
            requireRef(evidenceRef);
            if (content != null && !validContent(content))
                throw new IllegalArgumentException("Invalid report projection");
        }
    }

    WashReportState {
        Objects.requireNonNull(attempt);
        Objects.requireNonNull(phase);
        if (revision < attempt.number()) throw new IllegalArgumentException("Invalid report revision");
        boolean wasFenced = phase != Phase.QUEUED && phase != Phase.REVOKED_BEFORE_HANDOFF;
        if (wasFenced != (fence != null)) throw new IllegalArgumentException("Missing or inconsistent handoff fence");
        if (phase == Phase.READY) {
            if (terminal == null || terminal.content() == null) throw new IllegalArgumentException("Missing ready report");
        } else if (phase == Phase.FAILED) {
            if (terminal == null || terminal.content() != null) throw new IllegalArgumentException("Missing failure proof");
        } else if (terminal != null) {
            throw new IllegalArgumentException("Terminal receipt in nonterminal state");
        }
    }

    WashReportState move(Phase next, HandoffFence nextFence, Terminal evidence) {
        return new WashReportState(attempt, Math.incrementExact(revision), next, nextFence, evidence);
    }

    static boolean validContent(String content) {
        // Avoid scanning an unbounded provider body; one code point occupies at most two UTF-16 units.
        return content != null && content.length() <= 2 * MAX_CONTENT_CODE_POINTS && !content.isBlank()
                && content.codePointCount(0, content.length()) <= MAX_CONTENT_CODE_POINTS;
    }

    static boolean validRef(String ref) {
        return ref != null && REF.matcher(ref).matches();
    }

    static void requireRef(String ref) {
        if (!validRef(ref)) throw new IllegalArgumentException("Invalid opaque evidence reference");
    }

    private static boolean positiveId(String value) {
        return value != null && ID.matcher(value).matches();
    }
}
