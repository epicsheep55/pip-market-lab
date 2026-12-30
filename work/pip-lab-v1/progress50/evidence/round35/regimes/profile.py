"""PIP-353. Read only reviewed lab summaries and the fixed study comparator."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


_ROOT = Path(__file__).resolve().parents[3]
_CATALOG = "evidence/round31/compatibility.py"
_REPORT = "evidence/round31/Evidence.json"
_TESTS = "evidence/round31/Tests.json"
SOURCES = {
    _CATALOG: "1767447f063f6cc5a905bb72137d565dac43c630645b44690d12fede7100b6f1",
    _REPORT: "d420f5e5aab501ddd2a636aabb358e63da7e089bd550a3434eea04704dab2ffb",
    _TESTS: "6befc322583d64a5852db03de764a6a25c78270f95b7575e0be5e1fe8167ad20",
    "evidence/round28/Review.md": "1a042baff2c85cbc6cddba3869ea41fd7969e404e54f0d9dd773404f1cc14c43",
    "evidence/round29/Review.md": "160dc572a50edb3a86a16b4592990c29bc1f739d9ec01b9bfdb1e98396a21ba6",
    "execution/round31/Review.md": "ec78471946876d6d975d6bb2ac722b5656f4db2b6b6af0cc2e107ff5fa640849",
    "execution/round31/quote_guard/Note.md": "54b730f9bf5c82c417ca1b9cf8c583367a3cb6b3f5346e11905a0fbffd8eae63",
    "execution/round31/setup_cost/Note.md": "075863e072ba19607220d7dff1dfbc18a04f2fa4eb6d3eb41a0e2593d26b8d7a",
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _reviewed():
    records = {}
    for name, fingerprint in SOURCES.items():
        path = _ROOT / name
        _require(path == path.resolve() and path.is_relative_to(_ROOT), "Unexpected source path")
        raw = path.read_bytes()
        _require(sha256(raw).hexdigest() == fingerprint, "Review changed source " + name)
        records[name] = raw
    tests, report = json.loads(records[_TESTS]), json.loads(records[_REPORT])
    _require(tests["task"] == "PIP-345" and tests["evidence"] == SOURCES[_REPORT]
             and tests["sources"]["compatibility.py"] == SOURCES[_CATALOG]
             and tests["passed"] == tests["methods"] == 77 and tests["failed"] == 0,
             "Earlier compatibility review incomplete")
    _require(tests["wallet_performance"] is tests["live_authority"] is False
             and tests["verified_trades"] == 0, "Recheck earlier evidence boundary")
    compare = run_path(str(_ROOT / _CATALOG))["compare"]
    for saved in report["comparisons"]:
        left, right = saved["left"], saved["right"]
        _require(saved == dict(left=left, right=right, **compare(left, right)),
                 "Catalog disagrees with reviewed comparison")
    return report, compare


def proof():
    """Describe what remains missing. There is no candidate submission or scoring path."""
    report, compare = _reviewed()
    for prefix in ("practice", "filtered"):
        link = compare(prefix + "_buy", prefix + "_sale")
        _require(link["relation"] == "same_exercise"
                 and {"profile", "refundable_setup", "risk_provenance"} <= set(link["missing"])
                 and "quote_vintage" in link["mismatches"], "Recheck practice scope")
    _require(compare("watch_50", "protected")["relation"] == "unavailable",
             "Protected evidence changed")
    watch, sizing = report["controls"], report["profiles"]["sizing"]
    practice = report["fees"]["practice"]
    _require(watch["watch_only"] and watch["vetoes_50c"] == watch["proposed_50c"] == 19
             and watch["both_risk_yes_50c"] == 0, "Watch evidence changed")
    _require(sizing["synthetic"] and sizing["verified_debits"] == 0
             and report["profiles"]["fixed_50c"]["funded_quotes_verified"] == 0
             and report["calculator"]["fresh_trades"] == 0, "Prior examples need review")
    _require(all(practice[k] is None for k in ("actual_fees", "actual_deposit", "actual_return"))
             and report["regimes"]["transferable"] is False, "Practice evidence changed")
    return {
        "reference_scope": "A completed 50-cent reference exercise can check its own immediate resale lot. It cannot establish a funded-size trial or a timed exit.",
        "retained_reasons": {
            "watch": "All 19 watch proposals at 50 cents had a veto. Reference cash and equity were substituted.",
            "practice": "The two practice pairs used different lots. Both lack actual fees, deposit evidence and funded risk decisions.",
            "simulation": "Modeled profiles and refund examples verify no actual debit or funded quote.",
            "historical": "Replayed bars and overlapping restarts add no fresh observations.",
        },
        "required_match": {
            "profile": "Same decision, actual initial balance, applicable limits, available cash, marked equity, tier, open positions and pending orders.",
            "rule": "Predeclared rule version, signal, roster, market, pool, asset, entry, timed exit and stop terms.",
            "amount": "Exact converted input, bound rate, total debit, minimum lot and matching resale units. Reprice both legs after resizing or conversion changes.",
            "source": "Verified source, route and requested tolerance for the selected profile. A 74 bps public /order screen or 75 bps rehearsal cannot replace a required 75 bps /build preview.",
            "fees": "Independently sourced charges on both legs, setup, reserved deposit, documented returns and net proceeds, each counted once.",
            "clock": "Signal, original requests, receipts, expiry and independent review times. Both quotes at most 60 seconds old and ordered within 12 seconds. Record the actual rule-timed exit separately.",
            "risk": "Fresh matching market and migration evidence, original ballots, 10 of 12 votes, both risk approvals, no veto, stop and equity checks for that decision.",
        },
        "next_condition": "Independently verify one new non-reference paper case at its exact supported size. Withhold trade credit until the prescribed sale and all costs reconcile. A missing exit leaves the debit open.",
        "transferable": False,
        "wallet_performance": False,
        "verified_trades": 0,
        "live_authority": False,
    }
