"""Review the return calculator's frozen choices, booked sales and attribution."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from overlap import BASE, WEEK, later, model_names, preflight, read_lists, sha, slots, support

getcontext().prec = 55
C = HERE / "calculator"
PRIOR = HERE.parent / "round5/calculator"
FIXED = {
    BASE / "support/Earlier.csv": "1d497cfd201e83c4acdea9233f106a984717a86ff7e6e65e4026689610f33cae",
    C / "Choices.csv": "2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    C / "Later.csv": "894738c23e8dd2aeb57acd5db0962e225028824035691c296d9bfab5b6bafe97",
    PRIOR / "Sales.csv": "821cc2fca4fd0c375f62f3a69b01c954b66dc04860123d913a98a11243e60849",
    PRIOR / "Accounts.csv": "e6c1e5a369c0dc6331c27e0408c57cff79d0be33dce10c194332432b30915f0d",
}
RULES = ("weekly", "confirmed", "plurality")
PERIODS = ("early", "later", "recent")
FEES = ("0", "200", "310", "3100")
KEYS = list(product(PERIODS, RULES, FEES))
TX = "decision symbol entry exit reason units buy sell debit credit net settled".split()


def rows(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def check_choices():
    for path in list(FIXED)[:3]:
        assert sha(path) == FIXED[path]
    dts, data = later()
    early = slots("2024-07-08", 1528)
    raw = read_lists(BASE / "support/Earlier.csv", {"original", WEEK, *model_names(data)}, early)
    archived = json.loads((HERE.parent / "calculator/transfer/Checks.json").read_bytes())
    for name in ("original", WEEK):
        assert hashlib.sha256(",".join(raw[name]).encode("ascii")).hexdigest() == archived["nominations_sha256"]["early"][name]
    expected = []
    for period, clock, matrix in (("early", early, raw), ("later", dts, data)):
        pair = support(matrix)
        expected.extend(dict(period=period, decision_utc=dt, weekly=matrix[WEEK][i],
                             confirmed=pair["confirmed"][i], plurality=pair["plurality"][i])
                        for i, dt in enumerate(clock))
    assert len(expected) == 3584 and expected == list(rows(C / "Choices.csv"))
    summary = json.loads((HERE / "Overlap.json").read_bytes())
    assert sha(HERE / "overlap.py") == summary["code"]
    preview = json.loads(json.dumps(preflight(data)))
    assert preview == summary["preflight"] and not preview["at_least_95"]
    import review
    existing, _ = review.choices.index()
    batch = review.choices.parse(review.choices.read(C / "Later.csv"), existing)
    assert set(batch) == {"confirmed", "plurality"}
    for k,v in review.pairs(batch, existing).items():
        assert not v["related"] and v["nearest"]["status"] == "distinct"
        assert batch[k] == {(i, row[k]) for i, row in enumerate(expected[len(early):]) if row[k]}
    print("3,584 dated choices matched across three columns. All 51 overlap checks cleared.")
    return {(row["period"], row["decision_utc"]): row for row in expected}


def key(r):
    return r["period"], r["strategy"], r["micro"]


def verify_table(choices):
    for file, pin in FIXED.items():
        assert sha(file) == pin
    weekly = {(r["period"], r["micro"]): r for r in rows(PRIOR / "Accounts.csv") if r["strategy"] == "usual"}
    archive = {k: [] for k in weekly}
    for r in rows(PRIOR / "Sales.csv"):
        if r["strategy"] == "usual":
            archive[r["period"], r["micro"]].append(r)
    summaries = list(rows(C / "Accounts.csv"))
    totals = {key(r): r for r in summaries}
    assert len(summaries) == len(totals) == 36 and set(totals) == set(KEYS)
    ledger = {k: [] for k in KEYS}
    for t in rows(C / "Sales.csv"):
        ledger[key(t)].append(t)
    for k in KEYS:
        period, name, micro = k
        ref = weekly[period, micro]
        lots, report = ledger[k], totals[k]
        assert int(report["sales"]) == len(lots) and report["missing"] == report["unresolved"] == "0"
        assert D(report["usual"]) == D(ref["cash"]) and D(report["passive"]) == D(ref["passive"])
        if name == "weekly":
            for r,t in zip(lots, archive[period, micro], strict=True):
                assert [r[col] for col in TX[:5]] == [t[col] for col in TX[:5]]
                assert all(D(r[col]) == D(t[col]) for col in TX[5:])
        cash = [D(8)]
        by_coin, gains = Counter(), []
        fixed = D(micro) / 1000000
        last = ""
        for t in lots:
            decision, s, at, end, why = (t[k] for k in TX[:5])
            assert choices["early" if period == "early" else "later", decision][name] == s
            assert last < decision < at <= end
            d, e, x = map(datetime.fromisoformat, (decision, at, end))
            assert d + timedelta(hours=1) == e and x <= e + timedelta(hours=24)
            assert why == ("stop" if x < e + timedelta(hours=24) else "time")
            if period == "recent":
                assert decision >= "2026-08-01T00:00Z"
            assert end < ("2025-07-25T00:00Z" if period == "early" else "2026-12-28T00:00Z")
            q, buy, sell, debit, credit, pnl, settled = map(D, (t[col] for col in TX[5:]))
            assert D(".42") <= q * buy < debit <= min(D(".62"), cash[-1] / 10)
            assert q * buy * D("1.001") + fixed == debit and q * sell * D(".999") - fixed == credit
            assert credit - debit == pnl and cash[-1] + pnl == settled
            by_coin[s] += pnl
            cash.append(settled)
            gains.append(pnl)
            last = end
        assert D(report["cash"]) == cash[-1] == 8 + sum(by_coin.values())
        assert D(report["no_best"]) == cash[-1] - max([D(0), *gains])
        assert D(report["no_asset"]) == cash[-1] - max([D(0), *by_coin.values()])
        assert D(report["drawdown"]) == max(c - min(cash[i:]) for i,c in enumerate(cash))
        assert int(report["stops"]) == sum(t["reason"] == "stop" for t in lots)
        assert int(report["positive"]) == sum(v > 0 for v in gains)
    print(f"Reconciled 36 accounts, {sum(map(len, ledger.values()))} sales and {sum(map(len, archive.values()))} prior weekly controls.")
    return ledger


def describe(choices, ledger):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow("period micro weekly_count weekly_net supported_count supported_net unsupported_count unsupported_net confirmed_count confirmed_net retained previously_supported_skipped new_count new_net".split())
    for period, micro in product(PERIODS, ("0", "200")):
        def booked(name):
            return {(r["decision"], r["symbol"]): D(r["net"]) for r in ledger[period, name, micro]}
        original, changed = map(booked, ("weekly", "confirmed"))
        source = "early" if period == "early" else "later"
        supported = {k:v for k,v in original.items() if choices[source, k[0]]["confirmed"] == k[1]}
        unsupported = {k:v for k,v in original.items() if k not in supported}
        new = {k:v for k,v in changed.items() if k not in original}
        shared = set(original) & set(changed)
        assert shared <= set(supported) and sum(supported.values()) + sum(unsupported.values()) == sum(original.values())
        assert len(new) + len(shared) == len(changed)
        writer.writerow([period, micro, len(original), sum(original.values()), len(supported), sum(supported.values()),
                         len(unsupported), sum(unsupported.values()), len(changed), sum(changed.values()),
                         len(shared), len(supported)-len(shared), len(new), sum(new.values())])
    return out.getvalue()


if __name__ == "__main__":
    checks = check_choices()
    if sys.argv[1:] != ["--choices"]:
        report = describe(checks, verify_table(checks))
        dest = HERE / "Attribution.csv"
        if sys.argv[1:] == ["--save"]:
            with dest.open("x", encoding="utf-8", newline="") as f:
                f.write(report)
        assert dest.read_text(encoding="utf-8") == report
        print(report)
