"""One separately retained in-memory holder per synthetic operator assignment."""
from dataclasses import dataclass, replace
from hashlib import sha256
import importlib.util
from pathlib import Path
import re
from threading import Lock
import uuid

HERE = Path(__file__).resolve().parent
source = HERE.parent/"round20/reconcile.py"
if sha256(source.read_bytes()).hexdigest() != "cee4ffc700275bfa2b22249e58685c8462788ab6bb970a044a528b2d299384c4":
    raise RuntimeError("Unexpected prior reconciliation code")
spec = importlib.util.spec_from_file_location("receipt_check", source)
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)
r = prior.r
r.HERE = HERE  # Temporary fixtures stay in this round.
snapshot, Conflict, Reused = prior.snapshot, r.Conflict, r.Reused


@dataclass(frozen=True)
class _Reservation:
    key: str
    row: tuple
    expected: bytes
    started: bool = False


@dataclass(frozen=True)
class _State:
    accepted: bytes
    ticket: _Reservation | None = None


class Holder:
    """Model trusted custody. Recreating a lost holder from local files is unsafe."""
    __slots__ = ("_lock","_state")

    def __init__(self, accepted):
        r.require(type(accepted) is bytes and 0 < len(accepted) < 1024)
        self._lock = Lock()
        self._state = _State(accepted)

    @property
    def pending(self):
        slot = self._state.ticket
        return slot.key if slot else None

    @property
    def accepted(self):
        return self._state.accepted


def _clear(holder, receipt):
    r.require(holder.pending is None and type(receipt) is bytes and receipt == holder.accepted)


def read(binding, holder, receipt):
    r.require(type(holder) is Holder)
    with holder._lock:
        _clear(holder, receipt)
        return prior.read(binding, receipt)


def _event(events, label, raw, sale):
    r.require(type(label) is str and re.fullmatch(r"[A-Za-z0-9 _.-]{1,80}",label))
    r.require(type(sale) is bool)
    if not sale and events:
        raise Reused("entry already consumed")
    if sale and (len(events)!=1 or events[0][4]!="pending" or events[0][3]!=label):
        raise Reused("no corresponding pending purchase")
    try:
        obj = r.j.parse(raw, sale)
        if sale:
            r.j.no_breach(obj["lows"],events[0][7])
        px, qty, value = r.j.quote(obj, sale, events[0][8] if sale else None)
        state, reason = ("fixture only" if sale else "pending"), ""
    except (ValueError,RecursionError):
        px = qty = value = None
        state, reason = ("unresolved" if sale else "rejected"), "invalid or missing observation"
    fingerprint = sha256(raw).hexdigest() if type(raw) is bytes else "absent"
    return (r.SERIES,r.j.SLOT,len(events)+1,label,state,reason,fingerprint,px,qty,value)


def reserve(binding, holder, receipt, label, raw, sale=False):
    """Fix the exact event and predicted receipt without writing either local file."""
    r.require(type(holder) is Holder)
    with holder._lock:
        _clear(holder, receipt)
        with r.transaction(r.paths(binding.root)) as (db, ids):
            events = prior._verified(db, ids, binding, receipt)
            row = _event(events, label, raw, sale)
            expected = prior._receipt(binding, events+[row])
        ticket = _Reservation(uuid.uuid4().hex, row, expected)
        holder._state = _State(receipt, ticket)
        return ticket.key


def _ticket(holder, key):
    slot = holder._state.ticket
    r.require(slot is not None and type(key) is str and slot.key == key)
    return slot


def apply(binding, holder, key):
    """Mark started before local mutation. A failed or interrupted write cannot retry."""
    r.require(type(holder) is Holder)
    with holder._lock:
        slot = _ticket(holder, key)
        r.require(not slot.started)
        holder._state = _State(holder.accepted, replace(slot, started=True))
        with r.transaction(r.paths(binding.root)) as (db, ids):
            prior._verified(db, ids, binding, holder.accepted)
            db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)", slot.row)
            db.execute("INSERT INTO witness.proofs VALUES(?,?)",
                       (slot.row[2], r.digest(binding.ticket,slot.row)))
            events = prior._verified(db, ids, binding, slot.expected)
            return dict(r.summary(events), state="reserved", credit=None)


def confirm(binding, holder, key, receipt):
    """Release only after the candidate, predicted outcome and both local files agree."""
    r.require(type(holder) is Holder)
    with holder._lock:
        slot = _ticket(holder, key)
        r.require(slot.started and type(receipt) is bytes and receipt == slot.expected)
        with r.transaction(r.paths(binding.root)) as (db, ids):
            prior._verified(db, ids, binding, receipt)
        holder._state = _State(receipt)
        return receipt
