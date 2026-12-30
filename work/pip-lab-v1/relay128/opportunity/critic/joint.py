"""PIP-447 fixed-week check. No interval selection, rerouting or repricing."""
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
START = datetime.fromisoformat("2026-08-19T02:00Z")
END = datetime.fromisoformat("2026-08-26T02:00Z")


def require(condition, why):
    if not condition:
        raise ValueError(why)


def check():
    joint = json.loads((ROOT / "relay128/operator/Joint.json").read_text(encoding="utf-8-sig"))
    require(joint["study"] == "PIP-447" and datetime.fromisoformat(joint["shared_start_utc"]) == START,
            "different study or interval")
    require(joint["charges"] == ["recorded", "commission and fixed fee refunded", "gross before modeled costs"],
            "different cash ordering")
    ledgers = defaultdict(list)
    for hours, number in [(24, 47), (48, 61), (72, 59)]:
        name = f"round{number}/Sales.csv"
        data = (ROOT / "progress50/ideas" / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == joint["inputs"][name], name)
        for sale in csv.DictReader(data.decode("utf-8-sig").splitlines()):
            if sale["window"] != "restart":
                continue
            label = f"restart/{sale['feed']}/{hours}/{sale['micro']}"
            exit_time = datetime.fromisoformat(sale["exit"])
            net = D(sale["credit"]) - D(sale["debit"])
            require(net == D(sale["net"]), label)
            adjusted = D(sale["units"]) * (D(sale["sell"]) - D(sale["buy"]))
            ledgers[label].append((exit_time, net, adjusted, D(sale["gross"])))
    target = [r for r in joint["results"] if r["label"].startswith("restart/")]
    require(len(ledgers) == len(target) == 12 and set(ledgers) == {r["label"] for r in target},
            "restart grid mismatch")
    balances = []
    count = kept = 0
    for record in target:
        label = record["label"]
        rows = ledgers[label]
        outside = [row for row in rows if not START <= row[0] < END]
        require((len(rows), len(outside)) == (record["count"], record["keep"]), label)
        count += len(rows)
        kept += len(outside)
        values = [8 + sum(row[i] for row in outside) for i in (1, 2, 3)]
        require(values == list(map(D, record["without_common_week"])), label)
        balances.append(values)
    require((count, kept) == (234, 212), "wrong fixed sales population")
    summary = joint["summaries"]["restart"]["without_common_week"]
    for column, expected in zip(zip(*balances), summary, strict=True):
        require((min(column), max(column), sum(v > 8 for v in column)) ==
                (D(expected["low"]), D(expected["high"]), expected["above"]), expected)
        require(max(column) < 8, "at least one retained balance reached $8")
        print(f"12 restarts | 212/234 retained | {min(column)} to {max(column)} | 0 above $8")


if __name__ == "__main__":
    check()
