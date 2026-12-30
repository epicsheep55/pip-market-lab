"""PIP-365. Summarize released peer eligibility with exact per-date means."""
import argparse
import csv
import hashlib
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
LAB = OUT.parent
COINS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
STATES = {"ok", "close", "open", "missing", "unresolved"}
RESET = datetime(2026, 8, 1, tzinfo=timezone.utc)
START = datetime(2025, 8, 1, tzinfo=timezone.utc)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)


def require(condition, error):
    if not condition:
        raise ValueError(error)


def checked(path, digest):
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, path.name)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def describe(chosen, entries):
    """Each entry maps a symbol to its released status and net field."""
    require(chosen in COINS and set(entries) <= set(COINS), "unknown symbol")
    counts = Counter(status for status, _ in entries.values())
    require(set(counts) <= STATES, "unknown appointment status")
    absent = len(COINS) - len(entries)
    missing, unresolved = counts["missing"], counts["unresolved"]
    record = dict(absent=absent, missing=missing, unresolved=unresolved,
                  chosen_status=entries.get(chosen, ("absent", ""))[0])
    if absent or missing or unresolved:
        return dict(record, category="withheld", size=None, peers=None, failed_mean=None)
    eligible = {s: F(net) for s, (status, net) in entries.items() if status == "ok"}
    size = len(eligible)
    peers = [amount for symbol, amount in eligible.items() if symbol != chosen]
    if chosen in eligible:
        category = "comparable" if peers else "sole"
    else:
        category = "failed_with_peers" if peers else "failed_without_peers"
    # Zero cash is a benchmark only for a failed choice with an actual feasible alternative.
    average = sum(peers, F()) / len(peers) if category == "failed_with_peers" else None
    return dict(record, category=category, size=size, peers=len(peers), failed_mean=average)


def render(value):
    if value is None:
        return ""
    with localcontext() as context:
        context.prec = 80
        return format(D(value.numerator) / D(value.denominator), ".15f")


def aggregate(identity, records):
    categories = Counter(r["category"] for r in records)
    complete = [r for r in records if r["category"] != "withheld"]
    means = [r["failed_mean"] for r in complete if r["failed_mean"] is not None]
    available = [r for r in complete if r["category"] == "failed_with_peers"]
    total = dict(identity, scheduled=len(records), complete=len(complete), withheld=categories["withheld"],
                 absent_cells=sum(r["absent"] for r in records),
                 missing_cells=sum(r["missing"] for r in records),
                 unresolved_cells=sum(r["unresolved"] for r in records))
    for kind in ("comparable", "sole", "failed_with_peers", "failed_without_peers"):
        total[kind] = categories[kind]
    for status in ("ok", "close", "open"):
        total["selected_" + status] = sum(r["chosen_status"] == status for r in complete)
    total["eligible_peer_slots_when_failed"] = sum(r["peers"] for r in available)
    require(len(means) == len(available) == total["failed_with_peers"], "alternative count")
    require(total["comparable"] + total["sole"] == total["selected_ok"], "feasible choices")
    require(total["failed_with_peers"] + total["failed_without_peers"] ==
            total["selected_close"] + total["selected_open"], "failed choices")
    valid = total["withheld"] == 0
    mean = sum(means, F()) / len(means) if valid and means else None
    total.update(above_cash=sum(t > 0 for t in means) if valid else "",
                 equal_cash=sum(t == 0 for t in means) if valid else "",
                 below_cash=sum(t < 0 for t in means) if valid else "",
                 failed_peer_mean_usd=render(mean),
                 exact_mean_num=mean.numerator if mean is not None else "",
                 exact_mean_den=mean.denominator if mean is not None else "")
    buckets = []
    for size in range(8):
        rows = [r for r in complete if r["size"] == size]
        chosen = Counter(r["chosen_status"] for r in rows)
        bucket = dict(identity, size=size, dates=len(rows), selected_ok=chosen["ok"],
                      selected_close=chosen["close"], selected_open=chosen["open"])
        require(sum(chosen.values()) == len(rows), "bucket size")
        buckets.append(bucket)
    require(sum(b["dates"] for b in buckets) == total["complete"], "histogram")
    require(buckets[0]["dates"] == total["failed_without_peers"], "empty choice set")
    require(buckets[1]["selected_ok"] == total["sole"], "selected alone")
    return total, buckets


def report(terms_digest, schedule_digest):
    slots = {}
    for row in checked(LAB / "breadth/Schedule.csv", schedule_digest):
        feed, decision, symbol = (row[k] for k in ("feed", "decision", "symbol"))
        d = datetime.fromisoformat(decision)
        require(d.utcoffset() == timedelta(0) and START <= d < END, "UTC decision")
        require((d - START) % timedelta(hours=6) == timedelta(0), "decision cadence")
        require(row["restart"].lower() in (("1", "true") if d >= RESET else ("0", "false")), "restart")
        require(feed in FEEDS and symbol in COINS and (feed, decision) not in slots, "schedule")
        slots[feed, decision] = symbol, d >= RESET
    for feed, micro in product(FEEDS, FEES):
        require(any(k[0] == feed for k in slots), "absent feed")
    terms = {(f, m, d): {} for f, d in slots for m in FEES}
    for row in checked(LAB / "Terms.csv", terms_digest):
        key = row["feed"], row["micro"], row["decision"]
        symbol, status, net = (row[k] for k in ("symbol", "status", "net"))
        require(key in terms and symbol in COINS and symbol not in terms[key], "unexpected or duplicate lot")
        if status == "ok":
            require(F(row["credit"]) - F(row["debit"]) == F(net), "net mismatch")
        terms[key][symbol] = status, net
    groups = {(w, f, m): [] for w, f, m in product(("full", "restart"), FEEDS, FEES)}
    for (feed, micro, decision), rows in sorted(terms.items()):
        selected, restart = slots[feed, decision]
        observed = describe(selected, rows)
        groups["full", feed, micro].append(observed)
        if restart:
            groups["restart", feed, micro].append(observed)
    totals, sizes = [], []
    for (window, feed, micro), group in groups.items():
        require(group, "missing scheduled dates")
        total, buckets = aggregate(dict(window=window, feed=feed, micro=micro), group)
        totals.append(total)
        sizes.extend(buckets)
    require(len(totals) == 8 and len(sizes) == 64, "summary count")
    files = (("Eligibility.csv", totals), ("Sizes.csv", sizes))
    require(all(not (OUT / f).exists() for f, _ in files), "preserve prior results")
    for name, rows in files:
        with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        print(name, len(rows), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--terms", required=True)
    cli.add_argument("--schedule", required=True)
    args = cli.parse_args()
    report(args.terms, args.schedule)
