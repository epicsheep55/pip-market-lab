"""Trace one PIP-440 decision through booked sales and compare PIP-434 receipts."""
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
IDEAS = LAB / "relay128/ideas"
RECEIPTS = LAB / "progress50/execution/round62/Receipts.csv"
PINS = {
    IDEAS / "Accounts.csv": "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a",
    IDEAS / "Reviews.csv": "5dd30e39bbde5016ac1f39d1f66bd89f7f40b93840be47cfeda3f4bb1ab17726",
    IDEAS / "Sales.csv": "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f",
    IDEAS / "Stops.csv": "23611b1c23473795ea9073ef25fd42892d965faffe2c9b47aa95fb623b0a29ab",
    IDEAS / "breadth/Schedule.csv": "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
    RECEIPTS: "255871e1e22e78a2aa483e5364a561fffa8f724327251b4368515cef053961c3",
}
D = "2025-10-08T18:00Z"
START = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}
LAST = "2026-11-30T18:00Z"


def rows(path):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == PINS[path], path.name
    return csv.DictReader(StringIO(data.decode("utf-8-sig")))


def account(row):
    return row["window"], row["feed"], row["micro"]


def unique(records, key):
    result = {}
    for row in records:
        k = key(row)
        assert k not in result, k
        result[k] = row
    return result


def check():
    accounts = unique(rows(IDEAS / "Accounts.csv"), account)
    assert set(accounts) == {(w, f, m) for w in START for f in ("kucoin", "binance")
                             for m in ("0", "200")}
    reviews = list(rows(IDEAS / "Reviews.csv"))
    for key in accounts:
        dates = [r["decision"] for r in reviews if account(r) == key]
        assert (min(dates), max(dates)) == (START[key[0]], LAST)

    # Select by decision alone so a different symbol cannot masquerade as absence.
    def event(records, key=account):
        return unique((r for r in records if r["decision"] == D), key)

    picks = event(rows(IDEAS / "breadth/Schedule.csv"), lambda r: r["feed"])
    buys = event(reviews)
    sales = event(rows(IDEAS / "Sales.csv"))
    changes = event(rows(IDEAS / "Stops.csv"))
    prior = unique(rows(RECEIPTS), lambda r: (r["feed"], r["extra_micro_per_side"]))
    inside = {k for k in accounts if START[k[0]] <= D <= LAST}
    assert set(buys) == set(sales) == inside
    assert set(changes) == {k for k in inside if k[1] == "binance"}
    assert set(prior) == {(f, m) for _, f, m in inside}
    assert set(picks) == {"kucoin", "binance"}
    assert all(r["symbol"] == "ZEC" for group in (buys, sales, changes, picks)
               for r in group.values())

    trace = []
    for key in accounts:
        window, feed, micro = key
        item = dict(window=window, feed=feed, micro=int(micro))
        trace.append(item)
        if key not in inside:
            assert D < START[window]
            item.update(status="before_window")
            continue
        pick, sale, receipt = picks[feed], sales[key], prior[feed, micro]
        assert (pick["rising"], pick["hours"], buys[key]["status"]) == ("7", "72", "bought")
        assert sale["entry"] == receipt["entry_utc"] == "2025-10-08T19:00Z"
        assert sale["exit"] == receipt["exit_utc"]
        for field in ("reason", "units", "buy", "sell", "debit", "credit", "net", "gross"):
            assert sale[field] == receipt[field], (key, field)
        elapsed = datetime.fromisoformat(sale["exit"]) - datetime.fromisoformat(sale["entry"])
        hours = elapsed // timedelta(hours=1)
        assert elapsed == timedelta(hours=hours)
        assert (sale["reason"], hours) == (("stop", 50) if feed == "binance" else ("time", 72))
        if key in changes:
            change = changes[key]
            assert (change["old_reason"], change["old_exit"]) == ("time", "2025-10-09T19:00Z")
            assert all(change["new_" + field] == sale[field] for field in ("exit", "reason", "net"))
        item.update(status="bought", entry=sale["entry"], exit=sale["exit"], held_h=hours,
                    reason=sale["reason"], net=sale["net"])

    return dict(decision=D, symbol="ZEC", window_starts=START.copy(), rising=7, planned_h=72,
                accounts=len(accounts), receipt_matches=len(sales), before_window=len(accounts)-len(inside),
                stops=len(changes), timed=len(sales)-len(changes), missing=0, fresh_sales=0, trace=trace)


if __name__ == "__main__":
    print(json.dumps(check(), separators=(",", ":")))
