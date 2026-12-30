"""PIP-460. Aggregate-only diagnostic for one independently chosen, completed batch."""
import json
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parent
validate = run_path(str(ROOT / "controls" / "constraints.py"))["validate"]

# No candidate price check was needed during the earlier safety stop.
# No past per-leg deadline, timeout count or number of unrelated holds is assumed.
BASELINE = dict(candidates=3, reports=0, omissions=3, requested=0,
                complete=0, workers=12, risk_outage=True, holds=None)


def assess(record):
    """Do not pass an entire status or candidate records. Unknown fields fail closed."""
    result = dict(state="invalid", fresh=False, technical_pass=False,
                  baseline=BASELINE.copy(), comparison=None, blocks=["invalid"],
                  credit_added=0, verified_trades=0, live_authority=False,
                  patch_effect="unknown", profit=None, market_approval=None)
    if not validate(record):
        return result
    n = record["candidates"]
    count = record["reports"]
    checks = record["requested"]
    pairs = record["complete"]
    fresh = bool(pairs and record["now_ms"] <= record["fresh_until_ms"])
    stops = []
    if not n:
        stops.append("no_candidates")
    else:
        if not count:
            stops.append("no_reports")
        elif record["omissions"]:
            stops.append("partial_reports")
        if not checks:
            stops.append("no_checks")
        elif not pairs:
            stops.append("no_pair")
        elif not fresh:
            stops.append("expired")
    if record["workers"] != 12:
        stops.append("workers")
    if record["risk_outage"]:
        stops.append("risk_outage")
    if record["holds"]:
        stops.append("independent_holds")
    first = stops[0] if stops else "pass"
    if first in ("workers","risk_outage","independent_holds"):
        first = "blocked"
    # Compare documented counts, not inferred provider calls or event rates.
    # A fall in omissions with fewer candidates does not establish recovery.
    comparison = dict(
        reports=[count,n], omissions=record["omissions"],
        requested=checks, complete=pairs, workers=record["workers"],
        safety_returned=bool(count), all_reported=bool(n and count==n),
        risk_outage_cleared=not record["risk_outage"],
        candidate_reader_reached=bool(checks), pair_recorded=bool(pairs),
        denominator_changed=n != BASELINE["candidates"],
        remaining_ms=record["fresh_until_ms"]-record["now_ms"] if pairs else None,
        holds=record["holds"])
    return dict(result, state=first, technical_pass=not stops, blocks=stops,
                comparison=comparison, fresh=fresh)


def decode(raw):
    """Reject duplicate or unexpected keys. Never echo an untrusted payload."""
    if type(raw) is not bytes or len(raw)>2048:
        return None
    def unique(entries):
        out = dict(entries)
        if len(entries)!=len(out):
            raise ValueError("repeated field")
        return out
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        return None


if __name__ == "__main__":
    import sys
    print(json.dumps(assess(decode(sys.stdin.buffer.read(2049))), sort_keys=True))
