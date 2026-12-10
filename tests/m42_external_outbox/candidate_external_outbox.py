"""Default-off test candidate only. Uses frozen Outbox tables in one disposable loopback DB.
Not installed into Spring, not an external adapter, no WeChat input/URL/SDK, no production scheduler.
"""
import hashlib
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from secrets import token_bytes
from threading import Lock

CHANNEL = "wechat_subscribe"
FIXTURE_KIND = "appointment.create"
RETRY_SECONDS = (5, 30, 120, 300, 900, 1800, 3600)
LIMIT = 8


class Kind(StrEnum):
    CONFIRMED = "confirmed"
    NOT_SENT = "definitely_not_sent_retryable"
    UNKNOWN = "unknown"
    NOT_ALLOWED = "definitely_not_allowed"


@dataclass(frozen=True)
class Ticket:
    event_id: int
    recipient_id: int
    key: bytes
    parent_token: bytes
    send_token: bytes
    attempt: int


@dataclass(frozen=True)
class Reply:
    event_id: int
    recipient_id: int
    key: bytes
    kind: Kind


class FakeSender:
    """Memory-only programmable provider. Never accepts URLs or credentials."""
    def __init__(self, replies=()):
        self.replies = list(replies)
        self.calls = []
        self.ready = True
        self._lock = Lock()

    def send(self, ticket):
        with self._lock:
            self.calls.append(ticket.key)
            step = self.replies.pop(0) if self.replies else Kind.UNKNOWN
        if callable(step):
            return step(ticket)
        return Reply(ticket.event_id, ticket.recipient_id, ticket.key, step)


@dataclass
class Admission:
    enabled: bool = False
    exact_grants: set | None = None

    def allows(self, event_id, recipient_id):
        return self.enabled and self.exact_grants is not None and (event_id, recipient_id) in self.exact_grants


def proof_key(row, recipient):
    # Versioned test-only key derived from the durable original event and recipient. No secret or PII.
    h = hashlib.sha256()
    for p in (b"newpet:m42:fixture-external-key:v2", bytes(row["stable_event_key"]),
              str(recipient).encode("ascii"), CHANNEL.encode("ascii")):
        h.update(len(p).to_bytes(4, "big"))
        h.update(p)
    return h.digest()


class LeaseLost(RuntimeError):
    pass


