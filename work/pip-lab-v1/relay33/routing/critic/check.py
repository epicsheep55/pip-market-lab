"""PIP-453. Reconstruct held positions from the independent PIP-440 sale ledger."""
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path


IDEAS = Path(__file__).resolve().parents[3] / "relay128" / "ideas"
PINS = {
    "Sales.csv": "f671bf6312fbab6f1add5449e361a838986367d4ac5a3e0424fe50690b1d6244",
    "Reviews.csv": "a9825bba865325a6766c5c0ff66e289532f9582c468e0d6ac3656bc9fa98e38e",
}
HOUR = timedelta(hours=1)
STEP = 6 * HOUR


def require(test, why):
    if not test:
        raise ValueError(why)


def read(name):
    raw = (IDEAS / "critic" / name).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], name)
    for row in csv.DictReader(StringIO(raw.decode("utf-8"))):
        a = row["window"], row["feed"], row["micro"]
        yield a, datetime.fromisoformat(row["decision"]), row


def check():
    signed = json.loads((IDEAS / "Agreement.json").read_bytes())["critic"]
    require(all(signed[f] == pin for f, pin in PINS.items()), "Changed independent ledger pins")
    # Construct every funded interval before seeing whether any review says busy.
    bought, held, previous = defaultdict(dict), defaultdict(dict), {}
    for a, d, row in read("Sales.csv"):
        entry, end = (datetime.fromisoformat(row[name]) for name in ("entry", "exit"))
        require(entry == d + HOUR and entry <= end and row["symbol"], ("timing", a, d))
        require(a not in previous or previous[a] < d, ("overlap", a, d))
        previous[a] = end
        bought[a][d] = (row["symbol"], entry, end)
        # The first possible opposing review after D+1 occurs at D+6.
        # An exit during a review hour is still occupied at that review.
        t = d + STEP
        while t <= end:
            require(t not in held[a], ("multiple owners", a, t))
            held[a][t] = d
            t += STEP

    reviews = defaultdict(dict)
    all_ties = all_busy = 0
    for a, d, r in read("Reviews.csv"):
        require(d not in reviews[a], ("duplicate review", a, d))
        reviews[a][d] = r
        owner = held[a].get(d)
        if owner is not None and bought[a][owner][2] == d:
            all_ties += 1
            require(r["status"] == "blank", ("unexpected exit-hour nomination", a, d))
        expected_busy = owner is not None and bool(r["symbol"])
        require((r["status"] == "busy") == expected_busy, ("occupancy", a, d))
        all_busy += expected_busy
        require((r["status"] == "blank") == (not r["symbol"]), ("blank priority", a, d))
        require((r["status"] == "bought") == (d in bought[a]), ("funding", a, d))
        if d in bought[a]:
            require(r["symbol"] == bought[a][d][0], ("ticker", a, d))
    require(set(reviews) == set(bought) and len(bought) == 8, "Incomplete account list")
    require(all(set(bought[a]) | set(held[a]) <= set(reviews[a]) for a in bought), "Missing review")
    require(all_busy == 1512 and all_ties == 4, "All-review boundary mismatch")

    fields = ("one_sided", "busy", "blank", "close", "busy_different", "blank_occupied",
              "exit_at_decision", "exit_at_entry", "busy_exit_at_entry", "missing_links", "blockers")
    totals = Counter(sales=sum(map(len, bought.values())), reviews=sum(map(len, reviews.values())),
                     paired_same=0, paired_different=0)
    cases = {}
    for a, orders in sorted(bought.items()):
        window, feed, cost = a
        b = (window, {"kucoin": "binance", "binance": "kucoin"}[feed], cost)
        require(reviews[a].keys() == reviews[b].keys(), ("calendar", a))
        counts = dict.fromkeys(fields, 0)
        owners = set()
        for d, (ticker, entry, _) in orders.items():
            if d in bought[b]:
                if feed == "kucoin":
                    totals["paired_same" if bought[b][d][0] == ticker else "paired_different"] += 1
                continue
            counts["one_sided"] += 1
            owner = held[b].get(d)
            r = reviews[b][d]
            status = r["status"]
            require(status in ("busy", "blank", "close"), ("unclassified", a, d))
            counts[status] += 1
            if status == "busy":
                counts["missing_links"] += owner is None
                counts["busy_different"] += ticker != r["symbol"]
                owners.add(owner)
            if owner is not None:
                _, start, end = bought[b][owner]
                require(start <= d <= end, ("not held", b, d))
                counts["blank_occupied"] += status == "blank"
                counts["exit_at_decision"] += end == d
                counts["exit_at_entry"] += end == entry
                counts["busy_exit_at_entry"] += end == entry and status == "busy"
        counts["blockers"] = len(owners)
        cases["|".join(a)] = counts
        totals.update(counts)
    require(dict(totals) == dict(sales=564, reviews=9744, paired_same=184, paired_different=4,
            one_sided=188, busy=92, blank=88, close=8, busy_different=8, blank_occupied=14,
            exit_at_decision=0, exit_at_entry=16, busy_exit_at_entry=14, missing_links=0, blockers=82),
            ("unmatched-buy reconstruction", totals))
    for name, counts in cases.items():
        require(cases[name.rsplit("|", 1)[0] + "|0"] == counts, ("charge difference", name))
    return dict(totals, by_case=cases)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
