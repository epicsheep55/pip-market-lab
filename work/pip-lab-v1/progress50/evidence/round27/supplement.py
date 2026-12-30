"""One synthetic paper lot with explicit return times. No publication or execution path."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "round25"
OLD = "1ff7d4dad3df3aeba3e4c3984ba87f74222350a5473817e6f332c56531ac903d"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_sources():
    raw = (BASE / "Tests.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == OLD, "Earlier verification changed")
    for name, expected in json.loads(raw)["sources"].items():
        path = (BASE / name).resolve()
        require(path.is_relative_to(BASE) and hashlib.sha256(path.read_bytes()).hexdigest() == expected,
                "Earlier source changed")


verify_sources()
_paths, _dontwrite = sys.path[:], sys.dont_write_bytecode
try:
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(HERE), str(BASE)]
    import engine
    from contract import REFUND_FIELDS, SEPARATE
    from calculator import timeline
    from controls import bindings
    from fees import claim
    from months import allocation
    from outliers import independent
    from progress_bars import holds
    from regimes import revocation
    from status import movement
finally:
    sys.path[:] = _paths
    sys.dont_write_bytecode = _dontwrite


def _plain(value, depth=0):
    """Accept ordinary in-memory JSON data only. No files, objects or callbacks."""
    require(depth <= 12, "Nested structure beyond this schema")
    if type(value) is dict:
        for key, item in value.items():
            require(type(key) is str, "Object keys must be text")
            _plain(item, depth+1)
    elif type(value) is list:
        for item in value:
            _plain(item, depth+1)
    else:
        require(value is None or type(value) in (str, int, bool), "Invalid value type")


def _calculate(data):
    require(type(data) is dict and set(data) == {"case", "claims", "refunds"}, "Expected one supplement")
    case, claims, refunds = data["case"], data["claims"], data["refunds"]
    require(type(case) is dict and type(refunds) is list and type(claims) is list, "Malformed case")
    require(case["history"] == [] and case["reviews"] == [] and type(case["rows"]) is list
            and len(case["rows"]) == 1, "Single test lot only")
    require(all(type(case[key]) is list and len(case[key]) == 4 and all(item is False for item in case[key])
                for key in ("market", "candidate_rule", "challenges")), "All gate claims must be off")
    rule, row, cutoff = case["rule"], case["rows"][0], case["as_of"]
    require(type(rule["costs"]) is str and rule["costs"].endswith(SEPARATE),
            "Unmarked sale could already include a refund")
    require(row["status"] in ("open","closed"), "One funded purchase required")
    require(all(type(event) is dict and set(event) == REFUND_FIELDS for event in refunds),
            "Unexpected refund fields")
    for event in (row, *refunds):
        key = event["id"]
        require(type(key) is str and key and key.isprintable() and key.strip() == key,
                "Use a visible identifier without surrounding whitespace")
    old = engine.exercise(case)
    require(old["synthetic"] and not old["live_authority"] and old["verified_trades"] == 0,
            "Unexpected credit in base record")
    require(row["exit"] is None or row["entry"] < row["exit"], "Sale must follow purchase")
    timeline.validate(case["rows"], refunds, cutoff)
    bindings.validate(case, refunds)
    deposit = claim.validate(row, case["receipts"], claims)
    cash = movement.reconcile(row, deposit, refunds)
    hold = holds.explain(row, claims, refunds, cash["reserved"], cutoff)
    require(cash["cash"] == old["record"]["cash"] + cash["returned"] and
            cash["reserved"] + cash["returned"] == deposit, "Balance changed outside observed events")
    months = allocation.report(cash["events"], rule["start"], cutoff)
    report = dict(cash, **hold, synthetic=True, live_authority=False, verified_trades=0,
                  completed=old["record"]["completed"], open=old["record"]["open"],
                  refunds=len(refunds), months=months, snapshot=revocation.snapshot(data))
    independent.verify(data, report)
    return report


def exercise(envelope):
    """Return a synthetic report only. Invalid or contradictory records raise ValueError."""
    try:
        _plain(envelope)
        return _calculate(envelope)
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed synthetic supplement") from exc


def compare(previous_snapshot, envelope):
    """Recheck before comparing with a separately retained previous receipt."""
    _plain(previous_snapshot)
    exercise(envelope)
    return revocation.compare(previous_snapshot, envelope)
