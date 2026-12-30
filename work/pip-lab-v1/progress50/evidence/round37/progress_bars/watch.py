"""PIP-361. Three published watch-only intervals, without reading any observations."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
_EVIDENCE = "evidence/round35/Evidence.json"
_STATUS = "evidence/round35/Status.json"
_TESTS = "evidence/round35/Tests.json"
SOURCES = {
    _EVIDENCE: "2f2c8fa1bb1dc6622732762ebfdd7c08227c3923662f9e780acc7499c02b5c34",
    _STATUS: "19c039dfe1dadff25f3dbbfcafc02d7752933e863b041d2504442e8fe72199b5",
    _TESTS: "10c5892923e51b42bd2f73015eb0d2faa2c30d59c0a5562199cde7b6b1ec042e",
}
_ORDER = ("discovery", "diagnosis", "impact")


def _match(obj, **expected):
    for k, value in expected.items():
        if type(obj) is not dict or k not in obj or type(obj[k]) is not type(value) or obj[k] != value:
            raise ValueError("Changed watch-only summary field " + k)


def _read(key):
    path = _ROOT / key
    if not path.is_file() or path.resolve() != path or path.stat().st_size > 65536:
        raise ValueError("Missing public summary")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != SOURCES[key]:
        raise ValueError("Changed public summary")
    return json.loads(raw)


def _summarize(evidence, status, tests):
    _match(tests, task="PIP-353", evidence=SOURCES[_EVIDENCE], status=SOURCES[_STATUS],
           failed=0, verified_trades=0, live_authority=False)
    _match(status, gone=1, n=4, accepted_index=None, accepted_pairs=0, verified_trades=0,
           funded_trial_ready=False, price_pair=False, costs_verified=False,
           synthetic=False, live_authority=False)
    _match(evidence, task="PIP-353")
    _match(evidence["profile_boundary"], transferable=False, verified_trades=0,
           wallet_performance=False, live_authority=False)
    windows = evidence["windows"]
    if set(windows) != {"date_utc", *_ORDER}:
        raise ValueError("Unexpected watch-only window list")
    _match(windows, date_utc="2026-12-29")
    _match(windows["discovery"], utc="22:22–22:29", reviews=41, market_matches=38,
           qualifying=0, selected_exact50=None)
    _match(windows["diagnosis"], utc="22:32–22:37", reviews=30, guard=11, guard_50=6,
           usable=0)
    _match(windows["impact"], utc="22:42–22:52", reviews=56, guard=17, reviews_50=19,
           guard_50=7, guard_50_markets=1, guard_50_repeats=6, usable=0)

    observed, counts = [], {}
    for name in _ORDER:
        record = windows[name]
        start, end = [f"{windows['date_utc']}T{minute}:00Z" for minute in record["utc"].split("–")]
        if datetime.fromisoformat(start) >= datetime.fromisoformat(end) or (
                observed and start < observed[-1]["end"]):
            raise ValueError("Nonpositive or overlapping watch windows")
        observed.append({"start": start, "end": end})
        counts[name] = {k: v for k, v in record.items() if type(v) is int}

    return dict(observed=observed, order=list(_ORDER), counts=counts,
                boundary="UTC, start inclusive and end exclusive",
                reasons=[
                    "These three watch-only windows were already examined. Discovery found "
                    "no qualifying example, and neither diagnostic found a usable pair.",
                    "The seven 50-cent impact checks covered one market. Repeated screens "
                    "cannot substitute for a new signal and a rule-timed sale after costs.",
                    "No verified $8 paper outcome is established in these windows. Gaps, "
                    "pending and reserved periods remain unknown."
                ],
                eligible_as_untouched=False, verified_trades=status["verified_trades"],
                outside_windows="unknown", live_authority=status["live_authority"])


def proof():
    """Return the known windows individually. No inference about other periods."""
    return _summarize(_read(_EVIDENCE), _read(_STATUS), _read(_TESTS))
