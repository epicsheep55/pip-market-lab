"""Exact rational reconstruction of the released C50-SOL-1 transaction records."""
from collections import Counter
import csv
from fractions import Fraction as F
from hashlib import sha256
import io
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from schedule_check import schedule, HOUR, checked

PIN = {
    "Reviews.csv": "62da630acab7210675eb6fbb0fbcc64092991a8647dbd7a88134b49596b40ed8",
    "Ledger.csv": "b5568b91b4c8d093ae086d36820efa239f07cf8c2bc7f76e46d5b995e90f257c",
    "Accounts.csv": "91124411f66f2098a666ef3d84fa6bcaf5c6f56ecf944869ce9b11f8092e3c27",
    "Release.json": "c6610b141a4111773d47c232a6f562a2d07ec5dc0567a532bb722bde61e3b08f",
}
RATE = {"base": (F(1, 1000), F(0)), "stress": (F(2, 1000), F(2, 10000))}
FLOOR, STEP, TICK = F(42, 100), F(1, 1000), F(1, 100)
STOP = F(85, 100)


def stamp(d):
    return d.strftime("%Y-%m-%dT%H:%MZ")


def read(name):
    rows = csv.DictReader(io.StringIO(checked(HERE.parent / name, PIN[name]).decode("ascii")))
    index = {}
    for row in rows:
        key = (row["tier"], row["rule"], row.get("decision"))
        assert key not in index
        index[key] = row
    return index


def compare(row, **values):
    for key, val in values.items():
        got = row[key] if isinstance(val, str) else F(row[key])
        assert got == val, (row["tier"], row["rule"], row.get("decision"), key, got, val)


def sell(raw, rate):
    return floor(raw * (1 - rate) / TICK) * TICK


def limits(q, val):
    return (q % STEP == 0 and STEP <= q <= 10**10 and
            F(1, 10) <= val <= 99999999)


def ticket(ref, rate, extra, cap):
    price = ceil(ref * (1 + rate) / TICK) * TICK
    assert price - TICK < ref * (1 + rate) <= price
    # Enumerate upward from one base lot. Never assume that a fractional buy fits.
    q = F(0)
    while (q + STEP) * price * (1 + rate) + extra <= cap:
        q += STEP
    principal = price * q
    debit = principal * (1 + rate) + extra
    assert debit <= cap < debit + STEP * price * (1 + rate)
    why = ""
    if principal < FLOOR:
        why = "floor"
    elif not limits(q, principal) or not limits(q, sell(STOP * price, rate) * q):
        why = "bounds"
    return dict(raw=ref, price=price, units=q, principal=principal, debit=debit, why=why)


