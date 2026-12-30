"""PIP-221. Read-only cross-checks of the saved timing diagnostics and original rules."""
import csv
import datetime
import hashlib
import io
import json
import sys
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
PINS = {
    "../PairResults.json": "392eaec2266152db765ee3dd9c6dbd9d8cb515d03331172a6832bc3760647979",
    "../ResolveResults.json": "5db4dd6e58c0f03945eea5e2b70b0bc3e2ebf52c51384cc5f1ac66b5d8066df9",
    "example/Receipt.json": "c1cd2f29d5ded9ebfac897b4d4284ab9a2033911828bfbfaed737e048b19e815",
    "pair/Receipt.json": "f7b7025d2dc413265a5178a9594408e63196c70cab1877a70af4c62be828d811",
    "Match.json": "219b867d3d2a8f08bf944a2e6968b943c4c80147288a23a2d3496f9549729792",
    "SupplementCheck.json": "666e4d690581796c20dc3192c87542523a7328b94ab77f464be039da61129866",
    "checkpoints/Match.json": "f7716c1fc4b1acfc7a7140c04236e801f83c97c9a280c2eb4ec4c9fe53a91893",
    "tape.py": "96ae7219d7410346de1bc86398d82306d7d519ca3befcd9949f0f9331031c88d",
}
BOOK, PAY, LOT = 40_000_000_000, 4_000_000_000, 3_100_000_000
NAMES = ("BTC", "ETH", "BNB")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned(path, key):
    assert digest(path) == key, path
    return json.loads(path.read_bytes()) if path.suffix == ".json" else None


def records(path):
    return list(csv.DictReader(io.StringIO((HERE / path).read_text("ascii")), strict=True))


def verify_inputs():
    receipts = {name: pinned(HERE / name, key) for name, key in PINS.items()}
    for label, key, table in [("example", "score", "files"), ("pair", "data", "outputs")]:
        folder = HERE / label
        outcome = receipts[label + "/Receipt.json"]
        data = outcome[key]
        lock = pinned(folder / "Seal.json", data["seal"])
        start = pinned(folder / "Started.json", data["start"])
        assert start["seal"] == data["seal"]
        assert lock["at"] < start["at"] < outcome["at"]
        method = lock["method"]
        assert digest(folder / "Design.md") == method["plan" if label == "example" else "independent"]
        program = "example.py" if label == "example" else "dual.py"
        assert digest(folder / program) == method.get("code", method.get("script"))
        for name, sha in data[table].items():
            pinned(folder / name, sha)
    for label, plan in (("Resolve", "UnresolvedPlan.md"), ("Pair", "PairPlan.md")):
        data = receipts["../" + label + "Results.json"]
        lock = pinned(LEAD / (label + "Seal.json"), data.get("lock", data.get("seal")))
        pins = lock["pins"]
        assert digest(LEAD / plan) == pins.get("method", pins["protocol"])
        scripts = pins["scripts"] if label == "Resolve" else {"pair.py": pins["implementation"]}
        for name, sha in scripts.items():
            pinned(LEAD / name, sha)
        for name, sha in data["files"].items():
            pinned(LEAD / name, sha)
    primary = receipts["Match.json"]
    assert primary["ok"] and primary["compared_fields"] == 406420
    for name, meta in primary["tables"].items():
        pinned(HERE / name, meta["independent"])
        pinned(LEAD / name, meta["lead"])
        assert (HERE / name).read_bytes() == (LEAD / name).read_bytes()
    for name, sha, key, files in [
        ("checkpoints", receipts["checkpoints/Match.json"]["ours"], "record", "files"),
        ("draw", receipts["SupplementCheck.json"]["draw"]["sources"][1], "result", "outputs"),
    ]:
        rec = pinned(HERE / name / "Receipt.json", sha)
        for table, sha in rec[key][files].items():
            pinned(HERE / name / table, sha)