class Candidate:
    def __init__(self, open_db, *, admission=None, sender=None, jitter=None):
        if sender is not None and type(sender) is not FakeSender:
            raise TypeError("only the memory-only FakeSender is accepted")
        self.db = open_db
        self.policy = admission or Admission()
        self.sender = sender
        self.jitter = jitter or (lambda base: 0)

    @contextmanager
    def _tx(self):
        cn = self.db()
        try:
            with cn.cursor() as q:
                q.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                cn.begin()
                yield q
            cn.commit()
        except BaseException:
            cn.rollback()
            raise
        finally:
            cn.close()

    @staticmethod
    def _read(q, stmt, *params):
        q.execute(stmt, params)
        return q.fetchall()

    @classmethod
    def _now(cls, q):
        return cls._read(q, "SELECT UTC_TIMESTAMP(3) n")[0]["n"]

    def _locked(self, q, event_id):
        assert 0 < event_id < 2**64
        p = self._read(q, "SELECT * FROM outbox_event WHERE outbox_event_id=%s FOR UPDATE", event_id)
        if not p:
            return None, None, False
        row = p[0]
        children = self._read(q, "SELECT * FROM outbox_channel_delivery WHERE outbox_event_id=%s FOR UPDATE", event_id)
        if not children:
            return row, None, True
        # Only exactly one child in our fixture domain and of this original kind is managed here.
        # Never take ownership of an existing sender's arbitrary row or a partial multi-channel migration.
        if len(children) != 1:
            return row, None, False
        d = children[0]
        own = (row["event_type"] == FIXTURE_KIND and d["channel_name"] == CHANNEL and
               d["provider_dedup_key"] == proof_key(row, d["recipient_user_id"]))
        return row, d if own else None, own

    def _station_visible(self, q, row, user):
        if row["event_type"] != FIXTURE_KIND:
            return False
        sid = row["subject_id"]
        if not sid.isascii() or not sid.isdigit() or len(sid) > 20 or sid.startswith("0"):
            return False
        found = self._read(q, """
            SELECT m.message_id FROM in_app_message m
            JOIN appointment a ON a.store_id=m.store_id AND a.appointment_id=CAST(%s AS UNSIGNED)
                 AND CAST(a.appointment_id AS CHAR)=%s
            JOIN store_customer c ON c.store_id=a.store_id AND c.customer_id=a.customer_id
                AND c.binding_state='bound' AND c.platform_user_id=m.recipient_user_id
            JOIN platform_user u ON u.platform_user_id=c.platform_user_id AND u.account_status='active'
            JOIN store s ON s.store_id=m.store_id AND s.store_status='active'
            WHERE m.outbox_event_id=%s AND m.store_id=%s AND m.recipient_user_id=%s AND m.message_type=%s
            FOR SHARE
        """, sid, sid, row["outbox_event_id"], row["store_id"], user, FIXTURE_KIND)
        return len(found) == 1

    def _configured(self):
        return self.policy.enabled and self.sender is not None and self.sender.ready

    def admit(self, event_id, recipient):
        """Post-projection handoff. In-app-only worker always gets the original event first."""
        if not self._configured() or not self.policy.allows(event_id, recipient):
            return None
        with self._tx() as q:
            row, d, own = self._locked(q, event_id)
            if not own or row is None:
                return None
            if d:
                return d["channel_delivery_id"] if d["recipient_user_id"] == recipient else None
            # All decisions are rechecked inside the write transaction; the current message must
            # already exist and be visible to the same rightful recipient.
            if (row["delivery_state"] != "delivered" or not self._configured() or
                    not self.policy.allows(event_id, recipient) or not self._station_visible(q, row, recipient)):
                return None
            q.execute("""
               INSERT INTO outbox_channel_delivery(outbox_event_id,recipient_user_id,channel_name,
                    provider_dedup_key,channel_state,created_at)
               VALUES(%s,%s,%s,%s,'ready',UTC_TIMESTAMP(3))
            """, (event_id, recipient, CHANNEL, proof_key(row, recipient)))
            cid = q.lastrowid
            q.execute("""UPDATE outbox_event SET delivery_state='pending',next_attempt_at=UTC_TIMESTAMP(3)
                          WHERE outbox_event_id=%s AND delivery_state='delivered' AND lease_token IS NULL""", (event_id,))
            assert q.rowcount == 1
            return cid

    def _owned_parent_update(self, q, row, d, ticket, state, due):
        # The SQL itself rechecks both tokens and server time, even though both rows are held.
        q.execute("""UPDATE outbox_event p JOIN outbox_channel_delivery q
                           ON q.outbox_event_id=p.outbox_event_id
                       SET p.delivery_state=%s,p.lease_token=NULL,p.lease_until=NULL,p.next_attempt_at=%s
                    WHERE p.outbox_event_id=%s AND p.delivery_state='leased'
                      AND p.lease_token=%s AND p.lease_until>UTC_TIMESTAMP(3)
                      AND q.channel_delivery_id=%s AND q.channel_state='sending' AND q.send_token=%s
                      AND q.attempt_count=%s AND q.provider_dedup_key=%s AND q.recipient_user_id=%s""",
                  (state,due,row["outbox_event_id"],ticket.parent_token,d["channel_delivery_id"],
                   ticket.send_token,ticket.attempt,ticket.key,ticket.recipient_id))
        if q.rowcount != 1:
            raise LeaseLost()

    def _terminal(self, q, row, d, channel_state, outcome, parent_state, now, ticket=None):
        if ticket is None:
            q.execute("""UPDATE outbox_event SET delivery_state=%s,lease_token=NULL,lease_until=NULL
                             WHERE outbox_event_id=%s AND delivery_state=%s AND (lease_token<=>%s)""",
                       (parent_state,row["outbox_event_id"],row["delivery_state"],row["lease_token"]))
            assert q.rowcount == 1 # exact previously locked row
        else:
            self._owned_parent_update(q,row,d,ticket,parent_state,row["next_attempt_at"])
        q.execute("""UPDATE outbox_channel_delivery SET channel_state=%s,send_token=NULL,
                       finished_at=%s,outcome_code=%s WHERE channel_delivery_id=%s
                         AND channel_state=%s AND (send_token<=>%s)""",
                  (channel_state,now,outcome,d["channel_delivery_id"],d["channel_state"],d["send_token"]))
        if q.rowcount != 1:
            raise LeaseLost()

    def _begin(self, event_id):
        if not self._configured():
            return None
        with self._tx() as q:
            row, d, own = self._locked(q, event_id)
            if not own or not d or d["channel_state"] not in ("ready", "retry"):
                return None
            now = self._now(q)
            if row["delivery_state"] != "pending" or row["next_attempt_at"] > now or not self._configured():
                return None
            recipient = d["recipient_user_id"]
            if not self.policy.allows(event_id, recipient) or not self._station_visible(q, row, recipient):
                self._terminal(q, row, d, "skipped", "fixture_no_current_grant", "delivered", now)
                return None
            if d["attempt_count"] >= LIMIT:
                self._terminal(q, row, d, "needs_review", "fixture_budget_exhausted", "needs_review", now)
                return None
            ptoken, stoken = token_bytes(16), token_bytes(16)
            q.execute("""UPDATE outbox_event SET delivery_state='leased',lease_token=%s,lease_until=%s,
                           attempt_count=attempt_count+1 WHERE outbox_event_id=%s AND delivery_state='pending'""",
                      (ptoken, now+timedelta(seconds=30), event_id))
            assert q.rowcount == 1
            q.execute("""UPDATE outbox_channel_delivery SET channel_state='sending',send_token=%s,
                           attempt_count=attempt_count+1,last_attempt_at=%s,outcome_code=NULL
                           WHERE channel_delivery_id=%s AND channel_state IN ('ready','retry')""",
                      (stoken, now, d["channel_delivery_id"]))
            assert q.rowcount == 1
            return Ticket(event_id, recipient, d["provider_dedup_key"], ptoken, stoken, d["attempt_count"]+1)

    @staticmethod
    def _matches(row, d, t, now):
        return (row is not None and d is not None
                and row["delivery_state"] == "leased" and row["lease_until"] > now
                and row["lease_token"] == t.parent_token and d["send_token"] == t.send_token
                and d["channel_state"] == "sending" and d["recipient_user_id"] == t.recipient_id
                and d["provider_dedup_key"] == t.key and d["attempt_count"] == t.attempt)

    def _may_call(self, t):
        # Fresh check before the stub call, without holding a database transaction over a send.
        with self._tx() as q:
            row, d, own = self._locked(q, t.event_id)
            if not own or not self._matches(row, d, t, self._now(q)):
                return False
            return (self._configured() and self.policy.allows(t.event_id, t.recipient_id)
                    and self._station_visible(q, row, t.recipient_id))

    @staticmethod
    def _correlated(t, reply):
        return (isinstance(reply,Reply) and isinstance(reply.kind,Kind)
                and (reply.event_id,reply.recipient_id,reply.key)==(t.event_id,t.recipient_id,t.key))

    def _finish(self, t, received):
        try:
            with self._tx() as q:
                row, d, own = self._locked(q, t.event_id)
                now = self._now(q)
                if not own or not self._matches(row,d,t,now):
                    return False
                result = received.kind if self._correlated(t,received) else Kind.UNKNOWN
                if result == Kind.CONFIRMED:
                    self._terminal(q,row,d,"sent","fixture_confirmed","delivered",now,t)
                elif result == Kind.NOT_ALLOWED:
                    self._terminal(q,row,d,"skipped","fixture_not_allowed","delivered",now,t)
                elif result == Kind.NOT_SENT and t.attempt < LIMIT:
                    base = RETRY_SECONDS[t.attempt-1]
                    j = self.jitter(base)
                    assert isinstance(j,int) and 0 <= j <= base//5
                    self._owned_parent_update(q,row,d,t,"pending",now+timedelta(seconds=base+j))
                    q.execute("""UPDATE outbox_channel_delivery SET channel_state='retry',send_token=NULL,
                                  outcome_code='fixture_definitely_not_sent' WHERE channel_delivery_id=%s
                                    AND channel_state='sending' AND send_token=%s""",
                              (d["channel_delivery_id"],t.send_token))
                    if q.rowcount != 1:
                        raise LeaseLost()
                else:
                    code="fixture_budget_exhausted" if result == Kind.NOT_SENT else "fixture_unknown"
                    self._terminal(q,row,d,"needs_review",code,"needs_review",now,t)
                return True
        except LeaseLost:
            return False

    def run_once(self, event_id):
        t = self._begin(event_id)
        if t is None:
            return None
        if not self._may_call(t):
            self._finish(t,Reply(t.event_id,t.recipient_id,t.key,Kind.NOT_ALLOWED))
            return t
        # The single new claim owns this call; an already-sending ticket cannot be dispatched
        # by this method even after process restart. No fake provider exception is provably not-sent.
        try:
            reply = self.sender.send(t)
        except Exception:
            reply = None
        self._finish(t,reply)
        return t

    def recover(self, event_id):
        """Expired sending intents are ambiguous; do not resend, synthesize ack, or reopen."""
        with self._tx() as q:
            row, d, own = self._locked(q,event_id)
            now = self._now(q)
            if not own or not d or d["channel_state"] != "sending" or row["delivery_state"] != "leased":
                return False
            if row["lease_until"] is None or row["lease_until"] > now:
                return False
            self._terminal(q,row,d,"needs_review","fixture_expired_unknown","needs_review",now)
            return True

    def quiesce(self, event_id):
        """Test-only rollback to station-only for owned never/definitively-not-sent rows when closed.
        Already-sending rows use recover() after expiration; nothing is silently discarded.
        """
        if self._configured():
            return False
        with self._tx() as q:
            row, d, own = self._locked(q,event_id)
            if not own or not d or d["channel_state"] not in ("ready","retry") or row["delivery_state"] != "pending":
                return False
            self._terminal(q,row,d,"skipped","fixture_closed_before_send","delivered",self._now(q))
            return True
