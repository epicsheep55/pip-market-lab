"""PIP-335. No-argument retained status and a separate synthetic-only exercise."""
from datetime import datetime, UTC
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
_paths, _write = sys.path[:], sys.dont_write_bytecode
try:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HERE))
    from calculator.freshness import fresh
    from controls.decode import decode
    from fees.votes import passes
    from months.coverage import validate as coverage
    from outliers.selection import select
    from regimes.agreement import validate as agree
    from status.identity import validate as identities, market
finally:
    sys.path[:] = _paths
    sys.dont_write_bytecode = _write

_ORIGINAL = "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178"
_GUARDS = {"complete","no_rotation","reference_only","disarmed_before","disarmed_after"}
_META = _GUARDS | {"kind","start_ms","end_ms","captured_ms","rows","unreadable"}
_FLAGS = {"confirmed","source","same_mint","same_pool","covered"}
_ROW = _FLAGS | {"i","at_ms","market_ms","migration_ms","cycle","asset","pool","dex","votes","veto"}
_START = int(datetime(2026,12,29,22,50,27,tzinfo=UTC).timestamp()) * 1000


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _check(snapshot_bytes, review_bytes, review_ms, kind):
    """Recompute one diagnostic. This interface never awards a step."""
    data, reviewer = decode(snapshot_bytes), decode(review_bytes)
    _require(type(review_ms) is int and 0 < review_ms < 2**53, "Invalid review time")
    _require(set(data) == _META and data["kind"] == kind, "Unexpected source or fields")
    _require(all(data[key] is True for key in _GUARDS)
             and type(data["unreadable"]) is int and data["unreadable"] == 0,
             "Source incomplete or unconfirmed")
    coverage(data)
    _require(data["captured_ms"] <= review_ms, "Review predates sealed observation")
    if kind == "retained":
        _require(data["start_ms"] >= _START, "Historical input excluded")
    rows = data["rows"]
    identities(rows)
    eligible, at_review = [], []
    for row in rows:
        _require(set(row) == _ROW, "Unexpected observation fields")
        _require(all(type(row[k]) is bool for k in _FLAGS) and type(row["dex"]) is str
                 and row["dex"] and row["dex"].strip() == row["dex"], "Unclear market evidence")
        _require(all(row[k] is None or type(row[k]) is int and row[k] > 0
                     for k in ("market_ms","migration_ms")), "Malformed observation time")
        ballot = passes(row)
        ok = market(row) and ballot and fresh(row,row["at_ms"])
        eligible.append(ok)
        at_review.append(ok and fresh(row,review_ms))
    selection = select(eligible,at_review)
    agree(data,sha256(snapshot_bytes).hexdigest(),reviewer,selection,review_ms)
    return selection


def _restrictions():
    return dict(verified_trades=0, live_authority=False, price_pair=False, costs_verified=False)


def exercise(snapshot_bytes, review_bytes, review_ms):
    """Untrusted bytes can produce a visibly synthetic diagnostic only."""
    decision = _check(snapshot_bytes,review_bytes,review_ms,"synthetic")
    return dict(decision, **_restrictions(), synthetic=True,
                matched=decision["accepted_index"] is not None)


def _pinned(path, expected):
    _require(path.resolve() == path and path.is_relative_to(BASE)
             and path.is_file() and path.stat().st_size <= 1048576, "Unavailable evidence")
    raw = path.read_bytes()
    _require(sha256(raw).hexdigest() == expected,"Changed evidence")
    return raw


def _sealed(kind, seal):
    """Allow only the two fixed file pairs, never names supplied in JSON."""
    _require(kind in ("synthetic","retained") and type(seal) is tuple and len(seal) == 3,
             "Two reviewed identities and a review clock are required")
    source_hash, review_hash, review_ms = seal
    _require(type(source_hash) is str and type(review_hash) is str and source_hash != review_hash,
             "Distinct observation and review required")
    if kind == "synthetic":
        a, b = HERE/"SyntheticSnapshot.json", HERE/"SyntheticReview.json"
    else:
        a, b = BASE/"ops/discovery/Snapshot.json", BASE/"ops/discovery/Review.json"
    decision = _check(_pinned(a,source_hash), _pinned(b,review_hash), review_ms, kind)
    return dict(decision, synthetic=kind=="synthetic", reviewed_ms=review_ms, **_restrictions())


def status():
    """Only an independently reviewed operator release can change the local pin."""
    prior = decode(_pinned(BASE/"evidence/round25/Status.json",_ORIGINAL))
    _require(prior["steps"][0]["gone"] == 1 and prior["steps"][0]["n"] == 4
             and not prior["synthetic"] and not prior["verified_trades"]
             and not prior["live_authority"], "Base status needs review")
    output = dict(_restrictions(), synthetic=False, gone=1, n=4, accepted_index=None,
                  reason="No independently pinned discovery", reviewed_ms=None)
    # No client parameter, adjacent file, environment or automatic enrolment.
    # A future external operator release must seal the two exact document
    # SHA-256 values and the review instant, after independently verifying origin.
    operator_release = None
    if operator_release is None:
        return output
    try:
        decision = _sealed("retained",operator_release)
        if decision["accepted_index"] is not None and decision["synthetic"] is False:
            output.update(gone=2, accepted_index=decision["accepted_index"], reviewed_ms=decision["reviewed_ms"],
                          reason="One dated candidate independently confirmed at review")
        else:
            output.update(reason="First match expired" if decision["expired"] else "No match")
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, ArithmeticError):
        output.update(reason="Withheld pending evidence review")
    return output
