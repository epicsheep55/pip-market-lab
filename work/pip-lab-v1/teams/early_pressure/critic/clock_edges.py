"""PIP-199 synthetic Window checks. Import only. Never call the projection reader."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PINS = {"../score.py": "7653cf2ad00a1a3d98443f6c1df78c07516185e070741a42cc9f1a2f74de2efe",
        "Clock-plan.md": "c02ca419522a559eb17cd771a988289628399faa012c743ef810c3bf01d36187"}
for file, digest in PINS.items():
    if sha256((HERE / file).read_bytes()).hexdigest() != digest:
        raise ValueError(f"Changed {file}. Preserve previous results.")
sys.path.insert(0, str(HERE))
from challenge import policy, PIN
from score import Window


def demand(value, reason):
    if not value:
        raise ValueError(reason)


class FakeMath:
    class Snapshot:
        pass

    def __init__(self, mark, condition):
        self.mark = mark
        self.condition = condition
        self.position = object()
        self.calls = []

    def entry(self, view, stake, mark, reduction):
        demand((stake, mark, reduction) == (620_000, self.mark, 75), "precheck inputs")
        self.calls.append("buy")
        return ("impact", None) if self.condition == "entry" else ("priced", self.position)

    def liquidation(self, view, position, mark, reduction):
        demand((mark, reduction) == (self.mark, 75), "precheck prices")
        demand(position is self.position, "full quantity")
        self.calls.append("sell")
        # A deliberately low, but priceable, indicative sale is not a passing 95% minimum.
        return ("reserve", None) if self.condition == "reverse" else ("priced", 1)


class SyntheticReader:
    def __init__(self, mark, condition):
        self.condition = condition
        self.m = FakeMath(mark, condition)
        self.calls = []

    def observation(self, prior, latest):
        pair = (prior["at"], latest["at"])
        self.calls.append(pair)
        if latest["at"] == 299:
            demand(pair == (240, 299), "stale selection pair")
            if self.condition in ("stale", "fee_change", "same_transaction", "malformed"):
                return self.condition
        if latest["tag"] != "none":
            return latest["tag"]
        return self.m.Snapshot()


class Harness:
    def __init__(self, interval, clock, condition="valid"):
        base = 300 if interval == "opening" else 23*3600 + 15*60
        offset = 1380 if clock == "shifted" else 0
        self.start = base + offset
        opening = {("opening", 0): 104_220_000, ("opening", 1380): 104_310_000,
                   ("late", 0): 105_280_000, ("late", 1380): 105_260_000}[interval, offset]
        self.reader = SyntheticReader(opening, condition)
        # Label bars by closing second. Provide exactly 16 pre-window closes.
        closes = {self.start + 300 + 60*j: opening + 7*j for j in range(16)}
        earlier = SimpleNamespace(p=policy, read=lambda _: dict(
            admission=policy.admission(opening), context=dict(visible=1, all_five=1)))
        self.window = Window(clock, interval, base, closes, self.reader, earlier)
        demand(self.window.start == self.start and self.window.end == self.start+1265, "bounds")
        demand(self.window.marks == list(closes.values()), "previous completed minute")
        self.alias = object()
        self.asset = object()
        for j in range(5):
            self.at(j*60, side="buy")
            self.at(j*60+59, side="sell")
        demand(self.window.roster is None, "premature selection")

    def at(self, t, side="buy", tag="none", outside=False):
        event = SimpleNamespace(ts=self.start+t, pool=object() if outside else self.alias,
                                mint=self.asset, slot=t, side=side, token_2022=t < 300)
        self.window.observe(event, {"tag": tag, "at": t})

    def reject(self, t):
        try:
            self.at(t)
        except AssertionError:
            return
        raise ValueError("out-of-window time accepted")


def run():
    counts = Counter()
    for period in ("opening", "late"):
        for clock in ("original", "shifted"):
            counts["schedules"] += 1
            probe = Harness(period, clock)
            probe.reject(-1)
            probe.reject(1265)
            counts["outside_rejected"] += 2
            for t in range(300, 305):
                probe.at(t)
                demand(not probe.window.cells[probe.alias], "guard entered window")
                counts["guard_seconds"] += 1
            window = probe.window
            frozen = window.roster
            demand(probe.reader.calls == [(240, 299)], "guard changed pair")
            demand(probe.reader.m.calls == ["buy", "sell"], "indicative order")
            demand(frozen["eligible"] == [probe.alias], "priceable but small amount")
            demand(window.books[probe.alias].modern, "late record changed selection metadata")
            probe.at(304, outside=True)
            demand(len(window.previous) == 1, "post-cutoff admission")
            for j in range(16):
                t = 305 + j*60
                probe.at(t, tag="broken")
                probe.at(t+1)
                probe.at(t+59)
                demand(window.cells[probe.alias][j] == (probe.start+t, "broken"), "first replaced")
                demand(probe.reader.calls[-1] == (t-1, t), "last intervening predecessor")
                counts["invalid_first_preserved"] += 1
            demand(window.roster is frozen, "late reselection")
            for omitted in range(16):
                probe = Harness(period, clock)
                for j in range(16):
                    if j == omitted:
                        continue
                    t = 305 + 60*j + 59
                    probe.at(t)
                    stored = probe.window.cells[probe.alias]
                    demand(stored[j][0] == probe.start+t, "late shifted minute")
                    counts["last_legal_second"] += 1
                cells = probe.window.cells[probe.alias]
                demand(omitted not in cells and len(cells) == 15, "gap filled")
                counts["whole_missing_windows"] += 1
            for condition, prefix, reasons in (
                ("stale", "pair_stale", []), ("same_transaction", "pair_same_transaction", []),
                ("malformed", "pair_malformed", []), ("fee_change", "pair_fee_change", []),
                ("entry", "entry_impact", ["buy"]), ("reverse", "reverse_reserve", ["buy", "sell"])):
                probe = Harness(period, clock, condition)
                # Several later clean prices cannot rescue an invalid selection-time check.
                for second in (300, 304, 305, 310, 364, 365):
                    probe.at(second)
                outcome = probe.window.roster
                demand(outcome["screening"]["excluded"] == {prefix: 1}, "rejection stage")
                demand(not outcome["eligible"] and len(outcome["active"]) == 1, "post-failure promotion")
                demand(probe.reader.m.calls == reasons, "wrong precheck order")
                counts["synthetic_refusals"] += 1
    return dict(counts)


if __name__ == "__main__":
    demand(sys.argv[1:] in ([], ["--record"]) and __debug__, "arguments or assertions")
    result = dict(scope="Synthetic Window behavior. Upstream statuses are stubbed.",
                  counts=run(), pins={**PINS, **PIN}, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    data = (json.dumps(result, indent=2) + "\n").encode()
    path = HERE / "Clocks.json"
    if sys.argv[1:]:
        with path.open("xb") as output:
            output.write(data)
    demand(path.read_bytes() == data, "preserve earlier receipt")
    print(result["counts"])
