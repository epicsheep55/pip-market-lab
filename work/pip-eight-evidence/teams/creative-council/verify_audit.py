"""Independent accounting checks on the CSV artifacts, without strategy imports."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import csv
import json
import operator


ROOT = Path(__file__).resolve().parent
OPERATORS = {">=": operator.ge, ">": operator.gt, "<": operator.lt, "<=": operator.le,
             ">= and >0": lambda a, b: a >= b and a > 0}
DATES = {"dev": ("2025-01-01", "2026-01-01"), "a": ("2026-01-01", "2026-06-01"),
         "b": ("2026-06-01", "2026-12-01"), "ab": ("2026-01-01", "2026-12-01"),
         "dec": ("2026-12-01", "2026-12-25")}


def check(ok, why):
    if not ok:
        raise ValueError(why)


def timestamp(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


def load(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def rows(name):
    with (ROOT/name).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def main():
    reports = {12: load("comparison12.json"), 15: load("summary.json")}
    audit = load("audit.json")
    verifier = iter(rows("voters.csv"))
    clocks = iter(rows("decisions.csv"))
    trades = defaultdict(dict)
    for trade in rows("trades.csv"):
        key = trade["period"], int(trade["size"]), trade["case"]
        t = int(trade["signal"])
        check(t not in trades[key], "double fill")
        check(int(trade["buy"]) == t+300 and t+300 < int(trade["sell"]) <= t+300+72*3600, "fill timing")
        check(int(trade["sell"]) <= timestamp(DATES[key[0]][1]), "split boundary")
        fees = (Decimal(trade["entry"])+Decimal(trade["exit"]))*Decimal(".00005")
        realized = (Decimal(trade["micro_out"])-Decimal(trade["micro_in"]))/10**6-fees
        check(abs(fees-Decimal(trade["network_usd"])) < Decimal("1e-12"), "network cost")
        check(abs(realized-Decimal(trade["net_usd"])) < Decimal("1e-12"), "individual net")
        trades[key][t] = (int(trade["sell"]), realized)

    repeated = {}
    total = 0
    for p, (start, end) in DATES.items():
        latest = defaultdict(int)
        switches = Counter()
        marks_tally = defaultdict(Counter)
        counts = Counter()
        for t in range(timestamp(start), timestamp(end)-72*3600-300+1, 21600):
            row = next(clocks)
            check((row["period"], int(row["signal"]), timestamp(row["utc"])) == (p, t, t), "clock mismatch")
            counts["clocks"] += 1
            total += 1
            marks = []
            for seat in range(1, 16):
                voter = next(verifier)
                check((voter["period"], int(voter["signal"]), int(voter["seat"])) == (p, t, seat), "seat")
                a, b = voter["lhs"], voter["rhs"]
                if a == "" or b == "":
                    mark = "A"
                else:
                    mark = "Y" if OPERATORS[voter["operator"]](Decimal(a), Decimal(b)) else "N"
                check(mark == voter["vote"], "voter comparison")
                marks.append(mark)
                marks_tally[voter["role"]][mark] += 1
            ballot = "".join(marks)
            check(ballot == row["votes"], "ballot")
            check(repeated.setdefault(t, ballot) == ballot, "different ballot on repeated timestamp")
            veto = ballot[:2] != "YY"
            check(int(row["veto"]) == int(veto), "simulated risk")
            counts["vetoed"] += int(veto)
            for size in (12, 15):
                yes = ballot[:size].count("Y")
                allowed = yes >= size-2 and not veto
                counts[size] += int(allowed)
                check(int(row[f"yes{size}"]) == yes, "quorum count")
                check(int(row[f"signal{size}"]) == int(allowed), "decision")
                for case in ("primary", "stress"):
                    key = p, size, case
                    column = f"fill{size}" if case == "primary" else f"stress_fill{size}"
                    filled = t in trades[key]
                    check(filled == bool(int(row[column])), "fill flag")
                    if filled:
                        check(allowed and latest[key] < t, "unauthorized or overlapping fill")
                        latest[key] = trades[key][t][0]
                        counts[size, case] += 1
            check(row["signal15"] <= row["signal12"], "signal outside base")
            if row["signal15"] != row["signal12"]:
                switches[",".join(str(i) for i in range(13, 16) if ballot[i-1] != "Y")] += 1
        check(dict(marks_tally) == audit[p]["votes"], "vote totals")
        check(dict(switches) == audit[p]["additional_non_yes_seats_on_base_only"], "attrition")
        for k in ("clocks", "vetoed"):
            check(counts[k] == audit[p][k], k)
        for s in (12, 15):
            check(counts[s] == audit[p]["panels"][str(s)]["signals"], "signals")
            for case in ("primary", "stress"):
                check(counts[s, case] == len(trades[p, s, case]), "unmatched fill")
            primary = [v[1] for v in trades[p, s, "primary"].values()]
            stressed = [v[1] for v in trades[p, s, "stress"].values()]
            rec = reports[s]["periods"][p]
            check(len(primary) == rec["n"] and sum(n > 0 for n in primary) == rec["wins"], "count")
            for k, val in (("net", sum(primary)), ("stress", sum(stressed)),
                           ("no_best", sum(primary)-max(primary, default=0))):
                check(abs(val-Decimal(str(rec[k]))) <= Decimal("5e-10"), "dollar total " + k)
        print(p, "clocks", counts["clocks"], "signals", counts[12], counts[15])
    check(next(clocks, None) is None and next(verifier, None) is None, "extra rows")
    print("Verified", total, "period-clock rows,", len(repeated), "unique timestamps,",
          15*total, "votes and", sum(map(len, trades.values())), "scenario fills.")


if __name__ == "__main__":
    main()
