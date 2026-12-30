"""Reconcile archived active fills only. No strategy, selection or new trades."""
import csv, hashlib, json, sys
from datetime import datetime
from decimal import Decimal as D, getcontext
from pathlib import Path

if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
    raise RuntimeError("Use Python 3.12 -B without optimization")
getcontext().prec = 50
lab = Path(__file__).resolve().parents[3]
old, margin = lab / "teams/quantity_hold", lab / "runs/brief29/margin"

def checked(path, digest):
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == digest
    return path

def rows(path):
    with path.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)

def time(value):
    return int(datetime.fromisoformat(value).timestamp())

def drawdown(values):
    peak = loss = D(0)
    for v in values:
        peak = max(peak, v)
        loss = max(loss, peak - v)
    return loss

summary = json.loads(checked(margin / "Summary.json", "7e280940147d4a9eb04e93465fb05ef018fd767c2675f8f671aab4ddaa2e578a").read_bytes())
lots = json.loads(checked(margin / "Lots.json", summary["log"]).read_bytes())
rules = json.loads(checked(old / "Rules.json", summary["inputs"]["teams/quantity_hold/Rules.json"]).read_bytes())
sales = [r for r in rows(checked(old / "Sales.csv", summary["inputs"]["teams/quantity_hold/Sales.csv"])) if r["case"] == "all/10/lot"]
account, = (r for r in rows(checked(old / "Accounts.csv", "eaf5093d49138638d0affccd247bcf6951754e18e42d0e4e52f8902231fc6d06"))
            if (r["window"], r["adverse_bp"], r["kind"]) == ("all", "10", "lot"))
assert len(sales) == int(account["sales"]) == 266 and not account["unresolved"]
assert int(account["missing_marks"]) == int(account["missed_entry"]) == 0
base = {(r["symbol"], r["entry_utc"]): D(r["units"]) for r in sales}
assert len(base) == 266
bars = {}
for s, digest in summary["markets"].items():
    wanted = {t for log in lots.values() for row in log["active"] if row[1] == s
              for t in range(time(row[2]), time(row[3]) + 1, 3600)}
    for r in rows(checked(lab / "venue_public" / (s + ".csv"), digest)):
        if (t := int(r["epoch"])) in wanted:
            bars[s, t] = D(r["open"]), D(r["low"]), D(r["close"])

up, down = D("1.001"), D(".999")
count = 0
for micro in sorted(lots, key=int):
    fixed, log, ref = D(micro) / 10**6, lots[micro]["active"], summary["costs"][micro]
    assert len(log) == ref["sales"] and not ref["skipped"].get("missing_entry")
    assert len(log) + sum(ref["skipped"].values()) == int(account["reviews"]) == 2056
    settled, marks, gains, keys = [D(8)], [D(8)], [], {}
    totals = dict.fromkeys("gross adverse_and_ticks fees principal debit credit".split(), D(0))
    last = 0
    for i, row in enumerate(log):
        d, s, entry, exit_at, why = row[:5]
        e, x = time(entry), time(exit_at)
        assert last < time(d) == e - 3600 and e <= x <= e + 86400
        last = x
        tick, step = D(rules[s]["tick"]), D(rules[s]["step"])
        cap, raw = min(D(".62"), settled[-1] / 10), bars[s, e][0]
        buy = (raw * up / tick).to_integral_value(rounding="ROUND_CEILING") * tick
        q = ((cap - fixed) // (step * buy * up)) * step
        cost, debit = q * buy, q * buy * up + fixed
        assert D(".42") <= cost < debit <= cap < debit + step * buy * up
        stop = buy * D(".85")
        for t in range(e, x, 3600):
            _, low, close = bars[s, t]
            assert low > stop
            mark = q * (close * down // tick) * tick
            assert mark >= max(D(rules[s][k]) for k in ("min_funds", "quote_min"))
            marks.append(settled[-1] - debit + mark * down - fixed)
        opening, low, _ = bars[s, x]
        timed = x == e + 86400
        assert why == ("time" if timed else "stop") and (timed or low <= stop)
        out = opening if timed else min(opening, stop)
        sale = (out * down // tick) * tick
        credit = q * sale * down - fixed
        net = credit - debit
        settled.append(settled[-1] + net)
        marks.append(settled[-1])
        gains.append(net)
        keys[s, entry] = q
        assert list(map(D, row[5:])) == [q, buy, sale, debit, credit, net, settled[-1]]
        values = dict(gross=q*(out-raw), adverse_and_ticks=q*(buy-raw+out-sale),
                      fees=(cost+q*sale)/1000, principal=cost, debit=debit, credit=credit)
        assert values["gross"] - values["adverse_and_ticks"] - values["fees"] - 2*fixed == net
        if not fixed:
            r = sales[i]
            assert row[:5] == [r[k] for k in "decision_utc symbol entry_utc exit_utc reason".split()]
            assert list(map(D, row[5:])) == [D(r[k]) for k in "units buy sale debit credit net settled".split()]
            assert all(D(r[k]) == v for k, v in dict(values, raw_open=raw, raw_exit=out, cap=cap).items())
        for k, v in values.items():
            totals[k] += v
        count += 1
    common = keys.keys() & base.keys()
    resized = sum(keys[k] != base[k] for k in common)
    assert (len(common), resized) == (ref["overlap"], ref["changed"])
    assert 2*fixed*len(log) == D(ref["extra_paid"])
    assert settled[-1] == D(ref["cash"]) == 8 + totals["credit"] - totals["debit"]
    assert settled[-1] - max(gains) == D(ref["less_best"])
    if not fixed:
        initial = settled[-1]
        assert all(D(account[k]) == v for k, v in totals.items())
        assert sum(gains) == D(account["closed_net"]) == D(account["cash"]) - 8
        buy_fees, sell_fees = totals["principal"]/1000, totals["credit"]/999
        assert buy_fees + sell_fees == totals["fees"]
        assert D(account["settled_dd"]) == drawdown(settled)
        assert D(account["marked_dd"]) == drawdown(marks)
        assert (initial - 8) / (2 * len(log)) == D(summary["fixed_size_dollars_per_side"])
        print("baseline", totals, "cost", totals["gross"] - sum(gains), "held marks", len(marks)-len(settled))
        print("buy fees", buy_fees, "sale fees", sell_fees, "net", sum(gains))
    print(micro, len(log), "cash", settled[-1], "fixed", 2*fixed*len(log), "resized", resized,
          "settled DD", drawdown(settled), "marked DD", drawdown(marks),
          "difference vs unchanged baseline trades", settled[-1] - (initial - 2*fixed*len(sales)))
assert count == sum(v["sales"] for v in summary["costs"].values()) == 2124
print("Verified active sales across eight overlapping ledgers:", count)
