"""Read-only reproduction of PIP-433 strongest-coin deductions after fee rebates."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from fractions import Fraction
import hashlib
import io
import itertools
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[2] / "progress50/ideas"
TAPES = {
    24: ("round47/Sales.csv", "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7"),
    48: ("round61/Sales.csv", "fa94f2bb44895c41ae89214f1019a759713cdbb3e629c1076462967cc55fd170"),
    72: ("round59/Sales.csv", "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f"),
}
SUMMARY = ("round61/Durations.csv", "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc")
START = D(8)


def read(path, expected):
    raw = (IDEAS / path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Changed archive " + path)
    return list(csv.DictReader(io.StringIO(raw.decode("ascii"))))


def key(row):
    return row["window"], row["feed"], int(row["micro"])


def amount(number):
    return format(number.normalize(), "f")


def calculate(account, rows):
    window, feed, micro = key(account)
    hours = int(account["hours"])
    start = datetime(2025 if window == "full" else 2026, 8, 1)
    end = datetime(2026, 12, 1)
    previous = start - timedelta(hours=1)
    cash = START
    fixed = D(micro) / 1_000_000
    by_coin = defaultdict(D)
    records = []
    for row in rows:
        decision, entry, exit_time = [
            datetime.strptime(row[field], "%Y-%m-%dT%H:%MZ")
            for field in ("decision", "entry", "exit")
        ]
        assert previous < decision and decision >= start
        assert entry == decision + timedelta(hours=1)
        expiry = entry + timedelta(hours=hours)
        assert entry <= exit_time <= expiry < end
        assert row["reason"] == ("time" if exit_time == expiry else "stop")
        previous = exit_time
        units = D(row["units"])
        paid, received = units * D(row["buy"]), units * D(row["sell"])
        debit, credit = D(row["debit"]), D(row["credit"])
        assert paid >= D("0.42") and received > 0
        assert debit == paid * D("1.001") + fixed
        assert credit == received * D("0.999") - fixed
        assert debit <= D(row["cap"]) == min(D("0.62"), cash / 10)
        net = credit - debit
        cash += net
        assert net == D(row["net"]) and cash == D(row["settled"])
        commission = (paid + received) * D("0.001")
        assert net + commission + 2 * fixed == received - paid <= D(row["gross"])
        by_coin[row["symbol"]] += net
        records.append((row["symbol"], net, commission, D(row["gross"])))

    assert len(rows) == int(account["sales"]) and cash == D(account["cash"])
    assert sum(r["reason"] == "stop" for r in rows) == int(account["stops"])
    assert sum(r[3] for r in records) == D(account["gross"])
    assert len(rows) * 2 * fixed == D(account["fixed"])
    # Lock to the original net leader, including the alphabetic tie rule.
    top = min(by_coin, key=lambda coin: (-by_coin[coin], coin))
    assert by_coin[top] > 0 and top == account["top"]
    assert by_coin[top] == D(account["top_net"])
    kept = [r for r in records if r[0] != top]
    without = START + sum(r[1] for r in kept)
    assert without == D(account["no_asset"]) == cash - by_coin[top]
    commission = sum(r[2] for r in kept)
    fixed_rebate = 2 * fixed * len(kept)
    rebate = commission + fixed_rebate
    after = without + rebate
    gross = START + sum(r[3] for r in kept)
    assert rebate > 0 and without < after <= gross
    # Double-check directly from the archived adverse tick-rounded prices.
    assert after == START + sum(
        D(row["units"]) * (D(row["sell"]) - D(row["buy"]))
        for row in rows if row["symbol"] != top
    )
    fraction = Fraction(START - without) / Fraction(rebate) if without < START else None
    return dict(window=window, feed=feed, micro=micro, hours=hours, top=top,
                excluded_sales=len(rows) - len(kept), retained_sales=len(kept),
                no_asset=amount(without), commission=amount(commission),
                fixed=amount(fixed_rebate), rebate=amount(rebate), after_rebate=amount(after),
                above_8=after > START, rescued=without <= START < after,
                gross_ceiling=amount(gross), break_even_fraction=str(fraction) if fraction else None)


def build():
    tapes = defaultdict(list)
    for hours, source in TAPES.items():
        for row in read(*source):
            tapes[hours, *key(row)].append(row)
    accounts = read(*SUMMARY)
    keys = set(itertools.product(TAPES, ("full", "restart"), ("kucoin", "binance"), (0, 200)))
    assert len(accounts) == 24 and set(tapes) == keys
    cases = [calculate(a, tapes.pop((int(a["hours"]), *key(a)))) for a in accounts]
    assert not tapes
    counts = {}
    for window in ("full", "restart"):
        subset = [c for c in cases if c["window"] == window]
        counts[window] = dict(
            cases=len(subset), above_before=sum(D(c["no_asset"]) > START for c in subset),
            rescued=sum(c["rescued"] for c in subset), above_after=sum(c["above_8"] for c in subset),
            still_short=sum(not c["above_8"] for c in subset),
            gross_at_or_below_8=sum(D(c["gross_ceiling"]) <= START for c in subset))
    assert counts["full"]["still_short"] > 0
    return {
        "scope": "PIP-442. Remove each PIP-433 account's original strongest net coin without replacement. Only full-window exclusions are required.",
        "method": "Rebate both commissions and fixed charges on retained sales only. Keep original quantities, adverse tick-rounded prices, timing and stops. No reinvestment. Gross is a looser ceiling.",
        "break_even": "Exact share of retained explicit fees needed to equal $8 on losing exclusions. Greater than one exceeds the available rebate. A pass requires more than $8.",
        "decision": "Reject universal rescue. Historical attribution only. No promotion or trading authority.",
        "disproof": "Any required full-history exclusion ending at or below $8 after every explicit fee is rebated defeats universal rescue.",
        "next": "Check the surviving full exclusions against original daily comparisons, sale counts and paired restarts separately.",
        "counts": counts, "cases": cases,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use Python without optimization")
    report = build()
    if report != json.loads((HERE / "Result.json").read_text(encoding="utf-8")):
        raise ValueError("Strongest-asset report differs from pinned ledgers")
    print(json.dumps(report["counts"], sort_keys=True))
