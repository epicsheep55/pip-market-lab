"""PIP-410 synthetic no-fill documentation only. Never infer a fee or a fill."""
from datetime import datetime
import re


_FIELDS = frozenset(("id", "at", "sequence", "side", "submitted", "outcome",
                     "fee_micro", "units", "principal_micro", "evidence"))
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _label(value):
    return type(value) is str and bool(value) and value == value.strip() and value.isprintable()


def audit(records, opening_micro=8_000_000):
    """Validate a single ordered list. Only positive documented fees count as charged.

    An evidence label identifies one event even when several share a document.
    Distinct labels alone cannot authenticate the underlying evidence.
    """
    _require(type(records) is list, "expected event list")
    _require(type(opening_micro) is int and opening_micro >= 0, "invalid opening cash")
    ids, evidence = set(), set()
    previous_at, sequence = "", -1
    cash, charged = opening_micro, 0
    for event in records:
        _require(type(event) is dict and event.keys() == _FIELDS, "unexpected or absent field")
        identity, proof = event["id"], event["evidence"]
        _require(_label(identity) and identity not in ids, "invalid or duplicate event ID")
        _require(_label(proof) and proof not in evidence, "missing or reused event evidence")
        at, seq = event["at"], event["sequence"]
        _require(type(at) is str and _UTC.fullmatch(at), "expected whole UTC seconds")
        datetime.fromisoformat(at)  # reject impossible dates before lexical ordering
        _require(at >= previous_at and type(seq) is int and seq > sequence, "event out of order")
        _require(type(event["side"]) is str and event["side"] in ("buy", "sell"), "unknown side")
        _require(all(type(event[k]) is int and event[k] == 0 for k in ("units", "principal_micro")),
                 "a no-fill event cannot move units or principal")
        sent, outcome, fee = event["submitted"], event["outcome"], event["fee_micro"]
        _require(type(sent) is bool and type(outcome) is str, "ambiguous submission or outcome")
        _require(type(fee) is int and fee >= 0, "unknown or invalid charge")
        if outcome == "veto":
            _require(not sent and fee == 0, "veto must be unsent and free")
        elif outcome == "cancelled":
            _require(fee == 0, "only documented free cancellations are covered")
        elif outcome == "failed":
            _require(sent, "unsubmitted failure")
        else:
            raise ValueError("unsupported outcome")
        _require(fee <= cash, "charge exceeds remaining cash")
        ids.add(identity)
        evidence.add(proof)
        previous_at, sequence = at, seq
        cash -= fee
        charged += fee > 0
    return dict(cash_micro=cash, charged=charged, paid_micro=opening_micro - cash)


def examples():
    """Three invented records with a shared clock and distinct evidence."""
    common = dict(at="2000-02-29T12:00:00Z", units=0, principal_micro=0)
    return [
        dict(**common, id="example-a", sequence=1, side="buy", submitted=False,
             outcome="veto", fee_micro=0, evidence="example-veto"),
        dict(**common, id="example-b", sequence=2, side="sell", submitted=True,
             outcome="cancelled", fee_micro=0, evidence="example-free-cancellation"),
        dict(**common, id="example-c", sequence=3, side="buy", submitted=True,
             outcome="failed", fee_micro=600, evidence="example-fee-only"),
    ]


def tests():
    count = 0

    def verify(rows, cash, charged, paid, opening=8_000_000):
        nonlocal count
        expected = dict(cash_micro=cash, charged=charged, paid_micro=paid)
        if audit(rows, opening) != expected:
            raise AssertionError("incorrect synthetic balance")
        count += 1

    def reject(rows, opening=8_000_000):
        nonlocal count
        try:
            audit(rows, opening)
        except ValueError:
            count += 1
            return
        raise AssertionError("invalid record accepted")

    veto, free, failed = examples()
    verify([], 8_000_000, 0, 0)
    verify(examples(), 7_999_400, 1, 600)
    verify([dict(free, submitted=False)], 0, 0, 0, 0)
    verify([dict(failed, fee_micro=0, sequence=0)], 0, 0, 0, 0)
    verify([failed], 0, 1, 600, 600)
    later = dict(failed, id="example-d", evidence="example-other-fee", sequence=9,
                 at="2000-02-29T12:00:01Z", side="sell", fee_micro=30_000)
    verify([failed, later], 0, 2, 30_600, 30_600)
    reject([failed, later], 30_599)
    reject([failed, dict(later, id=failed["id"])])
    reject([failed, dict(later, evidence=failed["evidence"])])
    reject([veto, dict(free, evidence=veto["evidence"])])
    reject([later, dict(failed, sequence=10)])
    reject([free, veto])
    reject([veto, dict(free, sequence=1)])
    reject([dict(veto, submitted=True)])
    reject([dict(veto, fee_micro=1)])
    reject([dict(free, fee_micro=1)])
    reject([dict(failed, submitted=False)])
    for field in _FIELDS:
        reject([{k: v for k, v in failed.items() if k != field}])
    for change in (
        dict(at="2001-02-29T00:00:00Z"), dict(at="2000-02-29T12:00Z"),
        dict(at="2000-02-29T12:00:00.1Z"), dict(at="2000-02-29T12:00:00+00:00"),
        dict(sequence=-1), dict(sequence=True), dict(side="swap"), dict(id=""),
        dict(evidence=None), dict(evidence=" "), dict(outcome="pending"), dict(outcome=[]),
        dict(submitted=1), dict(units=False), dict(units=-1), dict(principal_micro=1),
        dict(principal_micro=None), dict(fee_micro=None), dict(fee_micro=False),
        dict(fee_micro=-1), dict(fee_micro="600"), dict(extra=0),
    ):
        reject([dict(failed, **change)])
    reject([None])
    reject((veto,))
    reject([], -1)
    reject([], True)
    return count