def backcheck():
    bars, choices, info = schedule()
    assert info == json.loads((HERE / "Schedule.json").read_bytes())
    release = json.loads(checked(HERE.parent / "Release.json", PIN["Release.json"]))
    rule = json.loads((HERE / "Source.json").read_bytes())["metadata"]["SOL"]
    assert {k: v for k, v in rule.items() if not k.startswith("fee_")} == release["rules"]
    assert (F(rule["tick"]), F(rule["step"]), F(rule["minimum"])) == (TICK, STEP, STEP)
    assert [F(rule[k]) for k in ("maximum", "quote_max", "quote_min", "min_funds")] == [
        10**10, 99999999, F(1, 10), F(1, 10)]
    assert F(release["minimum"]) == FLOOR and F(release["cap"]) == F(1, 2) and F(release["stop"]) == STOP
    reviews, sales, accounts = [read(name) for name in ("Reviews.csv", "Ledger.csv", "Accounts.csv")]
    result = dict(inputs=PIN, script=sha256(Path(__file__).read_bytes()).hexdigest(),
                  reviewed=len(reviews), sales_checked=len(sales), cases={})
    def value(when, col):
        return F(bars["SOL"][when][col])
    stop_hours, entries, chosen = set(), set(), set()
    for tier, (rate, fixed) in RATE.items():
        assert tuple(map(F, release["costs"][tier])) == (rate, fixed)
        for strategy in ("passive", "monday", "candidate"):
            dates = list(choices)[:1] if strategy == "passive" else list(choices)
            cash = F(8)
            counts = Counter()
            profits = []
            prev = None
            for d in dates:
                key = (tier, strategy, stamp(d))
                rec = reviews.pop(key)
                assert prev is None or d > prev
                cap = min(F(1, 2), cash / 10)
                common = dict(cash_before=cash, cap=cap, rate=rate, fixed=fixed)
                compare(rec, **common)
                status = "skip_signal" if strategy == "candidate" and not choices[d] else "settled"
                entry = d + HOUR
                order = None
                for label, when, col in (("close", d - HOUR, 4), ("open", entry, 1)):
                    if status != "settled":
                        assert all(v == "" for k, v in rec.items() if k.startswith(label + "_"))
                        continue
                    order = ticket(value(when, col), rate, fixed, cap)
                    compare(rec, **{label + "_" + k: v for k, v in order.items()})
                    if order["why"]:
                        status = "reject_" + label
                counts[status] += 1
                if status == "settled":
                    # The passive branch is intentionally guarded. A first-date pass would
                    # contradict the released one-try passive rejection and require review.
                    assert strategy != "passive" and order
                    tx = sales.pop(key)
                    q, buy = order["units"], order["price"]
                    stop = STOP * buy
                    deadline = entry + 72 * HOUR
                    prior = []
                    for elapsed in range(73):
                        exit_hour = entry + elapsed * HOUR
                        opening = value(exit_hour, 1)
                        if exit_hour == deadline:
                            raw, low, why = opening, "", "time"
                            break
                        low = value(exit_hour, 3)
                        if low <= stop:
                            raw, why = min(opening, stop), "stop"
                            stop_hours.add(stamp(exit_hour))
                            break
                        prior.append(low)
                    prev = exit_hour
                    entries.add(stamp(entry))
                    if strategy == "candidate":
                        chosen.add(stamp(entry))
                    counts[why] += 1
                    ask, debit = order["raw"], order["debit"]
                    price = sell(raw, rate)
                    assert price <= raw * (1 - rate) < price + TICK
                    assert limits(q, price * q)
                    proceeds = q * price * (1 - rate) - fixed
                    net = proceeds - debit
                    gross = q * (raw - ask)
                    commission = q * (buy + price) * rate
                    impact = q * (buy - ask + raw - price)
                    assert gross - net == commission + impact + fixed * 2
                    compare(tx, **common, entry=stamp(entry), scheduled=stamp(deadline), exit=stamp(exit_hour),
                            reason=why, prior_min_low=min(prior, default=""), threshold=stop, exit_open=opening,
                            stop_bar_low=low, raw_buy=ask, raw_sell=raw, units=q, buy=buy, sell=price,
                            principal=q * buy, debit=debit, credit=proceeds, net=net, gross=gross,
                            price_cost=impact, commission=commission, fixed_total=fixed * 2,
                            total_cost=gross - net, elapsed_to_exit_bar_h=elapsed,
                            free_after_buy=cash - debit, settled=cash + net)
                    profits.append(net)
                    cash += net
                compare(rec, status=status, settled=cash)
            account = accounts.pop((tier, strategy, None))
            without_best = cash - max([F(0)] + profits)
            compare(account, scheduled=len(dates), skipped=counts["skip_signal"], sales=counts["settled"],
                    rejected_close=counts["reject_close"], rejected_open=counts["reject_open"],
                    stops=counts["stop"], missing_prices=0, open_lots=0, net=cash - 8, cash=cash,
                    without_best=without_best)
            result["cases"][f"{tier}/{strategy}"] = dict(**counts, cash=account["cash"],
                                                          without_best=account["without_best"])
    assert not reviews and not sales and not accounts
    result.update(distinct_entry_hours=len(entries), distinct_candidate_hours=len(chosen),
                  stop_hours=sorted(stop_hours))
    return result


if __name__ == "__main__":
    out = HERE / "Lots.json"
    report = (json.dumps(backcheck(), indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["--save"]:
        with out.open("xb") as f:
            f.write(report)
    else:
        assert sys.argv[1:] == []
    assert out.read_bytes() == report
    print(report.decode("ascii"))
