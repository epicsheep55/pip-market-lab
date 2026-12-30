"""PIP-446. Independent synthetic availability checks, no historical prices.

Assume six-hour UTC reviews and the same feed and window throughout an account.
Only the raw nomination at D−168h shifts, including a blank or a choice originally
skipped for occupancy. The new account tests availability at D−1h and D+1h,
reserves the position through the sale hour and requires D+25h strictly before
the end. Synthetic sale flags represent the first 15% stop or the timed opening.
Debits and credits are arbitrary after-cost cents. This tests bookkeeping and
chronology only. It does not test fills, size calculations or a historical run.

Disproof would include taking a nearby row, feed, symbol or stale quote, importing
a pre-window choice, carrying a skipped choice forward, using an early stop to
admit a late buy, or treating a missing exit as settled cash. Missing inputs
withhold the affected result. No missing exit cancels the original debit.
"""

from datetime import UTC, datetime, timedelta
from typing import NamedTuple


H = timedelta(hours=1)
START = datetime(2024, 2, 24, tzinfo=UTC)
D = START + 168 * H  # Crosses leap day.
END = D + 72 * H


class Row(NamedTuple):
    status: str
    symbol: str = ""
    debit: int = 0
    credit: int = 0
    sale_hour: datetime | None = None
    withhold: bool = False


def review(choices, quotes, now=D, end=END, busy_through=None):
    """Return the disposition of one review, with credit due only on settlement."""
    source = now - 168 * H
    if source < START:
        return Row("warmup")
    if ("one", source) not in choices:
        return Row("missing source", withhold=True)
    symbol = choices["one", source]
    if symbol == "":
        return Row("blank")
    if busy_through is not None and now <= busy_through:
        return Row("busy", symbol)
    if now + 25 * H >= end:
        return Row("late", symbol)

    def at(offset, field):
        return quotes.get(("one", symbol, now + offset * H, field))

    if at(-1, "mark") is not True:
        return Row("missing mark", symbol, withhold=True)
    debit = at(1, "buy")
    if type(debit) is not int or debit <= 0:
        return Row("missing buy", symbol, withhold=True)
    unresolved = Row("unresolved", symbol, debit, withhold=True)
    missing_mark = False
    for offset in range(1, 25):
        hit = at(offset, "hit")
        if type(hit) is not bool:
            return unresolved
        if hit:
            break
        missing_mark |= at(offset, "mark") is not True
    else:
        offset = 25
    credit = at(offset, "sale")
    if type(credit) is not int or credit <= 0:
        return unresolved
    return Row("stop" if offset < 25 else "timed", symbol, debit, credit,
               now + offset * H, missing_mark)


def check():
    cases = []

    def expect(label, actual, expected):
        if actual != expected:
            raise AssertionError((label, actual, expected))
        cases.append(label)

    choices = {("one", START): "A", ("one", START + 6 * H): "B",
               ("one", D): "B", ("two", START): "B", ("one", START - 6 * H): "B"}
    quotes = {}
    for feed, symbol, clock in (("one", "A", D), ("one", "B", D),
                                ("two", "A", D), ("one", "A", D + 6 * H)):
        quotes[feed, symbol, clock - H, "mark"] = True
        quotes[feed, symbol, clock + H, "buy"] = 60
        for hour in range(1, 25):
            quotes[feed, symbol, clock + hour * H, "hit"] = False
            quotes[feed, symbol, clock + hour * H, "mark"] = True
        quotes[feed, symbol, clock + 25 * H, "sale"] = 63

    def omit(hour, field):
        reduced = quotes.copy()
        del reduced["one", "A", D + hour * H, field]
        return reduced

    timed = Row("timed", "A", 60, 63, D + 25 * H)
    unresolved = Row("unresolved", "A", 60, withhold=True)
    expect("exact lag", review(choices, quotes), timed)
    expect("all 28 warmup rows", [review(choices, quotes, START + 6*i*H)
                                    for i in range(28)], [Row("warmup")] * 28)
    absent = choices.copy()
    del absent["one", START]
    expect("source gap", review(absent, quotes), Row("missing source", withhold=True))
    blank = choices | {("one", START): ""}
    expect("blank survives", review(blank, quotes), Row("blank"))
    expect("missing mark", review(choices, omit(-1, "mark")),
           Row("missing mark", "A", withhold=True))
    expect("no alternate quote", review(choices, omit(1, "buy")),
           Row("missing buy", "A", withhold=True))
    expect("invalid buy", review(choices, quotes | {("one", "A", D + H, "buy"): 0}),
           Row("missing buy", "A", withhold=True))
    expect("busy on sale hour", review(choices, {}, busy_through=D), Row("busy", "A"))
    expect("released next hour", review(choices, quotes, busy_through=D-H), timed)
    # The raw nomination is still present even if its original status was busy.
    original = {("one", START): ("A", "busy"), ("one", START + H*6): ("B", "funded")}
    expect("source occupancy does not shift", review({k: v[0] for k, v in original.items()},
                                                     quotes), timed)
    # Adding interim marks made the old missing-mark fixture fail. B's D+5 mark
    # now exists, so D+6 reaches the missing buy. Retain both fixture states.
    prior = quotes.copy()
    del prior["one", "B", D + 5 * H, "mark"]
    expect("skipped choice expires", review(choices, prior, D + 6 * H),
           Row("missing mark", "B", withhold=True))
    expect("cannot reuse skipped A despite its quote", review(choices, quotes, D + 6 * H),
           Row("missing buy", "B", withhold=True))
    expect("missing interim mark still permits documented exit", review(choices, omit(10, "mark")),
           timed._replace(withhold=True))
    expect("ignore timed hour low", review(choices, quotes | {("one", "A", D + 25*H, "hit"): True}),
           timed)
    expect("missing low before exit", review(choices, omit(24, "hit")), unresolved)
    missing = review(choices, omit(25, "sale"))
    expect("missing timed sale", missing, unresolved)
    expect("cash still debited", 800 - missing.debit + missing.credit, 740)
    stop = quotes | {("one", "A", D + H, "hit"): True}
    expect("no fallback to timed sale", review(choices, stop), unresolved)
    stop["one", "A", D + H, "sale"] = 50
    expect("entry hour stop", review(choices, stop), Row("stop", "A", 60, 50, D + H))
    expect("terminal even with early stop", review(choices, stop, end=D + 24 * H),
           Row("late", "A"))
    expect("exclusive end", review(choices, quotes, end=D + 25 * H), Row("late", "A"))
    expect("exit inside window", review(choices, quotes, end=D + 26 * H), timed)
    return len(cases)


if __name__ == "__main__":
    print(f"PIP-446 availability: {check()} synthetic checks passed")
