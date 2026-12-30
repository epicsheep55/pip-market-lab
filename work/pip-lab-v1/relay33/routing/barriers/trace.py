"""PIP-453. Link unmatched switched decisions to the other account's records.

The recorded status is the first applicable check. It cannot establish whether
subsequent checks would have passed had the other account been free.
"""

import csv
import hashlib
import io
from pathlib import Path


ARCHIVE = Path(__file__).resolve().parents[3] / "relay128" / "ideas"
SOURCES = {
    "Reviews.csv": "5dd30e39bbde5016ac1f39d1f66bd89f7f40b93840be47cfeda3f4bb1ab17726",
    "Sales.csv": "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f",
}
REASONS = ("blank", "busy", "late", "close", "open")
FEEDS = ("kucoin", "binance")


def _index(filename, fields):
    """Keep only time, symbol and status fields, keyed within each account."""
    data = (ARCHIVE / filename).read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCES[filename]:
        raise ValueError(f"Changed archived input {filename}")
    accounts = {}
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        key = (row["window"], row["micro"], row["feed"])
        ledger = accounts.setdefault(key, {})
        when = row["decision"]
        if when in ledger:
            raise ValueError(f"Duplicate decision in {filename} at {key} {when}")
        ledger[when] = {name: row[name] for name in fields}
    return accounts


def compute():
    reviews = _index("Reviews.csv", ("symbol", "status"))
    sales = _index("Sales.csv", ("decision", "symbol", "entry", "exit"))
    if reviews.keys() != sales.keys() or len(reviews) != 8:
        raise ValueError("Accounts differ between archived ledgers")

    for key, rows in reviews.items():
        purchases = {t: r["symbol"] for t, r in rows.items() if r["status"] == "bought"}
        if purchases != {t: r["symbol"] for t, r in sales[key].items()}:
            raise ValueError(f"Missing or unmatched purchase for {key}")

    counts, trace = [], []
    for window, micro in sorted({key[:2] for key in reviews}):
        kucoin, binance = (reviews[window, micro, feed] for feed in FEEDS)
        if kucoin.keys() != binance.keys():
            raise ValueError(f"Different decision calendars for {window} {micro}")
        tally = dict(window=window, micro=micro, reviews=len(kucoin), neither=0,
                     same_coin=0, different_coin=0, kucoin_only=0, binance_only=0,
                     kucoin_reasons=dict.fromkeys(REASONS, 0),
                     binance_reasons=dict.fromkeys(REASONS, 0),
                     linked_busy=0, unlinked_busy=0)
        counts.append(tally)
        for when in sorted(kucoin):
            k, b = kucoin[when], binance[when]
            kb, bb = k["status"] == "bought", b["status"] == "bought"
            blocker = {}
            if not kb and not bb:
                tally["neither"] += 1
                continue
            if kb and bb:
                if k["symbol"] == b["symbol"]:
                    tally["same_coin"] += 1
                    continue
                kind = reason = "different_coin"
            else:
                buyer, other = FEEDS if kb else FEEDS[::-1]
                kind = buyer + "_only"
                reason = (b if kb else k)["status"]
                tally[buyer + "_reasons"][reason] += 1
                if reason == "busy":
                    # PIP-440 reserves the account through the actual exit hour.
                    # UTC labels are fixed-width. Do not replace a stop with a
                    # scheduled exit, or a missing link with an earlier guess.
                    matches = [sale for t, sale in sales[window, micro, other].items()
                               if t < sale["entry"] <= when <= sale["exit"]]
                    if len(matches) == 1:
                        blocker = matches[0]
                        tally["linked_busy"] += 1
                    else:
                        tally["unlinked_busy"] += 1
            tally[kind] += 1
            trace.append(dict(window=window, micro=micro, decision=when, kind=kind,
                              kucoin_symbol=k["symbol"], binance_symbol=b["symbol"],
                              reason=reason, **{"blocker_" + name: blocker.get(name, "")
                                               for name in ("decision", "symbol", "entry", "exit")}))
    return {"counts": counts, "trace": trace}


if __name__ == "__main__":
    result = compute()
    with Path(__file__).with_name("Trace.csv").open(encoding="utf-8", newline="") as saved:
        if list(csv.DictReader(saved)) != result["trace"]:
            raise ValueError("Trace.csv differs from the archived decisions")
    print(f"Verified {len(result['trace'])} mismatches across {len(result['counts'])} comparisons")
