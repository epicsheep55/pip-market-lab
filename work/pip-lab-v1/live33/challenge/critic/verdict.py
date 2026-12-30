"""PIP-470. Source-matched benchmark verdicts from the 16 released accounts.

No prices, trades, event deductions or modeled orders. A sign of the difference
between two balances is distinct from either balance beating its own controls.
"""

from collections import Counter
import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
WINDOWS = ("full", "restart")
CHARGES = ("0", "200")
FEEDS = {"K": "kucoin", "B": "binance"}
ORDER = ("KK", "KB", "BK", "BB")
METRICS = ("cash", "daily", "passive")
EDGES = {
    "signal": (("KK", "BK"), ("KB", "BB")),
    "execution": (("KK", "KB"), ("BK", "BB")),
}


def indexed(path, digest, fields):
    raw = (LAB / path).read_bytes()
    assert sha256(raw).hexdigest() == digest, path
    result = {}
    for row in csv.DictReader(StringIO(raw.decode("ascii")), strict=True):
        key = tuple(row[f] for f in fields.split())
        assert key not in result and not int(row["missing"]) and not int(row["unresolved"])
        assert D(row["cash"]) == 8 + D(row["gross"]) - D(row["cost"])
        result[key] = row
    return result


def sign(x):
    return "+" if x > 0 else "-" if x < 0 else "="


def matches(row, controls):
    return all(D(row[k]) == D(controls[k]) for k in ("control", "passive"))


def verify():
    accounts = indexed("live33/ideas/Results.csv",
                       "b752be3aaad1be2ec8c5b1f49641bf42665f84345bc7108394b75fffc3e5e820",
                       "window micro signal execution")
    prior = indexed("relay128/ideas/Accounts.csv",
                    "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a",
                    "window micro feed")
    original = indexed("progress50/ideas/round47/Accounts.csv",
                       "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
                       "window micro feed")
    assert set(accounts) == set(product(WINDOWS, CHARGES, FEEDS.values(), FEEDS.values()))
    assert set(prior) == set(original) == set(product(WINDOWS, CHARGES, FEEDS.values()))
    for key, baseline in prior.items():
        assert matches(baseline, original[key])
        assert D(baseline["outstanding_debit"]) == D(original[key]["outstanding_debit"]) == 0

    beats = Counter()
    changed = {axis: {metric: 0 for metric in METRICS} for axis in EDGES}
    differences = Counter()
    groups = {}
    for w, fee in product(WINDOWS, CHARGES):
        balance, margins = {}, {}
        for path in ORDER:
            s, e = map(FEEDS.get, path)
            row = accounts[w, fee, s, e]
            baseline = prior[w, fee, e]
            assert matches(row, baseline)
            balance[path] = D(row["cash"])
            if s == e:
                assert balance[path] == D(baseline["cash"])
            else:
                # Try mistakenly borrowing the controls for the signal. A sign-only
                # comparison may miss a source mismatch even on all eight crossings.
                wrong = original[w, fee, s]
                for field in ("control", "passive"):
                    suspect = dict(row, **{field: wrong[field]})
                    assert not matches(suspect, baseline)
                    differences["wrong_amounts"] += 1
                    differences["changed_signs"] += int(
                        sign(balance[path] - D(wrong[field])) !=
                        sign(balance[path] - D(baseline[field])))
            margins[path] = {
                "cash": balance[path] - 8,
                "daily": balance[path] - D(baseline["control"]),
                "passive": balance[path] - D(baseline["passive"]),
            }
            beats.update(name for name, value in margins[path].items() if value > 0)
            beats["all_three"] += int(min(margins[path].values()) > 0)

        verdicts = {m: "".join(sign(margins[p][m]) for p in ORDER) for m in METRICS}
        pairwise = {}
        for axis, edges in EDGES.items():
            pairwise[axis] = "".join(sign(balance[a] - balance[b]) for a, b in edges)
            for metric in METRICS:
                changed[axis][metric] += sum(
                    sign(margins[a][metric]) != sign(margins[b][metric]) for a, b in edges)
        assert verdicts == (
            {"cash": "++++", "daily": "+-+-", "passive": "++++"} if w == "full"
            else {"cash": "++--", "daily": "++++", "passive": "++++"})
        assert pairwise == {"signal": "++", "execution": "++" if w == "full" else "+-"}
        groups[w + "/" + fee] = {
            "benchmark_signs": verdicts, "pairwise_cash_signs": pairwise,
            "margins_usd": {p: {m: format(x, "f") for m, x in values.items()}
                            for p, values in margins.items()},
        }
    assert beats == {"cash": 12, "daily": 12, "passive": 16, "all_three": 8}
    assert changed == {"signal": {"cash": 4, "daily": 0, "passive": 0},
                       "execution": {"cash": 0, "daily": 4, "passive": 0}}
    assert differences == {"wrong_amounts": 16, "changed_signs": 0}
    return {
        "accounts": len(accounts), "benchmark_order": list(ORDER),
        "pairwise_order": {axis: [a + "-" + b for a, b in pairs]
                           for axis, pairs in EDGES.items()},
        "strictly_above": dict(beats), "verdict_changes": changed,
        "wrong_signal_controls": dict(differences), "groups": groups,
        "missing": 0, "unresolved": 0, "fresh_sales": 0,
    }


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
