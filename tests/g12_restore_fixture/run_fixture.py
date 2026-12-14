"""Run the synthetic G12 policy review exactly as described in README.

Do not import or run this from a service. Only fixed, fictional inputs exist.
"""
from dataclasses import asdict, replace
from hashlib import sha256
import json
import platform
from pathlib import Path
import importlib.util
import sys

# Continue to work with -I: load exactly the sibling under review instead
# of adding the working directory or broadening the global search path.
spec = importlib.util.spec_from_file_location("newpet_g12_fixture_policy",
                                             Path(__file__).resolve().with_name("policy.py"))
_policy = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = _policy
spec.loader.exec_module(_policy)

Anchor, Binding, Event, Observation, Review, Session, Snapshot = (
    _policy.Anchor, _policy.Binding, _policy.Event, _policy.Observation,
    _policy.Review, _policy.Session, _policy.Snapshot,
)
SOURCE_BASELINE, SOURCE_TREE = _policy.SOURCE_BASELINE, _policy.SOURCE_TREE
evaluate, next_fingerprint, start_fingerprint = (
    _policy.evaluate, _policy.next_fingerprint, _policy.start_fingerprint,
)


def encode_link(*content):
    # Independent construction for these fixed ASCII fixtures. Explicit fixed
    # field order avoids using the validator to generate its own checkpoints.
    payload = json.dumps(list(content), ensure_ascii=True, separators=(",", ":"))
    return sha256(payload.encode("ascii")).hexdigest()


def fixed_records():
    return (
        Binding("sim-user-alex", "owner", "sim-store-a", "active", 1),
        Binding("sim-user-bea", "clerk", "sim-store-a", "active", 1),
        Binding("sim-user-cai", "customer", "sim-store-a", "active", 1),
        Binding("sim-user-dee", "customer", "sim-store-a", "active", 1),
        Binding("sim-user-em", "clerk", "sim-store-a", "active", 1),
        Binding("sim-user-faye", "customer", "sim-store-a", "active", 1),
    )


def fixed_scenario(*, quiet=False):
    epoch, batch = "sim-epoch-new", "sim-batch-01"
    start = fixed_records()
    recovery, frozen, seq = 100, 120, 7
    first = encode_link(
        "g12-model-start-v1", batch, epoch, recovery, seq,
        [(x.subject, x.role, x.store, x.status, x.generation) for x in start],
    )
    changes = (
        # A stable owner with a rotated generation; do not use the old generation
        # even though the name, role, store and active status remain the same.
        (0, 104, "rebind_identity", replace(start[0], generation=2)),
        (1, 105, "disable", replace(start[1], status="disabled", generation=2)),
        (2, 108, "revoke", replace(start[2], status="revoked", generation=2)),
        (3, 113, "rebind", replace(start[3], store="sim-store-b", generation=2)),
        (4, 113, "role_change", replace(start[4], role="owner", generation=2)),
        # At the freeze endpoint is included, since the interval is (restore, freeze].
        (5, 120, "reconfirm", replace(start[5], generation=2)),
    ) if not quiet else ()
    chain, moving, checked = [], first, list(start)
    for index, tick, kind, after in changes:
        before = checked[index]
        seq += 1
        chain.append(Event(batch, epoch, seq, moving, tick, kind, before, after))
        moving = encode_link("g12-model-event-v1", batch, epoch, seq, moving, tick, kind,
                             (before.subject, before.role, before.store, before.status, before.generation),
                             (after.subject, after.role, after.store, after.status, after.generation))
        checked[index] = after
    end = encode_link("g12-model-freeze-v1", batch, epoch, frozen, seq, moving)
    return (
        Anchor(batch, epoch, recovery, frozen, 7, seq, first, end),
        Snapshot(start, tuple(chain), tuple(checked)),
    )


