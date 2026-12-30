"""PIP-199. Only completed selection minutes enter either ranking."""
from collections import Counter
from fractions import Fraction

BUY, SELL, MIXED = 1, 2, 3


def minute_pressure(masks):
    """A slot with both sides contributes one observation and neutral direction."""
    counts = Counter(masks.values())
    if not masks or not set(counts).issubset({BUY, SELL, MIXED}):
        raise ValueError("Expected a complete, nonempty minute of clean slot masks")
    return Fraction(counts[BUY] - counts[SELL], len(masks) + 2)


def pressure(minutes):
    if len(minutes) != 5:
        raise ValueError("Expected five completed minutes")
    shares = [minute_pressure(bucket) for bucket in minutes]
    return sum(shares) - max(0, *shares)


class Book:
    def __init__(self, asset):
        self.asset = asset
        self.modern = None
        self.slots = [set() for _ in range(5)]
        self.clean = [{} for _ in range(5)]
        self.prior, self.last = None, None

    def add(self, minute, slot, side, modern, event):
        if (type(minute) is not int or minute not in range(5) or side not in ("buy", "sell")
                or type(modern) is not bool):
            raise ValueError("Bad minute or side")
        self.slots[minute].add(slot)
        if event["tag"] == "none":
            group = self.clean[minute]
            group[slot] = group.get(slot, 0) | (BUY if side == "buy" else SELL)
        self.modern = modern
        self.prior, self.last = self.last, event

    def sell_slots(self):
        return {slot for minute in self.clean[-2:] for slot, sides in minute.items() if sides & SELL}

    def activity(self):
        sizes = [len(bucket) for bucket in self.slots]
        return -min(sizes), -sum(sizes)

    def pressure(self):
        return pressure(self.clean)


def distinct(keys, books):
    selected, seen = [], set()
    for key in keys:
        asset = books[key].asset
        if asset not in seen:
            selected.append(key)
            seen.add(asset)
    return selected


def choose(books, precheck):
    """Both rankings use a single deduplicated candidate set, before any j=0 data."""
    active = sorted((key for key, b in books.items() if all(b.slots)),
                    key=lambda key: (*books[key].activity(), key))
    qualified = []
    excluded = Counter()
    for key in active:
        book = books[key]
        if not all(book.clean):
            excluded["missing_clean_minute"] += 1
        elif len(book.sell_slots()) < 2:
            excluded["too_few_recent_sell_slots"] += 1
        else:
            reason = precheck(book.prior, book.last)
            if reason == "priced":
                qualified.append(key)
            else:
                excluded[reason] += 1
    eligible = distinct(qualified, books)
    if len(qualified) > len(eligible):
        excluded["repeated_asset"] += len(qualified) - len(eligible)
    scores = {key: books[key].pressure() for key in eligible}
    by_pressure = sorted(eligible, key=lambda key: (-scores[key], *books[key].activity(), key))
    tie_across_third = len(eligible) >= 4 and scores[by_pressure[2]] == scores[by_pressure[3]]
    original = distinct(active, books)[:3]
    entrants = {"archive": original, "activity": eligible[:3], "pressure": by_pressure[:3]}
    assert len(active) == len(eligible) + sum(excluded.values())
    assert set(by_pressure) == set(eligible)
    return dict(active=active, eligible=eligible, by_pressure=by_pressure, entrants=entrants,
                scores=scores, screening=dict(visible=len(books), active=len(active),
                excluded=dict(excluded), eligible=len(eligible),
                positive=sum(score > 0 for score in scores.values()),
                zero=sum(score == 0 for score in scores.values()),
                negative=sum(score < 0 for score in scores.values()),
                tie_across_third=tie_across_third,
                shared_top=len(set(eligible[:3]) & set(by_pressure[:3])),
                old_and_activity=len(set(original) & set(eligible[:3])),
                old_and_pressure=len(set(original) & set(by_pressure[:3]))))
