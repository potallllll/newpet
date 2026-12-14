"""Pure synthetic policy review. No sessions, orders, evidence files or permits are opened."""
from dataclasses import dataclass
from hashlib import sha256
import json

SOURCE_BASELINE = "25c6ba35e4e41ef6c26ec279ce7323c258f2bdce"
SOURCE_TREE = "f66dc824ec8d60ce2c556d24f6d1f97983a2cb9e"
# Bounds are for the fixture only; they are not release policy or service limits.
MAX_EVENTS = 128
MAX_RECORDS = 32
MAX_INT = 2**63 - 1
MAX_ID = 48
ROLE_OPERATION = {"owner": "getStaffOrder", "clerk": "getStaffOrder", "customer": "getOwnOrder"}
KINDS = ("disable", "revoke", "rebind", "role_change", "rebind_identity", "reconfirm")


@dataclass(frozen=True, slots=True)
class Binding:
    subject: str
    role: str
    store: str
    status: str
    generation: int


@dataclass(frozen=True, slots=True)
class Anchor:
    batch: str
    epoch: str
    recovery_tick: int
    freeze_tick: int
    start_sequence: int
    end_sequence: int
    start_link: str
    end_link: str


@dataclass(frozen=True, slots=True)
class Event:
    batch: str
    epoch: str
    sequence: int
    predecessor: str
    tick: int
    kind: str
    before: Binding
    after: Binding


@dataclass(frozen=True, slots=True)
class Snapshot:
    start_bindings: tuple[Binding, ...]
    events: tuple[Event, ...]
    confirmed_bindings: tuple[Binding, ...]


@dataclass(frozen=True, slots=True)
class Observation:
    subject: str
    operation: str
    role: str
    store: str
    order: str


@dataclass(frozen=True, slots=True)
class Session:
    subject: str
    role: str
    store: str
    generation: int
    epoch: str
    status: str
    issued_tick: int
    idle_until: int
    hard_until: int


@dataclass(frozen=True, slots=True)
class Review:
    fixture: str
    snapshot: Snapshot
    known_stores: tuple[str, ...]
    listed_observations: tuple[Observation, ...]
    started_tick: int
    ends_tick: int


@dataclass(frozen=True, slots=True)
class Decision:
    classification: str
    reason: str
    # A simulated match is never a read permit. No returned subject, token,
    # private data, new idle expiration or mutation is defined by the interface.
    @property
    def read_permit(self) -> bool:
        return False

    @property
    def integration_authorized(self) -> bool:
        return False

    @property
    def release(self) -> str:
        return "HOLD"


class Denial(ValueError):
    """A known fixture validation failure, with a static reason only."""


def require(condition, reason):
    if not condition:
        raise Denial(reason)


def identifier(value, prefix):
    return (type(value) is str and value.startswith(prefix)
            and len(prefix) < len(value) <= MAX_ID and value.isascii()
            and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in value[len(prefix):]))


def integer(value):
    return type(value) is int and 0 <= value <= MAX_INT