def base_inputs(*, quiet=False):
    anchor, snapshot = fixed_scenario(quiet=quiet)
    owner = Observation("sim-user-alex", "getStaffOrder", "owner", "sim-store-a", "sim-order-01")
    customer = Observation("sim-user-dee", "getOwnOrder", "customer", "sim-store-b", "sim-order-02")
    other_customer = Observation("sim-user-faye", "getOwnOrder", "customer", "sim-store-a", "sim-order-03")
    review = Review("synthetic-recovery-v1", snapshot, ("sim-store-a", "sim-store-b"),
                    (owner, other_customer) if quiet else (owner, customer, other_customer),
                    124, 180)
    session = Session(owner.subject, owner.role, owner.store, 1 if quiet else 2, anchor.epoch,
                      "active", 124, 160, 170)
    return review, session, owner, anchor


def verify_unmutated(before, after):
    if before != after:
        raise AssertionError("fixture inputs or timestamps changed")


def suite():
    review, session, request, anchor = base_inputs()
    quiet_review, quiet_session, quiet_request, quiet_anchor = base_inputs(quiet=True)
    snap = review.snapshot
    m1, m2, m3, m4, m5, m6 = snap.events
    base_observation = "synthetic_observation_match"
    cases = []
    seen = set()

    def expect(case, reason, *, fixture=review, actor=session, row=request,
               trusted=anchor, now=150, match=False):
        input_before = (asdict(fixture) if type(fixture) is Review else None,
                        asdict(actor) if type(actor) is Session else None,
                        asdict(row) if type(row) is Observation else None,
                        asdict(trusted) if type(trusted) is Anchor else None)
        decision = evaluate(fixture, actor, row, anchor=trusted, now=now)
        expected = base_observation if match else "blocked"
        if ((decision.classification, decision.reason) != (expected, reason)
                or decision.read_permit is not False
                or decision.integration_authorized is not False
                or decision.release != "HOLD"):
            raise AssertionError(f"{case}: expected {expected}/{reason}, got {decision}")
        verify_unmutated(input_before, (asdict(fixture) if type(fixture) is Review else None,
                                        asdict(actor) if type(actor) is Session else None,
                                        asdict(row) if type(row) is Observation else None,
                                        asdict(trusted) if type(trusted) is Anchor else None))
        if case in seen:
            raise AssertionError(f"duplicate case name: {case}")
        seen.add(case)
        cases.append((case, decision.classification, decision.reason))

    def snapshot(**changes):
        return replace(review, snapshot=replace(snap, **changes))

    def checkpoint(**changes):
        return replace(anchor, **changes)

    def event_replace(*changes):
        all_events = list(snap.events)
        for pos, change in changes:
            all_events[pos] = change
        return snapshot(events=tuple(all_events))

    # Positives are explicit fictional successes, still HOLD, no permission.
    expect("owner_no_renewal", "no_renewal", match=True)
    expect("one_tick_before_idle_limit", "no_renewal", now=159, match=True)
    expect("one_tick_before_hard_limit", "no_renewal",
           actor=replace(session, idle_until=170), now=169, match=True)
    expect("one_tick_before_review_close", "no_renewal",
           actor=replace(session, idle_until=185, hard_until=190), now=179, match=True)
    expect("review_starts_inclusive", "no_renewal", now=124, match=True)
    new_customer = review.listed_observations[1]
    expect("customer_new_store_confirmed", "no_renewal", row=new_customer,
           actor=replace(session, subject=new_customer.subject, role="customer", store="sim-store-b"), match=True)
    expect("covered_interval_without_events", "no_renewal", fixture=quiet_review,
           actor=quiet_session, row=quiet_request, trusted=quiet_anchor, match=True)
    # Last event occurs at the freeze tick: the new generation, not the old one, is current.
    at_freeze = review.listed_observations[2]
    expect("change_at_freeze_is_included", "no_renewal", row=at_freeze,
           actor=replace(session, subject=at_freeze.subject, role="customer"), match=True)
    expect("same_tick_has_two_ordered_facts", "no_renewal",
           fixture=replace(review, listed_observations=review.listed_observations + (
               Observation("sim-user-em", "getStaffOrder", "owner", "sim-store-a", "sim-order-04"),)),
           row=Observation("sim-user-em", "getStaffOrder", "owner", "sim-store-a", "sim-order-04"),
           actor=replace(session, subject="sim-user-em"), match=True)
    expect("repeat_observation_does_not_touch_expiry", "no_renewal", now=159, match=True)
    expect("fixed_state_order_is_not_event_order",
           "no_renewal", fixture=snapshot(start_bindings=snap.start_bindings[::-1],
                                          confirmed_bindings=snap.confirmed_bindings[::-1]), match=True)

    # Standard negative controls for intentionally inapplicable or expired fixtures.
    expect("missing_review_default_hold", "default_hold", fixture=None)
    expect("wrong_fixture_scope", "default_hold", fixture=replace(review, fixture="not-this-fixture"))
    expect("missing_evidence", "evidence_missing", fixture=replace(review, snapshot=None))
    expect("missing_checkpoint", "evidence_missing", trusted=None)
    expect("invalid_checkpoint_interval", "checkpoint_invalid", trusted=checkpoint(freeze_tick=100))
    expect("invalid_checkpoint_sequence", "checkpoint_invalid", trusted=checkpoint(end_sequence=6))
    expect("unbounded_checkpoint_sequence", "checkpoint_invalid", trusted=checkpoint(end_sequence=140))
    expect("invalid_checkpoint_digest", "checkpoint_invalid", trusted=checkpoint(end_link="not-a-checkpoint"))
    expect("invalid_checkpoint_epoch", "checkpoint_invalid", trusted=checkpoint(epoch="other"))
    expect("missing_store_list", "stores_invalid", fixture=replace(review, known_stores=()))
    expect("repeated_store", "stores_invalid",
           fixture=replace(review, known_stores=("sim-store-a", "sim-store-a")))
    expect("missing_start_bindings", "binding_count", fixture=snapshot(start_bindings=()))
    expect("duplicate_start_binding", "duplicate_binding",
           fixture=snapshot(start_bindings=snap.start_bindings + (snap.start_bindings[0],)))
    expect("duplicate_confirmed_binding", "duplicate_binding",
           fixture=snapshot(confirmed_bindings=snap.confirmed_bindings + (snap.confirmed_bindings[0],)))
    expect("unknown_binding_role", "binding_invalid", fixture=snapshot(confirmed_bindings=(
        replace(snap.confirmed_bindings[0], role="not-known"),) + snap.confirmed_bindings[1:]))
    expect("unknown_binding_store", "binding_invalid", fixture=snapshot(confirmed_bindings=(
        replace(snap.confirmed_bindings[0], store="sim-store-other"),) + snap.confirmed_bindings[1:]))
    expect("snapshot_not_for_expected_start", "start_checkpoint_mismatch",
           fixture=snapshot(start_bindings=(replace(snap.start_bindings[0], generation=2),)
                            + snap.start_bindings[1:]))
    expect("without_events_requires_anchored_head", "end_checkpoint_mismatch", fixture=quiet_review,
           trusted=replace(quiet_anchor, end_link="0"*64), actor=quiet_session, row=quiet_request)
    expect("empty_evidence_does_not_override_nonempty_checkpoint", "coverage", fixture=quiet_review,
           actor=quiet_session, row=quiet_request)
    expect("coverage_missing_tail", "coverage", fixture=snapshot(events=snap.events[:-1]))
    expect("coverage_extra", "coverage", fixture=snapshot(events=snap.events + (m6,)))
    expect("coverage_non_sequence", "coverage", fixture=snapshot(events=list(snap.events)))
    expect("event_different_batch", "event_scope",
           fixture=event_replace((0, replace(m1, batch="sim-batch-02"))))
    expect("event_different_epoch", "event_scope",
           fixture=event_replace((0, replace(m1, epoch="sim-epoch-old"))))
    expect("event_order_gap", "event_continuity",
           fixture=event_replace((0, replace(m1, sequence=m1.sequence + 1))))
    expect("event_duplicate_sequence", "event_continuity",
           fixture=event_replace((1, replace(m2, sequence=m1.sequence))))
    expect("event_wrong_predecessor", "event_continuity",
           fixture=event_replace((3, replace(m4, predecessor=m3.predecessor))))
    expect("event_exactly_at_restore_is_outside", "event_window",
           fixture=event_replace((0, replace(m1, tick=100))))
    expect("event_future_after_freeze", "event_window", fixture=event_replace((5, replace(m6, tick=121))))
    expect("event_time_recedes", "event_window", fixture=event_replace((1, replace(m2, tick=103))))
    expect("event_unknown_kind", "event_kind", fixture=event_replace((0, replace(m1, kind="unknown"))))
    expect("event_outdated_before", "binding_transition",
           fixture=event_replace((1, replace(m2, before=replace(m2.before, generation=3)))))
    expect("event_generation_does_not_advance", "binding_transition",
           fixture=event_replace((1, replace(m2, after=replace(m2.after, generation=1)))))
    expect("event_rebind_does_not_change_store", "binding_transition",
           fixture=event_replace((3, replace(m4, after=replace(m4.after, store="sim-store-a")))))
    expect("event_disable_keeps_active", "binding_transition",
           fixture=event_replace((1, replace(m2, after=replace(m2.after, status="active")))))
    expect("terminal_checkpoint_disagrees", "end_checkpoint_mismatch",
           trusted=checkpoint(end_link="0"*64))
    expect("freeze_extended_without_matching_checkpoint", "end_checkpoint_mismatch",
           trusted=checkpoint(freeze_tick=121))
    expect("confirmed_state_not_at_freeze", "confirmed_binding_mismatch",
           fixture=snapshot(confirmed_bindings=snap.start_bindings))
    expect("confirmed_subject_missing", "confirmed_binding_mismatch",
           fixture=snapshot(confirmed_bindings=snap.confirmed_bindings[:-1]))

    expect("missing_clock", "review_window", now=None)
    expect("untrusted_clock_value", "review_window", now=True)
    expect("before_review_window", "review_window", now=123)
    expect("exact_review_expiry", "review_window", now=180)
    expect("review_before_freeze", "review_window", fixture=replace(review, started_tick=119))
    expect("missing_observation_list", "observation_list",
           fixture=replace(review, listed_observations=()))
    expect("duplicated_observation_list", "observation_list", fixture=replace(
        review, listed_observations=review.listed_observations + (request,)))
    expect("operation_not_a_known_original_order_read", "unknown_observation",
           row=replace(request, operation="list_orders"))
    expect("observation_unknown_role", "unknown_observation", row=replace(request, role="none"))
    expect("observation_unknown_store", "unknown_observation", row=replace(request, store="sim-store-other"))
    expect("not_the_preassigned_observation", "observation_not_listed",
           row=replace(request, order="sim-order-09"))
    expect("unknown_session", "session_invalid", actor=None)
    expect("revoked_session", "session_invalid", actor=replace(session, status="revoked"))
    expect("session_unknown_role", "session_invalid", actor=replace(session, role="none"))
    expect("session_unknown_store", "session_invalid", actor=replace(session, store="sim-store-other"))
    expect("previous_epoch", "epoch_stale", actor=replace(session, epoch="sim-epoch-old"))
    expect("session_expires_at_idle_endpoint", "session_window", now=160)
    expect("session_expires_at_hard_endpoint", "session_window",
           actor=replace(session, idle_until=170), now=170)
    expect("session_ends_before_it_begins", "session_window", actor=replace(session, idle_until=123))
    expect("session_issued_after_observation", "session_window", actor=replace(session, issued_tick=151))
    expect("session_issued_before_freeze", "session_window", actor=replace(session, issued_tick=119))
    expect("session_issued_after_freeze_but_before_review", "session_window",
           actor=replace(session, issued_tick=123))
    expect("unregistered_subject", "subject_inactive", actor=replace(session, subject="sim-user-other"))
    expect("disabled_member_stays_excluded", "subject_inactive",
           actor=replace(session, subject="sim-user-bea", role="clerk"))
    expect("withdrawn_binding_stays_excluded", "subject_inactive",
           actor=replace(session, subject="sim-user-cai", role="customer"))
    expect("earlier_generation_despite_same_store", "binding_mismatch",
           actor=replace(session, generation=1))
    expect("role_no_longer_current", "binding_mismatch", actor=replace(session, role="clerk"))
    expect("old_store_after_rebinding", "binding_mismatch",
           actor=replace(session, subject=new_customer.subject, role="customer", store="sim-store-a"))
    expect("active_but_wrong_observer", "observation_identity", row=new_customer)
    expect("subject_cannot_observe_old_store", "observation_identity", fixture=replace(
        review, listed_observations=(replace(new_customer, store="sim-store-a"),)),
        actor=replace(session, subject=new_customer.subject, role="customer", store="sim-store-b"),
        row=replace(new_customer, store="sim-store-a"))

    # Check that earlier positive observations did not extend the previously
    # supplied session. Two stored expiry bounds remain exactly as constructed.
    if (session.idle_until, session.hard_until) != (160, 170):
        raise AssertionError("session lifetime changed")
    return [{"case": name, "classification": classification, "reason": reason}
            for name, classification, reason in cases]

