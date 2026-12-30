"""PIP-229 deterministic offline cross-checks. Use only invented positive numbers."""
from collections import Counter
from fractions import Fraction
import hashlib
import importlib.util
import itertools
import json
import math
from pathlib import Path
import random
import struct
import sys

ROOT = Path(__file__).resolve().parent
TICKERS = ("EEM", "EFA", "GLD", "IEF", "IWM", "SPY")
EQUITY = ("EEM", "EFA", "IWM", "SPY")
PIN = "7f839b4ad674ab26dec60e24061163e62e6d6c3e63db775e3b4916d47fde7996"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(file):
    ref = importlib.util.spec_from_file_location("_review_" + file.parent.name, file)
    module = importlib.util.module_from_spec(ref)
    ref.loader.exec_module(module)
    assert module.NAME == "Global breadth" and module.SYMBOLS == TICKERS
    return module.weights


def invented(first=1.0, quarter=1.5, last=2.0):
    return (first,) + (1.0,) * 8 + (quarter, 1.0, 1.0, last)


def expected(data):
    active = {
        k: Fraction(row[12]) / Fraction(row[0])
        for k, row in data.items() if row[12] > max(row[0], row[9])
    }
    winners = {}
    for region in ({"IWM", "SPY"}, {"EEM", "EFA"}):
        eligible = region.intersection(active)
        if eligible:
            leader = min(eligible, key=lambda k: (-active[k], k))
            winners[leader] = 2000 * len(eligible)
    half = 5000 - 1000 * len(active.keys() & set(EQUITY))
    for symbol in ("GLD", "IEF"):
        if symbol in active:
            winners[symbol] = half
    return winners


