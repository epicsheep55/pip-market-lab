"""Independent attribution from six frozen CSVs. Python 3.12 -B."""
import csv
from datetime import datetime, UTC
from decimal import Decimal, getcontext
from hashlib import file_digest
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
RULES = ("original", "robustness/omit_jump", "costs/impulse")
TOKENS = "BNB BTC ETH SOL TAO XRP ZEC".split()
FIELDS = "period rule symbol picks busy late sized failed bought debit".split()
PERIODS = {
    "all": (BASE, "2025-08-01", "2026-12-28"),
    "early": (BASE / "transfer", "2024-07-08", "2025-07-25"),
}
getcontext().prec = 60


def hour(stamp):
    dt = datetime.fromisoformat(stamp)
    assert dt.tzinfo == UTC and dt.strftime("%Y-%m-%dT%H:00Z") == stamp
    return int(dt.timestamp()) // 3600


def records(period, name, digest):
    p = PERIODS[period][0] / name
    with p.open("rb") as src:
        assert file_digest(src, "sha256").hexdigest() == digest, name
    with p.open(encoding="utf-8-sig", newline="") as src:
        for row in csv.DictReader(src):
            if row["rule"] not in RULES:
                continue
            if row.get("span", row.get("period", period)) != period:
                continue
            if row.get("micro","0") != "0":
                continue
            yield row


def audit(period):
    folder, first, end = PERIODS[period]
    left, right = [hour(d+"T00:00Z") for d in (first, end)]
    schedule = range(left, right, 6)
    if period == "all":
        paths = json.loads((folder / "Screen.json").read_bytes())
        nominations = json.loads((folder / "Nominated.json").read_bytes())
        digests = {"Accounts.csv": paths["accounts"], "Sales.csv": paths["trades"],
                   "Nominations.csv": nominations["source"]}
    else:
        digests = json.loads((folder / "Receipt.json").read_bytes())["files"]

    accounts = {}
    for row in records(period, "Accounts.csv", digests["Accounts.csv"]):
        key = row["rule"]
        assert key not in accounts and row["missing"] == row["unresolved"] == "0"
        accounts[key] = {k:int(row[k]) for k in
                         ("busy","no_signal","too_late","size_fail","sales")}
    assert set(accounts) == set(RULES)
    grid = {key: {} for key in RULES}
    for row in records(period, "Nominations.csv", digests["Nominations.csv"]):
        series = grid[row["rule"]]
        d = hour(row["decision_utc"])
        assert d not in series and row["symbol"] in (*TOKENS, "")
        series[d] = row["symbol"]
    assert all(list(series) == list(schedule) for series in grid.values())

    # Populate sets from observed holdings, independent of the order of nominations.
    busy = {key: set() for key in RULES}
    purchases = {key: {} for key in RULES}
    prior_end = dict.fromkeys(RULES, left-1)
    for row in records(period, "Sales.csv", digests["Sales.csv"]):
        key = row["rule"]
        d, e, x = map(hour, (row["decision"],row["entry"],row["exit"]))
        assert d in schedule and grid[key][d] == row["symbol"] and row["symbol"] in TOKENS
        assert prior_end[key] < d and d + 25 < right and e == d + 1
        assert e <= x <= e+24 and row["reason"] == ("time" if x == e+24 else "stop")
        debit = Decimal(row["debit"])
        assert debit.is_finite() and Decimal(".42") < debit <= Decimal(".62")
        assert d not in purchases[key]
        purchases[key][d] = debit
        busy[key].update(set(range(e,x+1)).intersection(schedule))
        prior_end[key] = x
    for key in RULES:
        signals = {d for d in schedule if grid[key][d]}
        blocked = signals & busy[key]
        late = (signals - blocked) & set(range(right-25,right))
        sized = signals - blocked - late
        bought = set(purchases[key])
        assert bought <= sized
        failed = sized - bought
        expected = dict(busy=len(blocked), no_signal=len(schedule)-len(signals),
                        too_late=len(late), size_fail=len(failed), sales=len(bought))
        assert expected == accounts[key] and sum(expected.values()) == len(schedule)
        print(period, key, "reviews", len(schedule), "picks", len(signals), "busy", len(blocked),
              "late", len(late), "sized", len(sized), "failed", len(failed), "bought", len(bought))
        for symbol in TOKENS:
            selected = {d for d in signals if grid[key][d] == symbol}
            counts = [len(selected & pool) for pool in (signals,blocked,late,sized,failed,bought)]
            assert counts[0] == sum(counts[1:4]) and counts[3] == sum(counts[4:])
            debit = sum((purchases[key][d] for d in selected & bought), Decimal("0"))
            yield [period, key, symbol, *counts, format(debit, "f")]


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Validation requires Python without optimization.")
    data = [row for period in PERIODS for row in audit(period)]
    assert len(data) == len({tuple(row[:3]) for row in data}) == 42
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(data)
    target = HERE / "Counts.csv"
    raw = output.getvalue().encode("utf-8")
    if not target.exists():
        with target.open("xb") as out:
            out.write(raw)
    assert target.read_bytes() == raw
    print("Verified", len(data), "rows in", target.name)