def dependency_free_fingerprint():
    # The launcher uses -I with -B. Python's isolated mode deliberately
    # excludes the script directory; resolve only this sibling explicitly.
    return "policy.py"


def blocked_runtime_effects():
    """Tripwire for this test runner only, not a sandbox for hostile Python."""
    forbidden_modules = frozenset(("socket", "_socket", "subprocess", "sqlite3", "_sqlite3",
                                   "http", "urllib", "ftplib", "ssl", "ctypes", "winreg"))
    blocked_prefixes = ("socket.", "subprocess.", "ctypes.", "winreg.", "sqlite3.",
                        "os.system", "os.spawn", "os.exec", "os.fork", "os.posix_spawn",
                        "os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.link",
                        "os.symlink", "os.chmod", "os.chown", "open_code")

    def tripwire(event, args):
        if (event == "open" or event.startswith(blocked_prefixes)
                or (event == "import" and args and args[0].split(".")[0] in forbidden_modules)):
            raise AssertionError("isolated fixture attempted an external side effect")

    # Prove the hook was installed before running the suite; a synthetic audit
    # notification is sufficient, without attempting an OS operation.
    sys.addaudithook(tripwire)
    try:
        sys.audit("socket.__new__", None, None, None, None)
    except AssertionError:
        return
    raise AssertionError("fixture tripwire did not activate")