def compare():
    same = {}
    for folder, names in [("example", ["Example", "LimitsByMonth"]),
                          ("pair", ["Pair", "Schedule", "SaleLimits"])]:
        for name in names:
            local = HERE / folder / (name + ".csv")
            assert local.read_bytes() == (LEAD / local.name).read_bytes()
            rows = records(local)
            same[name] = {"rows": len(rows), "fields": sum(map(len, rows))}
    trades = [row for row in records("example/Trade.csv") if row["side"] == "sell"]
    remainder = {}
    for orig, r in zip(records("../SellSlice.csv"), trades, strict=True):
        key = r["price"], r["bp"], r["name"]
        basis = int(r["basis"])
        remainder[key] = remainder.get(key, LOT) - basis
        assert remainder[key] >= 0 and (basis * 100) % LOT == 0
        row = [r["price"], r["bp"], r["date"], r["name"], basis * 100 // LOT, r["open_e8"],
               r["price_e8"], basis, r["credit"], r["net"], remainder[key], r["excess"]]
        assert list(orig.values()) == list(map(str, row))
    assert len(remainder) == 18 and not any(remainder.values())
    terms = records("../Terms.csv")
    for orig, r in zip(terms, records("pair/Maxima.csv"), strict=True):
        row = [r[k] for k in "bp symbol block date entry_e8 close_e8 gain_n gain_d".split()]
        assert r["matched_high_days"] == "1"
        row.append(str(int(r["block"] in r["tied_blocks"])))
        assert list(orig.values()) == row
    assert len(terms) == 27 and len(trades) == 30
    return {"byte_identical": same, "fields": sum(v["fields"] for v in same.values()),
            "derived_comparisons": {"SellSlice": len(trades)*12, "Terms": len(terms)*9}}


def cashflows(series, sales, panel, clock, bp):
    start = clock["2021-02-01"]
    opening = {k: panel[k][start].open for k in NAMES}
    left = dict.fromkeys(NAMES, LOT)
    cash = BOOK - 3 * LOT
    def payoff(k, amount, price):
        return amount * price * (10000 - bp)**2 // (opening[k] * 10000**2)
    visited = []
    failures = []
    assert len(series) == 12
    for n, row in enumerate(series, 1):
        month = row["month"]
        assert month == ("2021-%02d" % (n + 1) if n < 12 else "2022-01")
        t = max(i for day, i in clock.items() if day[:7] == month)
        credit = basis = 0
        for trade in sales:
            if trade["date"][:7] != month:
                continue
            when, k = clock[trade["date"]], trade.get("symbol", trade.get("name"))
            amount = int(trade["basis"])
            p = getattr(panel[k][when], trade.get("price", "close"))
            sold = payoff(k, amount, p)
            assert int(trade["credit"]) == sold and int(trade["net"]) == sold - amount
            assert 0 < amount <= left[k] and start <= when <= t
            left[k] -= amount
            basis += amount
            credit += sold
            visited.append(trade["date"])
        cash += credit - PAY
        settled = cash + sum(left.values())
        marked = cash + sum(payoff(k, x, panel[k][t].close) for k, x in left.items())
        failed = cash < 0 or min(settled, marked) < BOOK
        expected = (credit, credit - basis, cash, settled, marked, int(failed), 0)
        assert tuple(int(row[k]) for k in "credit net free settled marked fail excess".split()) == expected
        if failed:
            failures.append(month)
    assert not any(left.values()) and len(visited) == len(set(visited)) == len(sales) == 5
    assert cash == BOOK - 12 * PAY + sum(int(trade["net"]) for trade in sales)
    return {"first_failed": next(iter(failures), None), "full_schedule": not failures,
            "minimum_settled": min(int(r["settled"]) for r in series),
            "minimum_marked": min(int(r["marked"]) for r in series),
            "ending_after_all_debits": cash, "net": cash - BOOK + 12 * PAY,
            "months_with_no_sales": sum(r["credit"] == "0" for r in series)}


