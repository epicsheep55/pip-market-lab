"""PIP-460. Structure of an aggregate publication only. No operational verdict."""
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "live33/validation/Review.md": "828a34b1e4f23d92902bca186dceac0db95cf006dcfbd78547006b23e2a9afbc",
    "live33/routing/Review.md": "533a806996e3d7531fc0cecc0f90ad5ed2f08ba81b6dddba79fc337e7d660a98",
    "live33/robustness/Review.md": "d41cf98a39a527df91d4958f8aa83b2a7fcc13dca1955a0655f40b5eb2343ca9",
}
COUNTS = ("candidates", "reports", "omissions", "requested", "complete",
          "now_ms", "fresh_until_ms", "workers", "holds")
FIELDS = frozenset(COUNTS) | {"risk_outage"}


def validate(record):
    if type(record) is not dict or any(type(k) is not str for k in record) or record.keys() != FIELDS:
        return False
    if type(record["risk_outage"]) is not bool:
        return False
    if any(type(record[k]) is not int or record[k] < 0 for k in COUNTS):
        return False
    n, requested, complete = record["candidates"], record["requested"], record["complete"]
    now, deadline = record["now_ms"], record["fresh_until_ms"]
    return (record["workers"] <= 12 and record["reports"] + record["omissions"] == n
            and complete <= requested <= n and now > 0
            and (deadline == 0 if complete == 0 else 0 < deadline <= now + 60_000))


def proof():
    checks = 0

    def require(ok, name):
        nonlocal checks
        if not ok:
            raise ValueError(name)
        checks += 1

    for path, pin in SOURCES.items():
        require(sha256((ROOT / path).read_bytes()).hexdigest() == pin, path)
    base = dict(candidates=3, reports=1, omissions=2, requested=2, complete=1,
                now_ms=100000, fresh_until_ms=160000, workers=12, risk_outage=True, holds=4)

    def trial(expected, **changes):
        require(validate(dict(base, **changes)) is expected, repr(changes))

    trial(True)
    for k in FIELDS:
        require(not validate({key: v for key, v in base.items() if key != k}), "missing " + k)
    for k in COUNTS:
        for value in (True, False, -1, float(base[k]), str(base[k]), None):
            trial(False, **{k: value})
    for value in (0, 1, "false", None):
        trial(False, risk_outage=value)
    for changes in (dict(extra=0), dict(reports=2), dict(omissions=1), dict(workers=13),
                    dict(requested=4), dict(complete=3), dict(complete=0), dict(fresh_until_ms=0),
                    dict(fresh_until_ms=160001), dict(now_ms=0, fresh_until_ms=1)):
        trial(False, **changes)
    trial(True, workers=0, risk_outage=False, holds=0)
    trial(True, candidates=0, reports=0, omissions=0, requested=0, complete=0, fresh_until_ms=0)
    trial(True, complete=0, fresh_until_ms=0)
    trial(True, reports=0, omissions=3, requested=3, complete=3)
    trial(True, fresh_until_ms=99999)
    trial(True, fresh_until_ms=100000)
    trial(True, now_ms=1, fresh_until_ms=1)
    require(not validate(None) and not validate([]), "wrong shape")
    return {
        "checks": checks,
        "decision": "Enforce only the count partitions, worker range, strict types and deadline bounds.",
        "disproof": "A reader check need not send a request. Twelve workers can coexist with missing safety data. A completed pair may already have expired.",
        "next_test": "Evaluate missing safety evidence, risk outage, expiry and independent holds separately before granting any credit.",
        "limits": "A structurally valid record may still have more reader checks than reports. No health, vote approval or provider availability follows.",
    }