def check_vectors():
    """Compare independent construction to code; never generate policy evidence from it."""
    anchor, snapshot = fixed_scenario()
    if start_fingerprint(anchor, snapshot.start_bindings) != anchor.start_link:
        raise AssertionError("initial checkpoint fingerprint disagrees")
    for first, second in zip(snapshot.events, snapshot.events[1:]):
        if next_fingerprint(first) != second.predecessor:
            raise AssertionError("event predecessor fingerprint disagrees")

def main(argv):
    if list(argv) != ["--self-test"]:
        print(json.dumps({"status": "offline_self_test_required", "read_permit": False,
                          "integration_authorized": False, "release": "HOLD"}))
        return 2
    version = platform.python_version()
    try:
        blocked_runtime_effects()
        check_vectors()
        results = suite()
    except AssertionError as exc:
        print(json.dumps({"status": "fixture_mismatch", "reason": str(exc),
                          "read_permit": False, "integration_authorized": False, "release": "HOLD"}))
        return 1
    positive = sum(x["classification"] == "synthetic_observation_match" for x in results)
    print(json.dumps({"status": "model_only_checks_complete", "positive": positive,
                      "blocked": len(results)-positive, "cases": results,
                      "source_baseline": SOURCE_BASELINE, "source_tree": SOURCE_TREE,
                      "python": version, "fixture_effect_tripwire": "active", "read_permit": False,
                      "integration_authorized": False, "release": "HOLD"}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
