"""Check exported sales against the source bars without calling the trading functions."""
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal as D, ROUND_DOWN, ROUND_UP
from statistics import fmean

from replay import HERE, PERIODS, VARIANTS, FEES, c, digest, get_inputs, stamp


def table(name):
    with (HERE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def key(row):
    return row["period"], row["strategy"], int(row["micro"])


def buy(raw, cash, fee, r):
    limit = min(D(".62"), cash / 10)
    price = (raw * D("1.001")).quantize(r["tick"], rounding=ROUND_UP)
    step = r["step"]
    quantity = ((limit - fee) / (price * D("1.001"))).quantize(step, rounding=ROUND_DOWN)
    floor = (price * D(".85") * D(".999")).quantize(r["tick"], rounding=ROUND_DOWN)
    if not r["minimum"] <= quantity <= r["maximum"] or quantity * price < D(".42"):
        return None
    if any(not max(r["min_funds"], r["quote_min"]) <= q * quantity <= r["quote_max"] for q in (price, floor)):
        return None
    debit = price * quantity * D("1.001") + fee
    assert debit <= limit < debit + step * price * D("1.001")
    return price, quantity, debit


def ranking(hist):
    up = [(x[-1] / x[-25], s) for s, x in hist.items() if x[-1] > x[-25]]
    if len(up) / len(hist) >= .6:
        return [s for _, s in sorted(up, key=lambda v: -v[0]) if hist[s][-1] > hist[s][-7]]
    if len(up) / len(hist) > .4:
        return []
    candidates = {}
    for s, x in hist.items():
        mu = fmean(x[-24:])
        sigma = fmean((p - mu) * (p - mu) for p in x[-24:]) ** .5
        z = (x[-1] - mu) / sigma if sigma else 0
        changes = [x[i] - x[i-1] for i in range(-14, 0)]
        total = sum(abs(change) for change in changes)
        if z < -1.75 and total and sum(max(0, v) for v in changes) / total < .4:
            candidates[s] = z
    return sorted(candidates, key=candidates.get)


def inspect(account, sales, rules, tapes, closes):
    period, strategy, fee_int = key(account)
    start, end = PERIODS[period]
    origin = datetime.fromisoformat(stamp(period, 0))
    fee = D(fee_int) / 1000000
    balance = peak = D(8)
    gross = loss = best = D(0)
    previous, last_exit = "", -1
    net = Counter()
    nstops = positive = 0
    for row in sales:
        d = int((datetime.fromisoformat(row["decision"]) - origin).total_seconds()) // 3600
        assert d % 6 == 0 and d > last_exit and d >= start and d + 25 < end
        assert row["decision"] == stamp(period, d) and row["entry"] == stamp(period, d + 1)
        all_values = {s: x[d - 168:d] for s, x in closes.items()}
        order = ranking(all_values)
        if strategy in ("rotate", "both"):
            order = [s for s in order if s != previous]
        if strategy in ("size", "both"):
            order = [s for s in order if buy(tapes[s][d - 1].close, balance, fee, rules[s])]
        s = row["symbol"]
        assert order and order[0] == s
        x = all_values[s]
        assert all(x[-1] / x[0] > x[j] / x[j - 1] for j in range(1, len(x)))
        rule, tape = rules[s], tapes[s]
        assert buy(tape[d - 1].close, balance, fee, rule)
        entered = d + 1
        entry = tape[entered].opening
        price, qty, debit = buy(entry, balance, fee, rule)
        trigger = D(".85") * price
        hit = next((i for i in range(entered, entered + 24) if tape[i].low <= trigger), None)
        exited = hit if hit is not None else entered + 24
        raw = tape[exited].opening if hit is None else min(trigger, tape[exited].opening)
        sell = (raw * D(".999")).quantize(rule["tick"], rounding=ROUND_DOWN)
        assert max(rule["quote_min"], rule["min_funds"]) <= sell * qty <= rule["quote_max"]
        credit = sell * qty * D(".999") - fee
        change = credit - debit
        balance += change
        gross += qty * (raw - entry)
        peak = max(peak, balance)
        loss = max(loss, peak - balance)
        best = max(change, best)
        positive += change > 0
        nstops += hit is not None
        net[s] += change
        assert row["exit"] == stamp(period, exited)
        assert row["reason"] == ("time" if hit is None else "stop")
        observed = tuple(D(row[field]) for field in ("units", "buy", "sell", "debit", "credit", "net", "settled"))
        assert observed == (qty, price, sell, debit, credit, change, balance)
        previous, last_exit = s, exited
    assert (len(sales), nstops, positive) == tuple(int(account[k]) for k in ("sales", "stops", "positive"))
    assert balance == D(account["cash"]) == D(8) + gross - D(account["expenses"])
    assert balance - best == D(account["no_best"])
    assert balance - max([D(0)] + list(net.values())) == D(account["no_asset"])
    assert D(account["drawdown"]) == loss and D(account["peak"]) == peak


def main():
    if not __debug__:
        raise RuntimeError("enable assertions")
    receipt = json.loads((HERE / "Receipt.json").read_bytes())
    assert receipt["replay_sha256"] == digest(HERE / "replay.py")
    for name, fields in receipt["outputs"].items():
        assert digest(HERE / name) == fields["sha256"]
    rules, tapes = get_inputs()
    accounts = table("Accounts.csv")
    lookup = {key(r): r for r in accounts}
    sales = defaultdict(list)
    for row in table("Sales.csv"):
        sales[key(row)].append(row)
    assert set(lookup) == set(sales) == {(p, s, f) for p in PERIODS for s in VARIANTS for f in FEES}
    assert len(lookup) == len(accounts) == 48
    rejects = Counter()
    for row in table("Skipped.csv"):
        rejects[key(row), row["stage"]] += int(row["count"])
    for p, (start, end) in PERIODS.items():
        closes = {s: tuple(float(tapes[p][s][i].close) for i in range(end)) for s in c.TICKERS}
        for strategy in VARIANTS:
            for fee in FEES:
                k = p, strategy, fee
                r = lookup[k]
                inspect(r, sales[k], rules, tapes[p], closes)
                for stage in ("close_fail", "open_fail", "weekly_fail", "size_skip", "rotate_skip"):
                    assert rejects[k, stage] == int(r[stage])
                old = lookup[p, "usual", fee]
                assert r["usual"] == old["cash"] and r["passive"] == old["passive"]
                assert int(r["sales"]) == int(old["sales"]) - int(r["foregone"]) + int(r["new_entries"])
                assert int(r["reviews"]) == (end - start) // 6
    count = sum(map(len, sales.values()))
    assert count == receipt["sales"]
    synthetic = (HERE / "Synthetic.log").read_text(encoding="utf-8")
    assert "Ran 14 tests" in synthetic and synthetic.rstrip().endswith("OK")
    audit = dict(sales_repriced=count, accounts_reconciled=len(lookup), synthetic_tests=14,
                 prior_control_matches=receipt["controls"], prior_control_fields=receipt["control_fields"],
                 result_hashes=receipt["outputs"],
                 check_hashes={f: digest(HERE / f) for f in ("synthetic.py", "Synthetic.log", "audit.py")})
    (HERE / "Audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