def verify_pair(panel, clock):
    result = {}
    for upper in records("pair/Pair.csv"):
        fee = upper["bp"]
        bp = int(fee)
        def select(path, price=None):
            return [r for r in records(path + ".csv") if r["bp"] == fee and r.get("price") == price]
        # The same weighted bound must cover every daily close, including no sale.
        a = F(int(upper["a_num"]), int(upper["a_den"]))
        b = F(int(upper["b_num"]), int(upper["b_den"]))
        bound = F(int(upper["upper_num"]), int(upper["upper_den"]))
        assert a >= b >= 1 and int(upper["excludes"]) == int(bound < PAY)
        whole = F()
        for k in NAMES:
            o = panel[k][clock["2021-02-01"]].open
            by_day = {}
            for date, t in clock.items():
                if "2021-02-01" <= date <= "2022-01-31":
                    w = a if date < "2021-04" else b if date < "2021-05" else 1
                    gain = LOT * (F(panel[k][t].close * (10000 - bp)**2, o * 10000**2) - 1)
                    by_day[date] = w * gain
            assert len(by_day) == 365
            maximum = max(F(), *by_day.values())
            actual = {r["date"] for r in select("pair/SaleLimits") if r["symbol"] == k}
            assert actual == {date for date, v in by_day.items() if v == maximum}
            whole += maximum
        assert whole == (2*(a-b) + 3*(b-1) + 12) * bound
        joint = cashflows(select("pair/Schedule"), select("pair/SaleLimits"), panel, clock, bp)
        assert joint["full_schedule"] == (bp != 50) and (bound < PAY) == (bp == 50)
        joint["upper_per_month_floor"] = bound // 1
        joint["all_daily_closes_ruled_out"] = bound < PAY
        item = {"selected_closes": joint}
        for price in ("high", "close"):
            trades = [r for r in select("example/Trade", price) if r["side"] == "sell"]
            test = cashflows(select("example/Example", price), trades, panel, clock, bp)
            assert test["first_failed"] == ("2021-03" if price == "close" else None)
            item["fixed_" + price] = test
        result[fee] = item
    assert set(result) == {"0", "20", "50"}
    return result


def ordinary():
    periods = {r["period"] for r in records("checkpoints/Starts.csv") if r["months"] == "12"}
    assert len(periods) == 72
    failure = {}
    for p in sorted(periods):
        checks = [r for r in records("checkpoints/Checkpoints.csv") if r["period"] == p]
        assert len(checks) == 12
        failure[p] = next((int(r["k"]) for r in checks if r["deficit"] == "1"), None)
    assert [p for p, k in failure.items() if k is None] == ["2021-02"]
    result = {"first_excluded_month": dict(Counter(str(x) for x in failure.values()))}
    for bp in ("20", "50"):
        def pick(filename, case=None):
            data = {r["period"]: r for r in records(filename) if r["period"] in periods
                    and r["bp"] == bp and r.get("case") == case}
            assert set(data) == periods
            return data
        keep, pay, hold = [pick("Accounts.csv", case) for case in ("keep", "pay", "hold")]
        draw = pick("draw/DrawAccounts.csv")
        success = sorted(p for p in periods if int(hold[p]["net"]) >= 12 * PAY)
        assert success == [f"2020-{i:02d}" for i in range(3, 13)]
        assert all(0 < failure[p] <= 2 for p in success)
        assert max(int(r["net"]) for r in keep.values()) < 12 * PAY
        assert max(int(r["full_paid"]) for r in pay.values()) == 5
        assert max(int(r["met"]) for r in draw.values()) == 5
        assert max(int(draw[p]["met"]) for p in success) == 4
        assert all(int(r["paid"]) == 0 for r in hold.values())
        rolling = [r for r in records("draw/Payments.csv") if r["bp"] == bp and r["period"] == "full"]
        best = max(int(r["delta_paid"]) for r in rolling)
        p = "2021-02"
        result[bp] = {"hold_success": success, "most_full_payments_in_hold_success": 4,
                      "best_rolling_paid": best,
                      "rolling_starts_tied": [r["first"] for r in rolling if int(r["delta_paid"]) == best],
                      "february_2021": {"hold_net": int(hold[p]["net"]), "hold_paid": int(hold[p]["paid"]),
                                        "draw_net": int(draw[p]["net"]), "draw_paid": int(draw[p]["paid"]),
                                        "draw_full": int(draw[p]["met"]), "draw_end": int(draw[p]["end_cash"])}}
    return result


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 with -B -I -S")
    verify_inputs()
    sys.path.insert(0, str(HERE))
    import tape
    dates = {d.isoformat(): i for i, d in enumerate(tape.CLOCK)}
    data = {"check": digest(Path(__file__)), "pins": PINS, "money": "integer millionths of USD",
            "comparisons": compare(), "ordinary": ordinary(), "hindsight": verify_pair(tape.panel(), dates)}
    tape.save("ReleaseCheck.json", data)