def verify(both):
    assert sys.version_info[:2] == (3, 12) and __debug__ and sys.dont_write_bytecode
    seal = ROOT / "Seal.json"
    assert digest(seal) == PIN
    for f, d in json.loads(seal.read_bytes())["files"].items():
        assert digest(ROOT / f) == d
    sources = [ROOT / "rule.py"]
    if both:
        sources.append(ROOT.parent / "rule.py")
    hashes = {str(f.relative_to(ROOT.parent)): digest(f) for f in sources}
    implementations = [load(p) for p in sources]
    counts = Counter()
    sums = Counter()
    report = hashlib.sha256()

    def compare(label, data, manual=None):
        truth = expected(data)
        if manual is not None:
            assert truth == manual, (label, truth, manual)
        before = tuple(data.items())
        for function in implementations:
            outcome = function(data)
            assert tuple(data.items()) == before, "Unexpected mutation"
            assert type(outcome) is dict and outcome == truth, (label, outcome, truth)
            assert list(outcome) == sorted(truth)
            assert all(type(v) is int and v > 0 for v in outcome.values())
            assert sum(outcome.values()) <= 10000
        counts[label] += 1
        sums[sum(truth.values())] += 1
        report.update(repr((before, sorted(truth.items()))).encode("ascii"))

    def reject(data):
        for function in implementations:
            try:
                function(data)
            except ValueError:
                continue
            raise AssertionError("Accepted an invalid input")
        counts["rejected"] += 1
        report.update(repr(data).encode("ascii"))

    flat = dict.fromkeys(TICKERS, (1.0,) * 13)
    up = dict.fromkeys(TICKERS, tuple(float(k) for k in range(1, 14)))
    down = dict.fromkeys(TICKERS, tuple(reversed(up["SPY"])))
    tied = {"EEM": 4000, "IWM": 4000, "GLD": 1000, "IEF": 1000}
    compare("manual", up, tied)
    compare("manual", flat, {})
    compare("manual", down, {})
    compare("manual", flat | {"GLD": invented()}, {"GLD": 5000})
    compare("manual", flat | {"IEF": invented(), "GLD": invented()}, {"GLD": 5000, "IEF": 5000})
    compare("manual", up | {"IWM": invented(1.0, 2.0, 2.0), "SPY": invented(2.0, 1.5, 2.0)},
            {"EEM": 4000, "GLD": 3000, "IEF": 3000})
    compare("manual", flat | {"EFA": invented(), "SPY": invented(), "IEF": invented()},
            {"EFA": 2000, "SPY": 2000, "IEF": 3000})
    compare("manual", flat | {"SPY": invented(0.1, 4.0, 3.0), "IWM": invented(), "GLD": invented()},
            {"IWM": 2000, "GLD": 4000})
    for mask, r, s in itertools.product(range(64), (-1, 0, 1), (-1, 0, 1)):
        data = dict(flat)
        for i, symbol in enumerate(TICKERS):
            if mask >> i & 1:
                delta = r if symbol == "EFA" else s if symbol == "SPY" else 0
                data[symbol] = invented(last=2.0 + delta / 4)
        compare("qualifier_rank_grid", data)
    for order in itertools.permutations(TICKERS):
        compare("input_order", {k: up[k] for k in order}, tied)
    tiny, huge = math.ulp(0.0), sys.float_info.max
    compare("extreme", flat | {"EEM": invented(tiny * 2, 1.0, huge),
                                  "EFA": invented(tiny, 1.0, huge),
                                  "IWM": invented(tiny, tiny * 2, tiny * 3),
                                  "SPY": invented(tiny, tiny * 2, tiny * 4)},
            {"EFA": 4000, "SPY": 4000})
    compare("extreme", flat | {"IWM": invented(3.0, 3.0, math.nextafter(3.0, 4.0)),
                                  "SPY": invented(5.0, 5.0, math.nextafter(5.0, 6.0))},
            {"SPY": 4000})
    compare("extreme", flat | {"IWM": invented(huge / 2, 1.0, huge),
                                  "SPY": invented(huge / 4, 1.0, huge)},
            {"SPY": 4000})
    for i, k in enumerate(TICKERS):
        for j in range(13):
            if j in (0, 9, 12):
                continue
            for v in (tiny, huge):
                compare("ignored_valid_values", up | {k: up[k][:j] + (v,) + up[k][j + 1:]}, tied)
        for v in (tiny, huge, math.nextafter(1.0, math.inf)):
            for other in (1.0, v):
                for row in (invented(1.0, other, v), invented(other, 1.0, v)):
                    compare("strict_boundaries", flat | {k: row})
        reject({n: x for n, x in up.items() if n != k})
        for malformed in (up[k][:-1], up[k] + (1.0,), list(up[k]), None):
            reject(up | {k: malformed})
        for j in range(13):
            for v in (None, 1, True, "", 0.0, -0.0, -1.0, math.inf, -math.inf, math.nan):
                reject(up | {k: up[k][:j] + (v,) + up[k][j + 1:]})
    for invalid in ([], (), None, {}, down | {"XYZ": invented()}, {None: invented()} | flat):
        reject(invalid)
    rng = random.Random(229)
    for _ in range(512):
        sample = {k: tuple(float(rng.randrange(1, 10000)) for _ in range(13)) for k in TICKERS}
        powers = {k: rng.randrange(-800, 800) for k in TICKERS}
        scaled = {k: tuple(math.ldexp(x, powers[k]) for x in row) for k, row in sample.items()}
        compare("separate_scales", scaled, expected(sample))
    def value():
        bits = rng.randrange(1, 0x7ff0000000000000)
        return struct.unpack(">d", bits.to_bytes(8, "big"))[0]
    for _ in range(2048):
        compare("binary64", {k: invented(value(), value(), value()) for k in TICKERS})
    assert hashes == {str(f.relative_to(ROOT.parent)): digest(f) for f in sources}
    assert 0 in sums and 10000 in sums
    result = dict(utc_date="2026-12-28", python=sys.version.split()[0],
                  test=digest(Path(__file__).resolve()), seal=PIN, rules=hashes,
                  challenged=dict(counts), valid=sum(sums.values()), invalid=counts["rejected"],
                  decisions_per_reader=sum(counts.values()), invested_basis_points=dict(sums),
                  sample_sha256=report.hexdigest(), errors=0, observed_market_rows=0)
    content = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    path = ROOT / ("Agreement.json" if both else "Challenge.json")
    if not path.exists():
        with path.open("xb") as f:
            f.write(content)
    assert path.read_bytes() == content
    print(path.name, digest(path), counts, "per reader", sum(counts.values()))


if __name__ == "__main__":
    assert sys.argv[1:] in (["independent"], ["both"])
    verify(sys.argv[1:] == ["both"])
