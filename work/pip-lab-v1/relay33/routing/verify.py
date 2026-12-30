"""PIP-453. Reconcile the two switched-ledger reads without quoting or trading."""
from collections import Counter
from csv import DictReader
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "relay128/ideas"
SEAL = "9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974"


def read(path):
    assert path == path.resolve() and path.is_file() and 0 < path.stat().st_size < 500_000
    return path.read_bytes()


def verify_archive():
    raw = read(ARCHIVE / "Result.json")
    assert sha256(raw).hexdigest() == SEAL
    receipt = json.loads(raw)
    assert receipt["id"] == "PIP-440" and receipt["missing"] == receipt["unresolved"] == 0
    assert receipt["verified"] == {"Accounts": 8, "Reviews": 9744, "Sales": 564}
    assert receipt["entry_delay_hours"] == 1 and receipt["accepted_for_live_use"] is False
    for name in ("Plan.md", "Agreement.json", "Reviews.csv", "Sales.csv", "critic/Reviews.csv", "critic/Sales.csv"):
        assert sha256(read(ARCHIVE / name)).hexdigest() == receipt["files"][name]
    return {(r["window"], r["micro"], r["feed"]): r["sales"] for r in receipt["case_results"]}


def lineage(records):
    """One decision can obstruct several later purchases. Follow decreasing times."""
    rows = {r["decision"]: r for r in records}
    assert len(rows) == len(records)
    busy = [r for r in records if r["reason"] == "busy"]
    direct, first, ends, depths = Counter(), Counter(), Counter(), Counter()
    for start in busy:
        direct[start["blocker_decision"]] += 1
        row, steps = start, 0
        while row["reason"] == "busy":
            # Here every earlier holding was itself a one-sided purchase.
            # A missing record or jointly held purchase invalidates that claim.
            previous = rows[row["blocker_decision"]]
            assert previous["decision"] < row["blocker_entry"] <= row["decision"] <= row["blocker_exit"]
            buyer = "kucoin" if row["kind"] == "binance_only" else "binance"
            assert previous["kind"] == buyer + "_only"
            assert previous[buyer + "_symbol"] == row["blocker_symbol"]
            steps += 1
            row = previous
        assert row["reason"] in ("blank", "close")
        first[row["decision"]] += 1
        ends[row["reason"]] += 1
        depths[str(steps)] += 1
    assert direct.total() == first.total() == ends.total() == depths.total() == len(busy)
    same = sum(r["kucoin_symbol"] == r["binance_symbol"] for r in busy)
    assert all(r["kucoin_symbol"] != r["binance_symbol"] for r in records if r["reason"] != "busy")
    return {
        "busy_same_nominee": same, "busy_different_nominee": len(busy) - same,
        "unique_blocking_purchases": len(direct), "blocked_more_than_once": sum(n > 1 for n in direct.values()),
        "unique_first_splits": len(first),
        "first_split_reasons": dict(Counter(rows[t]["reason"] for t in first)),
        "busy_endpoints_by_first_reason": dict(ends), "links_followed": dict(depths),
    }


def result():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Python 3.12 with assertions required")
    sales = verify_archive()
    owners = json.loads(read(HERE / "Owners.json"))
    assert len(owners) == len({r["file"] for r in owners}) == 3
    assert {r["id"] for r in owners} == {"routing", "barriers", "critic"}
    assert all(r["task"].strip() and read(HERE / r["file"]) for r in owners)
    lead = run_path(str(HERE / "barriers/trace.py"))["compute"]()
    rows = list(DictReader(StringIO(read(HERE / "barriers/Trace.csv").decode("utf-8"))))
    assert rows == lead["trace"]
    by_window = {}
    charged = {}
    for count in lead["counts"]:
        window, fee = count["window"], count["micro"]
        assert (window, fee) not in charged and fee in ("0", "200")
        subset = [r for r in rows if r["window"] == window and r["micro"] == fee]
        assert len(subset) == count["different_coin"] + count["kucoin_only"] + count["binance_only"]
        assert count["reviews"] == len(subset) + count["neither"] + count["same_coin"]
        assert count["unlinked_busy"] == 0
        for feed in ("kucoin", "binance"):
            assert sum(count[feed + "_reasons"].values()) == count[feed + "_only"]
            assert count["same_coin"] + count["different_coin"] + count[feed + "_only"] == sales[window, fee, feed]
        charged[window, fee] = [{k: v for k, v in r.items() if k != "micro"} for r in subset]
        summary = {k: v for k, v in count.items() if k not in ("micro", "window")}
        summary["lineage"] = lineage(subset)
        assert summary == by_window.setdefault(window, summary)
    assert set(by_window) == {"full", "restart"} and len(charged) == 4
    for window in by_window:
        assert charged[window, "0"] == charged[window, "200"]
    independent = run_path(str(HERE / "critic/check.py"))["check"]()
    reconcile(by_window, independent)
    proofs = ("Review.md", "Owners.json", "verify.py", "barriers/trace.py", "barriers/Trace.csv",
              "critic/Challenge.md", "critic/check.py")
    return {
        "id": "PIP-453", "source_result_sha256": SEAL, "per_fee_setting": by_window,
        "same_mismatches_across_fees": True, "independent_both_fees": independent,
        "fresh_sales": 0, "trade_authority": False,
        "proof_sha256": {p: sha256(read(HERE / p)).hexdigest() for p in proofs},
    }


def reconcile(primary, check):
    assert check["sales"] == 564 and check["reviews"] == 9744 and check["missing_links"] == 0
    for window, row in primary.items():
        for fee in ("0", "200"):
            cases = [check["by_case"][f"{window}|{feed}|{fee}"] for feed in ("kucoin", "binance")]
            assert sum(c["blockers"] for c in cases) == row["lineage"]["unique_blocking_purchases"]
            assert sum(c["busy_different"] for c in cases) == row["lineage"]["busy_different_nominee"]
            for feed, c in zip(("kucoin", "binance"), cases, strict=True):
                assert c["one_sided"] == row[feed + "_only"]
                assert all(c.get(k, 0) == n for k, n in row[feed + "_reasons"].items())
    for source, target in (("same_coin", "paired_same"), ("different_coin", "paired_different"),
                           ("linked_busy", "busy")):
        assert 2 * sum(row[source] for row in primary.values()) == check[target]
    for reason in ("busy", "blank", "close"):
        assert 2 * sum(row[feed + "_reasons"][reason] for row in primary.values()
                       for feed in ("kucoin", "binance")) == check[reason]
    assert 2 * sum(row["lineage"]["busy_different_nominee"] for row in primary.values()) == check["busy_different"]
    assert check["one_sided"] == check["busy"] + check["blank"] + check["close"]
    assert check["sales"] == check["one_sided"] + 2 * (check["paired_same"] + check["paired_different"])


if __name__ == "__main__":
    expected = (json.dumps(result(), sort_keys=True, indent=2) + "\n").encode()
    assert read(HERE / "Result.json") == expected
    print("PIP-453 verified. Per fee, 78 full and 16 restart one-sided purchases. All 39 and 7 busy labels linked.")
