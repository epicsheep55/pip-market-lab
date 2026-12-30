"""Count prior statuses only, with no pricing, replay, or return calculation."""
from collections import Counter
import csv
from datetime import date, timedelta
from hashlib import file_digest
from itertools import product
import json
from pathlib import Path


here = Path(__file__).resolve().parent
source = here.parents[2] / "source"
feeds = ("kucoin", "binance")
starts = {"full": date(2025, 8, 1), "restart": date(2026, 8, 1)}
end = date(2026, 12, 1)
times = {
    w: [f"{start + timedelta(days=i)}T{h:02d}:00Z"
        for i in range((end - start).days) for h in range(0, 24, 6)]
    for w, start in starts.items()
}


def verify(name, pin):
    with (source / name).open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == pin, name


for receipt, pin, names in [
    ("Choices.json", "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c", ["Picks.csv"]),
    ("Receipt.json", "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9", ["Reviews.csv", "Sales.csv"]),
]:
    verify(receipt, pin)
    hashes = json.loads((source / receipt).read_bytes())["files"]
    for name in names:
        verify(name, hashes[name])

with (source / "Picks.csv").open(encoding="ascii", newline="") as f:
    data = csv.reader(f)
    assert next(data) == ["decision", *feeds]
    picks = {}
    for stamp, left, right in data:
        assert stamp not in picks
        picks[stamp] = dict(zip(feeds, [left, right]))
assert list(picks) == times["full"]

keys = list(product(starts, feeds, ("0", "200")))
reviews = {k: {} for k in keys}
sales = {k: set() for k in keys}
for name, width in [("Reviews.csv", 8), ("Sales.csv", 7)]:
    with (source / name).open(encoding="ascii", newline="") as f:
        data = csv.reader(f)
        assert next(data)[:width] == "window signal execution mode micro decision symbol status".split()[:width]
        for row in data:
            w, feed, execution, mode, fee, stamp, coin = row[:7]
            if feed != execution or mode != "daily":
                continue
            k = (w, feed, fee)
            assert coin == picks[stamp][feed]
            if width == 8:
                assert stamp not in reviews[k]
                assert row[7] in ("blank", "busy", "late", "close", "open", "bought")
                assert (row[7] == "blank") == (not coin)
                reviews[k][stamp] = row[7]
            else:
                assert stamp not in sales[k]
                sales[k].add(stamp)

print("window,feed,micro,excluded,total,busy,late,close,open,bought")
for k in keys:
    w, feed, fee = k
    other = next(f for f in feeds if f != feed)
    assert list(reviews[k]) == times[w]
    assert {t for t, status in reviews[k].items() if status == "bought"} == sales[k]
    counts = {"single": Counter(), "conflict": Counter()}
    for t, status in reviews[k].items():
        own, peer = picks[t][feed], picks[t][other]
        if own and own != peer:
            counts["conflict" if peer else "single"][status] += 1
    for group, count in counts.items():
        print(*k, group, count.total(), *(count[s] for s in ("busy", "late", "close", "open", "bought")), sep=",")
