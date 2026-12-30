"""Offline manufactured controls. No historical projection is opened by these tests."""
from collections import Counter
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "creative_pools")]
import moves
import policy
import ranker
from score import Window


def make_book(asset, order):
    sample = ranker.Book(asset)
    for minute, sides in enumerate(order):
        for seq, directions in enumerate(sides):
            for side in directions:
                sample.add(minute, 100 * minute + seq, "buy" if side == "B" else "sell", True,
                           dict(tag="none"))
    return sample


class SimulatedMath:
    class Snapshot:
        def __init__(self, take):
            self.take = take

    @staticmethod
    def entry(view, face, price, cut):
        assert isinstance(view, SimulatedMath.Snapshot) and face == 620000
        return "priced", 700 - cut

    @staticmethod
    def liquidation(view, units, price, cut):
        assert units == 700 - cut
        return ("priced", view.take) if view.take else ("impact", 0)

    @staticmethod
    def charge(price, units):
        assert units == 50000
        return (price * units + 999_999_999) // 1_000_000_000


def cases():
    counts = Counter()
    for template in product((1, 2, 3), repeat=5):
        score = ranker.pressure([{0: flag} for flag in template])
        values = [{1: 1, 2: -1, 3: 0}[flag] for flag in template]
        assert score == Fraction(sum(values)-max(0, max(values)), 3)
        counts["rank_patterns"] += 1
    mixed = make_book(0, [["BBS"]]*5)
    assert mixed.pressure() == 0 and len(mixed.sell_slots()) == 2
    persistent = make_book(1, [["B", "B", "S"]]*5)
    isolated = make_book(2, [["B"]*200, ["BS"], ["BS"], ["BS"], ["BS"]])
    assert isolated.pressure() == 0 < persistent.pressure()
    choices = ranker.choose({0: mixed, 1: persistent, 2: isolated}, lambda a, b: "priced")
    assert choices["entrants"]["pressure"][0] == 1
    assert choices["entrants"]["activity"][0] == 1
    shared = ranker.choose({0: mixed, 1: mixed, 2: isolated}, lambda a, b: "priced")
    assert shared["screening"]["eligible"] == 2
    tied = ranker.choose({i: make_book(i, [["BS"]]*5) for i in range(6)}, lambda a, b: "priced")
    assert tied["screening"]["tie_across_third"] and tied["entrants"]["pressure"] == [0, 1, 2]
    counts["selection_controls"] += 5
    for mask in range(1 << 13):
        values = [61_999 if mask & (1 << j) else None for j in range(13)]
        state = moves.classify(values)
        assert state["prices"] == mask.bit_count()
        assert state["large"] == ("below" if mask.bit_count() == 13 else "unknown")
        values[-1] = 62_000
        item = moves.classify(values)
        assert item["large"] == "witnessed" and item["first_large"] == 15
        assert item["double"] == ("below" if item["prices"] == 13 else "unknown")
        values[0] = 620_000
        item = moves.classify(values)
        assert item["first_large"] == item["first_double"] == item["peak_window"] == 3
        counts["price_masks"] += 3
    marks = [100_000_000] + [100_000_001] * 15
    for cut in (75, 150):
        rows = [(i, SimulatedMath.Snapshot(692_000)) for i in range(16)]
        assert moves.reprice(rows, marks, SimulatedMath, cut)["large"] == "below"
        rows[3] = 3, "absent"
        assert moves.reprice(rows, marks, SimulatedMath, cut)["large"] == "unknown"
        rows[4] = 4, SimulatedMath.Snapshot(692_001)
        assert moves.reprice(rows, marks, SimulatedMath, cut)["first_large"] == 4
        rows[0] = None, "absent"
        assert moves.reprice(rows, marks, SimulatedMath, cut)["prices"] == 0
        counts["entry_size_and_fee_rounding"] += 4
    checks = [None]+[policy.Exit(60*i, 620_000, 1, 630_000, 5_000) for i in range(1, 16)]
    assert policy.follow(625_000, checks, "strict", "separate")["due"] == 15
    checks[1] = policy.Exit(60, 620_000, 1, 630_001, 5_000)
    checks[3] = policy.Exit(180, 620_000, 1, 610_000, 5_000)
    sale = policy.follow(625_000, checks, "strict", "separate")
    assert sale["due"] == 3 and sale["change"] == -20_000
    checks[1] = policy.Exit(60, 531_250, 1, 690_000, 5_000)
    assert policy.follow(625_000, checks, "strict", "separate")["reason"] == "stop"
    checks[3] = "absent"
    for cover in ("strict", "observed"):
        assert policy.follow(625_000, checks, cover, "clock")["status"] == "unresolved_sale"
    checks[1] = "absent"
    assert policy.follow(625_000, checks, "strict", "separate")["status"] == "unresolved_check"
    counts["clock_and_fee_controls"] += 6
    # Where an early event lacks a usable pair, a later observation may not replace it.
    book = make_book(3, [["B", "S"]]*5)
    window = Window.__new__(Window)
    window.start, window.cutoff, window.end = 0, 300, 1265
    window.books, window.roster = {3: book}, None
    window.previous_run = dict(context=dict(visible=1, all_five=1))
    window.previous, window.cells = {}, {}
    window.precheck = lambda a, b: "priced"
    window.reader = SimpleNamespace(observation=lambda prior, this: (prior["tag"], this["tag"]))
    for second, grade in ((304, "earlier"), (305, "failed"), (306, "better"), (365, "later")):
        window.observe(SimpleNamespace(pool=3, mint=3, ts=second), dict(tag=grade))
    assert window.cells[3][0] == (305, ("earlier", "failed"))
    assert window.cells[3][1] == (365, ("better", "later"))
    counts["first_window_and_predecessor"] += 2
    return dict(synthetic=True, counts=counts, total=sum(counts.values()))


if __name__ == "__main__":
    print(json.dumps(cases(), sort_keys=True))
