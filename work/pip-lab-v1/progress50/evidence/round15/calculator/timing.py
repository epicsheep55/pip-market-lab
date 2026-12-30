"""Calendar-matched timing, using exact fractions until the CSV boundary."""
import argparse
import calendar
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]
PRIOR = HERE.parents[1] / "calculator"
sys.path.insert(0, str(PRIOR))
import calculate as c
from calculate import require, digest

getcontext().prec = 50
PINS = {
    BASE / "timing/Plan.md": "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a",
    BASE / "support/Sales.csv": "e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33",
    PRIOR / "calculate.py": "d38533c0a0f9205b54d2cee8368db5e5f59d42d728678cb1c36a5f2158bf2e68",
    c.OLD / "Rules.json": c.PINS["Rules.json"],
}
BOOK = BASE / "timing/Opportunities.csv"
TRADE = "entry exit reason units buy sell debit credit net gross".split()
BOOK_FIELDS = "venue micro decision symbol status".split() + TRADE + ["source"]
SALE_FIELDS = "period strategy micro decision symbol entry exit reason units buy sell debit credit net settled gross".split()
WINDOWS = {"early": (datetime(2024, 7, 8), datetime(2025, 7, 25)),
           "later": (datetime(2025, 8, 1), datetime(2026, 12, 28)),
           "recent": (datetime(2026, 8, 1), datetime(2026, 12, 28))}
FEES = (0, 200)
HOUR = timedelta(hours=1)
GROUPS = ("all", "zec", "other")


def stamp(d):
    return d.strftime("%Y-%m-%dT%H:%MZ")


def parse(t):
    d = datetime.strptime(t, "%Y-%m-%dT%H:%MZ")
    require(stamp(d) == t, "noncanonical UTC")
    return d


def slots(period):
    d, end = WINDOWS[period]
    while d + 25 * HOUR < end:
        yield stamp(d)
        d += 6 * HOUR


def venue(p):
    return "early" if p == "early" else "later"


def money(q):
    if q is None:
        return ""
    return format(D(q.numerator) / D(q.denominator), "f") if isinstance(q, Q) else q


