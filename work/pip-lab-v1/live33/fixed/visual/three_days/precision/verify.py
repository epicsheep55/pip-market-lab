"""Rebuild all eight PIP-426 accounts from local sale records, without network calls.

Python 3.12 -B -I -S verify.py
"""
from bisect import bisect_right
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, ROUND_HALF_UP
from functools import cache
from hashlib import sha256
from html.parser import HTMLParser
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROUND = HERE.parents[4] / "progress50/ideas/round59"
RESULT = HERE.parents[2] / "ideas/three_days/Result.json"
PAGE = HERE.parent / "ThreeDays.html"
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def pinned(path, digest):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, f"Changed evidence {path.name}"
    return raw.decode("utf-8-sig")


def usd(n):
    return "$" + str(n.quantize(D(".01"), rounding=ROUND_HALF_UP))


def cents(n, precision=".01"):
    return str((n * 100).quantize(D(precision), rounding=ROUND_HALF_UP)) + "¢"


def rebuild(start, rows):
    """At each hour all exits through that time are realized. Debits remain open until exit."""
    days = (END - start).days
    exits, entries, balances = [], [], [D(8)]
    for row in rows:
        entry, sale = [datetime.fromisoformat(row[key]) for key in ("entry", "exit")]
        assert start <= entry < sale < END and (not exits or exits[-1] <= entry)
        assert entry.minute == sale.minute == 0 and sale - entry <= 72 * HOUR
        assert D(row["credit"]) - D(row["debit"]) == D(row["net"])
        entries.append(entry)
        exits.append(sale)
        balances.append(balances[-1] + D(row["net"]))
        assert balances[-1] == D(row["settled"])

    def boundary(at):
        i = bisect_right(exits, at)
        debit = D(rows[i]["debit"]) if i < len(entries) and entries[i] <= at else D(0)
        return dict(time=at.strftime("%Y-%m-%dT%H:%MZ"), settlements=i,
                    realized_balance=balances[i], open_debit=debit, free_cash=balances[i] - debit)

    def span(at):
        first, last = boundary(at), boundary(at + 72 * HOUR)
        i, j = first["settlements"], last["settlements"]
        return dict(start=first, end=last, sales=j-i,
                    enclosed=sum(x >= at for x in entries[i:j]),
                    symbols=[x["symbol"] for x in rows[i:j]], net=balances[j] - balances[i])

    # Resolve tied maxima by the earliest starting hour.
    first = best = busiest = span(start)
    maximum = first["enclosed"]
    for h in range(1, days * 24 - 72 + 1):
        current = span(start + h * HOUR)
        if current["net"] > best["net"]:
            best = current
        if current["sales"] > busiest["sales"]:
            busiest = current
        maximum = max(maximum, current["enclosed"])
    peak = max(balances)
    return dict(days=days, sales=len(rows), first=first, best=best, most_sales=busiest,
                max_fully_enclosed=maximum, peak=peak,
                peak_at=boundary(([start]+exits)[balances.index(peak)])["time"],
                close=balances[-1], gained_3_in_72h=best["net"] >= 3, reached_11=peak >= 11)


def match(actual, recorded, key):
    if type(actual) is dict:
        assert actual.keys() == recorded.keys(), key
        for field in actual:
            match(actual[field], recorded[field], f"{key}.{field}")
    else:
        if isinstance(actual, D):
            recorded = D(recorded)
        assert type(actual) is type(recorded) and actual == recorded, (key, actual, recorded)


