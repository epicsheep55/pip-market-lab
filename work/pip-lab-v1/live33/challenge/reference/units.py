"""PIP-470 phase 4. Compare recorded amounts and the identity of funded sales.

One comparison holds the signal fixed, the other the execution source. Counts
are matched account rows across overlapping starts and repeated fee settings.
Only the archived schedule and original and crossed sales are read.
"""

from collections import Counter, defaultdict
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import io
import json

LAB = Path(__file__).resolve().parents[3]
FEEDS = ("kucoin", "binance")
WINDOWS = ("full", "restart")
FEES = ("0", "200")
PINS = {
    "schedule": ("relay128/ideas/breadth/Schedule.csv", "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"),
    "original": ("relay128/ideas/Sales.csv", "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f"),
    "crossed": ("live33/ideas/Sales.csv", "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9"),
}


def require(condition, detail):
    if not condition:
        raise ValueError(f"PIP-470 amount comparison failed: {detail}")


def read(name):
    relative, digest = PINS[name]
    with (LAB / relative).open("rb") as stream:
        data = stream.read(262144)
    require(len(data) < 262144 and sha256(data).hexdigest() == digest, relative)
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def verify():
    schedule = {(r["feed"], r["decision"]): r for r in read("schedule")}
    require(len(schedule) == 3896, "decision calendar")
    groups = defaultdict(dict)
    for source in ("original", "crossed"):
        sales = read(source)
        require(len(sales) == 564, source)
        for r in sales:
            signal = r["feed"] if source == "original" else r["signal"]
            execution = r.get("execution", signal)
            require((source == "original") == (signal == execution), "source mismatch")
            group = r["window"], r["micro"], signal, execution
            purchase = r["decision"], r["symbol"]
            require(purchase not in groups[group], ("duplicate", group, purchase))
            scheduled = schedule[signal, r["decision"]]
            require(scheduled["symbol"] == r["symbol"] and scheduled["hours"] in ("24", "72"), purchase)
            if source == "crossed":
                require(r["hours"] == scheduled["hours"], ("unmatched horizon", purchase))
            groups[group][purchase] = dict(r, hours=scheduled["hours"])
    require(groups.keys() == set(product(WINDOWS, FEES, FEEDS, FEEDS)), "account groups")

    totals, amount_rows = Counter(), []
    distinct = {"matched": set(), "changed_units": set(), "changed_debit": set()}
    for window, micro, signal in product(WINDOWS, FEES, FEEDS):
        ku, bi = [groups[window, micro, signal, execution] for execution in FEEDS]
        require(ku.keys() == bi.keys(), ("unmatched purchase", window, micro, signal))
        categories = Counter()
        for key in ku:
            require((ku[key]["entry"], ku[key]["hours"]) == (bi[key]["entry"], bi[key]["hours"]), key)
            quantity = D(ku[key]["units"]) != D(bi[key]["units"])
            debit = D(ku[key]["debit"]) != D(bi[key]["debit"])
            categories[quantity, debit] += 1
            distinct["matched"].add(key)
            if quantity:
                distinct["changed_units"].add(key)
            if debit:
                distinct["changed_debit"].add(key)
        counts = dict(matched=len(ku), both=categories[True, True], only_units=categories[True, False],
                      only_debit=categories[False, True], neither=categories[False, False])
        counts["changed_units"] = counts["both"] + counts["only_units"]
        counts["changed_debit"] = counts["both"] + counts["only_debit"]
        totals.update(counts)
        amount_rows.append(dict(window=window, micro=micro, signal=signal, **counts))
    require(totals == dict(matched=564, both=57, only_units=0, only_debit=487, neither=20,
                           changed_units=57, changed_debit=544), "matched totals")
    example = ("2025-08-07T06:00Z", "ZEC")
    amount_witness = {}
    for execution in FEEDS:
        row = groups["full", "0", "kucoin", execution][example]
        amount_witness[execution] = {k: row[k] for k in ("units", "debit", "hours")}
    require(amount_witness["kucoin"]["units"] != amount_witness["binance"]["units"], example)

    # At constant execution input, identical dates and tickers still need H.
    collision = ("2026-08-14T00:00Z", "BNB")
    shared = []
    for window, micro, execution in product(WINDOWS, FEES, FEEDS):
        ku, bi = [groups[window, micro, signal, execution] for signal in FEEDS]
        common = ku.keys() & bi.keys()
        require(len(common) == (81 if window == "full" else 11), "shared keys")
        changes = {key for key in common if ku[key]["hours"] != bi[key]["hours"]}
        exits = {key for key in common if (ku[key]["exit"], ku[key]["reason"]) !=
                 (bi[key]["exit"], bi[key]["reason"])}
        require(changes == exits == {collision}, ("unexpected duration or exit collision", window, micro, execution))
        for field in ("entry", "units", "debit", "cap"):
            require(ku[collision][field] == bi[collision][field], (collision, field))
        for sale, duration, exit_at in ((ku[collision], "24", "2026-08-15T01:00Z"),
                                        (bi[collision], "72", "2026-08-17T01:00Z")):
            require((sale["hours"], sale["reason"], sale["exit"], D(sale["units"])) ==
                    (duration, "time", exit_at, D("0.0010")), ("witness", execution))
        shared.append(dict(window=window, micro=micro, execution=execution, common=len(common),
                           changed_duration=len(changes), changed_exit=len(exits)))
    return {"fixed_signal": amount_rows, "totals": dict(totals),
            "distinct_decision_symbol": {k: len(v) for k, v in distinct.items()},
            "size_example": {"window": "full", "micro": "0", "signal": "kucoin",
                             "decision": example[0], "symbol": example[1], "execution": amount_witness},
            "fixed_execution": shared,
            "collision": {"decision": collision[0], "symbol": collision[1], "units": "0.0010",
                          "repeated_comparisons": len(shared), "distinct_events": 1,
                          "signal": {feed: {"rising": schedule[feed, collision[0]]["rising"],
                                            "hours": schedule[feed, collision[0]]["hours"],
                                            "exit": groups["full", "0", feed, "kucoin"][collision]["exit"]}
                                     for feed in FEEDS}}, "fresh_sales": 0}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
