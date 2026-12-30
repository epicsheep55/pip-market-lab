"""PIP-468. Add exactly one previously exposed supplement. No pricing."""
import importlib.util
from pathlib import Path
import json

spec = importlib.util.spec_from_file_location("first_468", Path(__file__).with_name("check.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
require = base.require
DELTA = "progress50/robustness/round61/extension/Delta.csv"
PIN = "b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171"


def adequate(report):
    for w in base.START:
        for feed in base.OTHER:
            r = report[w][feed]
            require(not any(r[k] for k in (
                "prior_close_missing", "stop_mark_references_missing", "exit_open_missing",
                "missing", "affected", "absent_references")), "uncovered hour")


def difference(keys, calendar):
    available = base.masks(keys)
    return base.evaluate(calendar, available, "kucoin", "full")


def check():
    calendar = base.decisions()
    original = base.extract(base.LONG)
    supplement = base.extract(DELTA, PIN)
    require(len(original) == 42792 and len(supplement) == 7832, "file lengths")
    require(original.keys().isdisjoint(supplement), "overlapping supplement")
    require(supplement.keys().isdisjoint(base.extract(base.SHORT)), "overlapping short file")
    both = original.keys() | supplement.keys()
    # Check each schedule independently from all 1,948 potential times per feed.
    # No diagonal references require the extension. Recheck both windows.
    before = base.panels(original, calendar)
    repaired = base.panels(both, calendar)
    diagonal = base.panels(original, calendar, crossed=False)
    adequate(repaired)
    adequate(diagonal)
    summaries = {}
    for window, counts in (("full", (2716, 2484)), ("restart", (812, 890))):
        require(tuple(before[window][f]["missing"] for f in base.OTHER) == counts, window)
        total = sum(r["distinct"] for r in repaired[window].values())
        require(total == (32018 if window == "full" else 8450), "demand")
        summaries[window] = dict(distinct_crossed=total, supplied_by_delta=sum(counts),
                                 missing_after=0, diagonal_missing_before=0)

    # Remove a known required bit at four distinct boundaries in the XRP witness.
    # These are in-memory changes to membership only. No archived value is modified.
    d = base.index("2025-08-04T00:00Z")
    require(calendar["kucoin", d] == ("XRP", 72), "challenge basis")
    tests = {}
    for name, offset, field in (("prior", -1, "prior_close_missing"),
                                ("entry", 1, "stop_mark_references_missing"),
                                ("last_stop", 72, "stop_mark_references_missing"),
                                ("expiry", 73, "exit_open_missing")):
        key = ("binance", "XRP", d + offset)
        require(key in supplement, "missing test input")
        response = difference(both - {key}, calendar)
        require(response["missing"] == 1 and response[field] > 0, name)
        tests[name] = response["affected"]

    # Relabel an interim Binance hour as KuCoin. The source count alone
    # remains unchanged, but one key is duplicated and one required key vanishes.
    target = ("binance", "XRP", d + 12)
    wrong = ("kucoin", "XRP", d + 12)
    require(target in supplement and wrong in original, "counterpart")
    relabeled = [wrong if k == target else k for k in both]
    response = difference(relabeled, calendar)
    require(len(relabeled) == len(both) == len(set(relabeled)) + 1 and
            response["missing"] == 1 and response["stop_mark_references_missing"] > 0,
            "mislabeled feed")
    return dict(supplement=DELTA, sha256=PIN, verified_rows=len(both), conflicts=0,
                crossed=summaries, unused_delta_for_crossed=len(supplement) - 5200,
                removed_hour_affected_signals=tests, mislabeled_feed_missing=response["missing"],
                coverage_only=True, fresh_sale_credit=0)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