@cache
def ledgers():
    raw = pinned(ROUND / "Sales.csv", "09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f")
    review = pinned(ROUND / "Review.md", "ca9c95bf69378026644524e36dc5c383c8f01d86d72d68040bfb77cc11520fd3")
    result = json.loads(pinned(RESULT, "5d825913153f4741a8ba3774d6f939d2880871575a89698a6a02040475f4cff4"))
    all_sales = list(csv.DictReader(raw.splitlines()))
    accounts = {}
    for window, feed, micro in product(("full", "restart"), ("kucoin", "binance"), ("0", "200")):
        key = "|".join((window, feed, micro))
        rows = [s for s in all_sales if (s["window"], s["feed"], s["micro"]) == (window, feed, micro)]
        start = datetime(2025 if window == "full" else 2026, 8, 1, tzinfo=timezone.utc)
        ledger = rebuild(start, rows)
        match(ledger, result[key], key)
        labels = (window.capitalize(), "KuCoin" if feed == "kucoin" else "Binance",
                  "Base" if micro == "0" else "Extra")
        line, = [s for s in review.splitlines() if s.startswith("| " + " | ".join(labels) + " |")]
        fields = [s.strip() for s in line.strip("|").split("|")]
        assert int(fields[3]) == len(rows) < 100 and D(fields[6]) == ledger["close"].quantize(D(".0001"))
        assert not ledger["gained_3_in_72h"] and not ledger["reached_11"]
        assert ledger["first"]["net"] == ledger["first"]["sales"] == 0
        assert ledger["best"]["sales"] == ledger["best"]["enclosed"] == ledger["max_fully_enclosed"] == 1
        accounts[key] = ledger
    assert len(accounts) == len(result) == 8 and sum(x["sales"] for x in accounts.values()) == len(all_sales) == 420
    return accounts


def expected():
    accounts = ledgers()
    values = {}
    for key, row in accounts.items():
        prefix = key.replace("|", "-") + "-"
        values[prefix + "gain"] = cents(row["best"]["net"])
        values[prefix + "sales"] = str(row["sales"])
        values[prefix + "close"] = usd(row["close"])
    top = max(accounts.values(), key=lambda a: a["best"]["net"])
    assert top is accounts["full|kucoin|0"]
    best = top["best"]
    start, end = best["start"], best["end"]
    assert best["symbols"] == ["ZEC"] and end["open_debit"] == 0
    credit = end["free_cash"] - start["free_cash"]
    assert credit == start["open_debit"] + best["net"]
    values.update(first=cents(top["first"]["net"], "1"), best=cents(best["net"]),
                  peak=usd(max(a["peak"] for a in accounts.values())), finish=usd(top["close"]),
                  stake=cents(start["open_debit"]), profit=cents(best["net"]), back=usd(credit),
                  before=usd(start["realized_balance"]), after=usd(end["realized_balance"]))
    (tied, free), = {(cents(a["first"]["end"]["open_debit"], "1"), usd(a["first"]["end"]["free_cash"]))
                     for k, a in accounts.items() if k.startswith("restart|")}
    values.update(tied=tied, free=free)
    return values


class Text(HTMLParser):
    void = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__()
        self.stack, self.text = [], {}

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        key = attr.get("id")
        hidden = tag in ("head", "script", "style", "template") or "hidden" in attr
        hidden |= attr.get("aria-hidden") == "true" or any(t[2] for t in self.stack)
        if key and not hidden:
            assert key not in self.text, f"Duplicate {key}"
            self.text[key] = ""
        if tag not in self.void:
            self.stack.append((tag, key, hidden))

    def handle_endtag(self, tag):
        if tag not in self.void:
            assert self.stack and self.stack.pop()[0] == tag, tag

    def handle_data(self, value):
        if self.stack and not self.stack[-1][2]:
            for _, key, _ in self.stack:
                if key:
                    self.text[key] += value


def check(html):
    labels = Text()
    labels.feed(html)
    labels.close()
    assert not labels.stack
    for key, value in expected().items():
        actual = labels.text.get(key, "").strip()
        assert actual == value, (key, actual, value)
    return True


if __name__ == "__main__":
    raw = PAGE.read_bytes()
    check(raw.decode("utf-8-sig"))
    print("PASS 420 sale records, 8 ledgers and 35 fields", sha256(raw).hexdigest())