def output(name, rows):
    with (HERE / name).open("w", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({k: money(v) for k, v in row.items()})


def same_trade(a, b):
    return (all(a[k] == b[k] for k in TRADE[:3])
            and all(D(a[k]) == D(b[k]) for k in TRADE[3:]))


def selections():
    for path, pin in PINS.items():
        require(digest(path) == pin, "changed input " + path.name)
    rules = json.loads((c.OLD / "Rules.json").read_bytes())
    specs = {s: {k: D(v) for k, v in rules[s].items()} for s in c.TICKERS}
    rows = defaultdict(list)
    unique = {}
    with (BASE / "support/Sales.csv").open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        require(reader.fieldnames == SALE_FIELDS, "selected sale schema")
        for t in reader:
            if t["strategy"] != "plurality" or t["micro"] not in ("0", "200"):
                continue
            p, fee, sym = t["period"], int(t["micro"]), t["symbol"]
            records = rows[p, fee]
            start, end = WINDOWS[p]
            d, entered, exited = (parse(t[k]) for k in ("decision", "entry", "exit"))
            require(start <= d and d + 25 * HOUR < end and d.hour % 6 == 0, "ineligible selected time")
            require(entered == d + HOUR and entered <= exited <= d + 25 * HOUR, "selected times")
            require(t["reason"] == ("time" if exited == d + 25 * HOUR else "stop"), "exit cause")
            require(not records or records[-1]["exit"] < t["decision"], "overlapping account trades")
            cash = D(records[-1]["settled"]) if records else D(8)
            q, buy, sell, debit, credit, net, settled = [D(t[k]) for k in
                                                        ("units", "buy", "sell", "debit", "credit", "net", "settled")]
            fixed = D(fee) / 1000000
            r = specs[sym]
            require(cash / 10 >= D(".62") and q * buy >= D(".42"), "selected ticket cap")
            require(c.valid(r, q, buy) and c.valid(r, q, sell), "selected lot")
            require(buy % r["tick"] == 0 and sell % r["tick"] == 0, "off-tick selected price")
            require(debit == q * buy * D("1.001") + fixed and credit == q * sell * D(".999") - fixed,
                    "selected fee or amount mismatch")
            require(debit <= D(".62") < debit + r["step"] * buy * D("1.001"), "selected units not largest")
            require(credit - debit == net and settled == cash + net, "selected settlement")
            key = venue(p), fee, t["decision"], sym
            require(key not in unique or same_trade(unique[key], t), "restart overlap conflict")
            unique[key] = t
            records.append(t)
    require(set(rows) == {(p, f) for p in WINDOWS for f in FEES}, "missing selected calendar")
    return rows, unique, specs


def required_keys(records, unique):
    needed = set(unique)
    for (p, fee), trades in records.items():
        for t in trades:
            needed.update((venue(p), fee, d, t["symbol"]) for d in peer_slots(p, t["decision"]))
    return needed


def panel(unique, needed, book_sha):
    require(digest(BOOK) == book_sha, "changed opportunity ledger")
    calendars = {p: set(slots(p)) for p in ("early", "later")}
    totals, required = Counter(), Counter()
    prices, sample, matched = {}, {}, 0
    with BOOK.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        require(reader.fieldnames == BOOK_FIELDS, "opportunity schema")
        for row in reader:
            require(None not in row and None not in row.values(), "malformed opportunity")
            v, fee, d, s, status = row["venue"], int(row["micro"]), row["decision"], row["symbol"], row["status"]
            key = v, fee, d, s
            require(v in calendars and d in calendars[v] and s in c.TICKERS and fee in FEES,
                    "unexpected opportunity key")
            require(key not in prices and status in ("ok", "close", "open"), "duplicate or unresolved opportunity")
            if status == "ok":
                require(row["reason"] in ("time", "stop") and all(row[k] for k in TRADE), "missing sale")
                amount = D(row["net"])
                require(amount.is_finite(), "invalid proceeds")
                prices[key] = Q(amount)
                category = row["reason"]
            else:
                prices[key] = category = status
            if key in unique:
                require(status == "ok" and same_trade(unique[key], row), "selected amount does not reproduce")
                matched += 1
            totals[v, fee, category] += 1
            if key in needed:
                required[v, fee, category] += 1
            for edge in ("first", "last"):
                sig = v, fee, category, edge
                old = sample.get(sig)
                if old is None or ((d, s) < (old["decision"], old["symbol"]) if edge == "first"
                                   else (d, s) > (old["decision"], old["symbol"])):
                    sample[sig] = row
    require(needed.issubset(prices) and sum(required.values()) == len(needed), "incomplete required price panel")
    require(matched == len(unique) and digest(BOOK) == book_sha, "missing selection or changed shared ledger")
    return prices, totals, required, sample


def peer_slots(period, decision):
    first, end = WINDOWS[period]
    d = parse(decision)
    require(first <= d and d + 25 * HOUR < end and d.hour % 6 == 0, "invalid reference day")
    for day in range(1, 1 + calendar.monthrange(d.year, d.month)[1]):
        alt = d.replace(day=day)
        if alt != d and first <= alt and alt + 25 * HOUR < end:
            yield stamp(alt)


def average(values):
    return sum(values, Q()) / len(values) if values else None


def pair(t, prices):
    p, fee, decision, symbol = t["period"], int(t["micro"]), t["decision"], t["symbol"]
    selected = Q(t["net"])
    others, rejects = {}, Counter()
    for alt in peer_slots(p, decision):
        entry = prices[venue(p), fee, alt, symbol]
        if isinstance(entry, Q):
            others[alt] = entry
        elif entry in ("close", "open"):
            rejects[entry] += 1
        else:
            raise ValueError("unresolved control")
    mean = average(list(others.values()))
    return dict(period=p, micro=fee, decision=decision, symbol=symbol, net=selected, peers=len(others),
                peer_mean=mean, difference=selected-mean if mean is not None else None,
                month=decision[:7], hour=decision[11:13], close_rejects=rejects["close"],
                open_rejects=rejects["open"], peer_dates="|".join(others))


def summary(period, fee, group, pairs):
    selected = [x for x in pairs if group == "all" or (x["symbol"] == "ZEC") == (group == "zec")]
    eligible = sorted((x for x in selected if x["difference"] is not None), key=lambda x: x["decision"])
    values = sorted(x["difference"] for x in eligible)
    n = len(values)
    median = (values[(n-1)//2] + values[n//2]) / 2 if n else None
    monthly = Counter()
    for x in eligible:
        monthly[x["month"]] += x["difference"]
    best = max((x for x in eligible if x["difference"] > 0), key=lambda x: x["difference"], default=None)
    best_month = max((m for m in sorted(monthly) if monthly[m] > 0), key=monthly.get, default="")
    removed = sum(x["month"] == best_month for x in eligible)
    row = dict(period=period, micro=fee, group=group, selections=len(selected), paired=n,
               positive=sum(v > 0 for v in values), peers=sum(x["peers"] for x in eligible),
               mean=average(values), median=median, no_best=average([x["difference"] for x in eligible if x is not best]),
               no_month=average([x["difference"] for x in eligible if x["month"] != best_month]),
               net=sum((x["net"] for x in selected), Q()), unpaired=len(selected)-n,
               min_peers=min((x["peers"] for x in selected), default=None),
               one_peer=sum(x["peers"] == 1 for x in selected), best_decision=best["decision"] if best else "",
               best_month=best_month, removed_month_count=removed)
    counts = Counter(x["peers"] for x in selected)
    distribution = [dict(period=period, micro=fee, group=group, peers=k, selections=counts[k]) for k in range(31)]
    return row, distribution


def assess(rows):
    index = {(r["period"], r["micro"], r["group"]): r for r in rows}
    findings = []
    for period in WINDOWS:
        for micro in FEES:
            all_row, rest = index[period, micro, "all"], index[period, micro, "other"]
            require(all_row["selections"] == rest["selections"] + index[period, micro, "zec"]["selections"],
                    "group count")
            if period == "recent":
                checks = {"net": all_row["net"], "mean": all_row["mean"]}
            else:
                checks = {"mean": all_row["mean"], "other": rest["mean"],
                          "no_best": all_row["no_best"], "no_month": all_row["no_month"]}
            failed = [name for name, item in checks.items() if item is None or item <= 0]
            if all_row["unpaired"]:
                failed.append("unpaired")
            findings.append(dict(period=period, micro=micro, positive_net=int(all_row["net"] > 0),
                                 comparison_ok=int(not failed), failed="|".join(failed)))
    return findings


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    parser = argparse.ArgumentParser()
    parser.add_argument("--book-sha", required=True)
    args = parser.parse_args()
    records, unique, specs = selections()
    needed = required_keys(records, unique)
    prices, categories, required, sample = panel(unique, needed, args.book_sha.lower())
    import spot
    audit, sparse_count = spot.check(sample, specs)
    summaries, frequencies, pairs = [], [], []
    for p in WINDOWS:
        for micro in FEES:
            block = [pair(row, prices) for row in records[p, micro]]
            require(sum(x["net"] for x in block) == Q(records[p, micro][-1]["settled"]) - 8, "account net")
            pairs.extend(block)
            for group in GROUPS:
                row, counts = summary(p, micro, group, block)
                summaries.append(row)
                frequencies.extend(counts)
    findings = assess(summaries)
    availability = [dict(venue=v, micro=f, category=k, count=categories[v, f, k], required=required[v, f, k])
                    for v in ("early", "later") for f in FEES for k in ("close", "open", "time", "stop")]
    exports = {"Summary.csv": summaries, "Pairs.csv": pairs, "PeerCounts.csv": frequencies,
               "Availability.csv": availability, "Spot.csv": audit, "Findings.csv": findings}
    for filename, rows in exports.items():
        output(filename, rows)
    receipt = dict(selections=len(pairs), selected_dates_after_restart_deduplication=len(unique),
                   repeated_selected_records=len(pairs)-len(unique), opportunity_rows=len(prices), required_rows=len(needed),
                   spot_checks=len(audit), spot_bars=sparse_count, groups=len(summaries),
                   unpaired=sum(not x["peers"] for x in pairs), precision_digits=getcontext().prec,
                   arithmetic="exact fractions before decimal export",
                   full_timing_hurdles=all(x["comparison_ok"] for x in findings if x["period"] != "recent"),
                   recent_warning=any(not x["comparison_ok"] for x in findings if x["period"] == "recent"),
                   inputs={str(path.relative_to(c.LAB).as_posix()): pin for path, pin in PINS.items()},
                   shared_book_sha256=args.book_sha.lower(),
                   code={name: digest(HERE / name) for name in ("timing.py", "spot.py")},
                   outputs={name: digest(HERE / name) for name in exports})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
