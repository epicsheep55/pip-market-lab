"""Synthetic reconciliation with an independently retained, read-only receipt."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
source = HERE.parent / "round19/registry.py"
if sha256(source.read_bytes()).hexdigest() != "6a281f35bae6fa5a90d83bfe753a7176236296e9cf3c8fc025bb31177a88972d":
    raise RuntimeError("Unexpected prior registry")
spec = importlib.util.spec_from_file_location("fixture_registry", source)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)
r.HERE = HERE  # This private copy restricts synthetic files to the current round.
Conflict, Reused = r.Conflict, r.Reused


def _receipt(binding, events):
    # Commit to history as well as sequence. Two different sales can both be event 2.
    fields = ["fixture-receipt-v1", r.SERIES, r.j.SLOT, binding.ticket,
              len(events), r.digest(binding.ticket, events)]
    return json.dumps(fields, separators=(",", ":")).encode("ascii")


def snapshot(binding):
    """Export candidate bytes only. Never treat a local export as independent proof."""
    with r.transaction(r.paths(binding.root)) as (db, ids):
        return _receipt(binding, r.checked(db, ids, binding))


def _verified(db, ids, binding, accepted):
    events = r.checked(db, ids, binding)
    if type(accepted) is not bytes or accepted != _receipt(binding, events):
        raise Conflict("Independent receipt missing or different. Reconcile before proceeding.")
    return events


def read(binding, accepted):
    with r.transaction(r.paths(binding.root)) as (db, ids):
        return r.summary(_verified(db, ids, binding, accepted))


def _commit(binding, accepted, label, raw, sale):
    r.require(type(label) is str and re.fullmatch(r"[A-Za-z0-9 _.-]{1,80}", label))
    with r.transaction(r.paths(binding.root)) as (db, ids):
        # Hold the same writer lock for the comparison, stage check and both inserts.
        events = _verified(db, ids, binding, accepted)
        if not sale and events:
            raise Reused("entry already consumed")
        if sale and (len(events)!=1 or events[0][4]!="pending" or events[0][3]!=label):
            raise Reused("no corresponding pending purchase")
        try:
            obj = r.j.parse(raw, sale)
            if sale:
                r.j.no_breach(obj["lows"], events[0][7])
            px, qty, amount = r.j.quote(obj, sale, events[0][8] if sale else None)
            state, reason = ("fixture only" if sale else "pending"), ""
        except (ValueError, RecursionError):
            px = qty = amount = None
            state, reason = ("unresolved" if sale else "rejected"), "invalid or missing observation"
        fingerprint = sha256(raw).hexdigest() if type(raw) is bytes else "absent"
        seq = len(events) + 1
        row = (r.SERIES, r.j.SLOT, seq, label, state, reason, fingerprint, px, qty, amount)
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)", row)
        db.execute("INSERT INTO witness.proofs VALUES(?,?)", (seq, r.digest(binding.ticket, row)))
        return r.summary(r.checked(db, ids, binding))


def enter(binding, accepted, label, raw):
    return _commit(binding, accepted, label, raw, False)


def exit_attempt(binding, accepted, label, raw):
    return _commit(binding, accepted, label, raw, True)