def digest(value):
    return (type(value) is str and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def check_binding(value, stores):
    require(type(value) is Binding and identifier(value.subject, "sim-user-")
            and type(value.role) is str and value.role in ROLE_OPERATION
            and type(value.store) is str and value.store in stores
            and type(value.status) is str and value.status in ("active", "disabled", "revoked")
            and integer(value.generation) and value.generation > 0, "binding_invalid")


def check_observation(value, stores, reason):
    require(type(value) is Observation and identifier(value.subject, "sim-user-")
            and type(value.role) is str and value.role in ROLE_OPERATION
            and type(value.operation) is str and value.operation == ROLE_OPERATION[value.role]
            and type(value.store) is str and value.store in stores
            and identifier(value.order, "sim-order-"), reason)


def binding_fields(value):
    return (value.subject, value.role, value.store, value.status, value.generation)


def fingerprint(*fields):
    # Not a signature. Continuity is compared to separately supplied, trusted
    # *synthetic* checkpoint values; a bundle cannot establish its own trust.
    return sha256(json.dumps(fields, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


def start_fingerprint(anchor, bindings):
    return fingerprint("g12-model-start-v1", anchor.batch, anchor.epoch, anchor.recovery_tick,
                       anchor.start_sequence, sorted(binding_fields(v) for v in bindings))


def next_fingerprint(event):
    return fingerprint("g12-model-event-v1", event.batch, event.epoch, event.sequence,
                       event.predecessor, event.tick, event.kind, binding_fields(event.before),
                       binding_fields(event.after))


def binding_map(rows, stores):
    require(type(rows) is tuple and 0 < len(rows) <= MAX_RECORDS, "binding_count")
    by_subject = {}
    for row in rows:
        check_binding(row, stores)
        require(row.subject not in by_subject, "duplicate_binding")
        by_subject[row.subject] = row
    return by_subject


def check_transition(event, current):
    before, after = event.before, event.after
    require(before == current.get(before.subject) and after.subject == before.subject
            and after.generation == before.generation + 1, "binding_transition")
    same_role_store = (before.role, before.store) == (after.role, after.store)
    if event.kind == "disable":
        valid = same_role_store and before.status == "active" and after.status == "disabled"
    elif event.kind == "revoke":
        valid = same_role_store and before.status == "active" and after.status == "revoked"
    elif event.kind == "rebind":
        valid = (before.status == after.status == "active" and before.role == after.role
                 and before.store != after.store)
    elif event.kind == "role_change":
        valid = (before.status == after.status == "active" and before.role != after.role
                 and before.store == after.store)
    else:  # identity rebind/reconfirmation: same synthetic scope, new generation
        valid = same_role_store and before.status == after.status == "active"
    require(valid, "binding_transition")


def checked_bindings(review, anchor):
    snapshot, stores = review.snapshot, review.known_stores
    require(type(anchor) is Anchor and type(snapshot) is Snapshot, "evidence_missing")
    require(identifier(anchor.batch, "sim-batch-") and identifier(anchor.epoch, "sim-epoch-")
            and all(integer(v) for v in (anchor.recovery_tick, anchor.freeze_tick,
                                         anchor.start_sequence, anchor.end_sequence))
            and anchor.recovery_tick < anchor.freeze_tick
            and 0 <= anchor.end_sequence - anchor.start_sequence <= MAX_EVENTS
            and digest(anchor.start_link) and digest(anchor.end_link), "checkpoint_invalid")
    require(type(stores) is tuple and 0 < len(stores) <= MAX_RECORDS
            and all(identifier(v, "sim-store-") for v in stores)
            and len(set(stores)) == len(stores), "stores_invalid")
    current = binding_map(snapshot.start_bindings, stores)
    confirmed = binding_map(snapshot.confirmed_bindings, stores)
    expected_link = start_fingerprint(anchor, snapshot.start_bindings)
    require(expected_link == anchor.start_link, "start_checkpoint_mismatch")
    expected_size = anchor.end_sequence - anchor.start_sequence
    require(type(snapshot.events) is tuple and len(snapshot.events) == expected_size, "coverage")
    last_tick = anchor.recovery_tick
    for sequence, event in enumerate(snapshot.events, anchor.start_sequence + 1):
        require(type(event) is Event and type(event.batch) is str and event.batch == anchor.batch
                and type(event.epoch) is str and event.epoch == anchor.epoch, "event_scope")
        require(integer(event.sequence) and event.sequence == sequence
                and type(event.predecessor) is str and event.predecessor == expected_link,
                "event_continuity")
        require(integer(event.tick) and anchor.recovery_tick < event.tick <= anchor.freeze_tick
                and event.tick >= last_tick, "event_window")
        require(type(event.kind) is str and event.kind in KINDS, "event_kind")
        check_binding(event.before, stores)
        check_binding(event.after, stores)
        check_transition(event, current)
        current[event.after.subject] = event.after
        last_tick = event.tick
        expected_link = next_fingerprint(event)
    # Freeze tick and endpoint number are part of the separately supplied head.
    expected_head = fingerprint("g12-model-freeze-v1", anchor.batch, anchor.epoch,
                                anchor.freeze_tick, anchor.end_sequence, expected_link)
    require(expected_head == anchor.end_link, "end_checkpoint_mismatch")
    require(current == confirmed, "confirmed_binding_mismatch")
    return current


def evaluate(review=None, session=None, observation=None, *, anchor=None, now=None):
    """Decide whether *fictional* data satisfies a bounded review predicate.

    This is not production authentication or a recovery-control decision point.
    Supply the synthetic anchor separately from the snapshot under review.
    Model ticks are supplied explicitly. Inputs are not loaded from users/hosts.
    """
    try:
        require(type(review) is Review and type(review.fixture) is str
                and review.fixture == "synthetic-recovery-v1", "default_hold")
        current = checked_bindings(review, anchor)
        require(all(integer(v) for v in (now, review.started_tick, review.ends_tick))
                and anchor.freeze_tick <= review.started_tick <= now < review.ends_tick,
                "review_window")
        require(type(review.listed_observations) is tuple
                and 0 < len(review.listed_observations) <= MAX_RECORDS, "observation_list")
        for listed in review.listed_observations:
            check_observation(listed, review.known_stores, "observation_list")
        require(len(set(review.listed_observations)) == len(review.listed_observations),
                "observation_list")
        check_observation(observation, review.known_stores, "unknown_observation")
        require(observation in review.listed_observations, "observation_not_listed")
        require(type(session) is Session and identifier(session.subject, "sim-user-")
                and type(session.role) is str and session.role in ROLE_OPERATION
                and type(session.store) is str and session.store in review.known_stores
                and integer(session.generation)
                and identifier(session.epoch, "sim-epoch-")
                and type(session.status) is str and session.status == "active", "session_invalid")
        require(session.epoch == anchor.epoch, "epoch_stale")
        require(all(integer(v) for v in (session.issued_tick, session.idle_until, session.hard_until))
                and review.started_tick <= session.issued_tick <= now
                < session.idle_until <= session.hard_until, "session_window")
        binding = current.get(session.subject)
        require(binding is not None and binding.status == "active", "subject_inactive")
        require((session.role, session.store, session.generation)
                == (binding.role, binding.store, binding.generation), "binding_mismatch")
        require((observation.subject, observation.role, observation.store)
                == (session.subject, session.role, session.store), "observation_identity")
        # Nothing is renewed. The frozen Session came from the caller and
        # no session/clock writer or callback is available here.
        return Decision("synthetic_observation_match", "no_renewal")
    except Denial as exc:
        return Decision("blocked", str(exc))
