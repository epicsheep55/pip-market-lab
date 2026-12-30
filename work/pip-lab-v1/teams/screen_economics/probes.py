"""Synthetic PIP-70 challenge. No data reader, app import, wallet object or order operation."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
import json
import sys

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[3]
VENUE_PIN = "961e3e4164d6badc14fcef104fa1989325802165effefad55ba171992979bde0"
SOURCE = {
    "work/pip-lab-v1/quote_lots/quantities.py": "a6d4e67b2d62987aa88696da6a072bc1207c17c257de3e40b362172de5b65563",
    "work/pip-lab-v1/quote_lots/record.py": "95aace942f4bf0849982de2aa15ca9a9a9274d96c23b073799780208fb868bdc",
    "work/pip-lab-v1/price_limits/limits.py": "755eba052398714a34f15c7fe83229df0a3dd23d5e483921ed82f74119652f7c",
    "work/pip-lab-v1/visits/review.py": "537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d",
    "outputs/crypto_consensus/data/cost_preview.py": "4b67a99259b8b4a5d9fce5b8523e3d994779994999386c8967b9a92081b851b5",
    "outputs/crypto_consensus/data/market_checks.py": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    "outputs/crypto_consensus/core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
}


def check(ok):
    if not ok:
        raise ValueError("probe failed")


def check_sources():
    prior = (BASE.parent / "venue_fit/Sources.json").read_bytes()
    check(sha256(prior).hexdigest() == VENUE_PIN)
    pinned = json.loads(prior)["files"]
    sources = dict(SOURCE)
    for name in ("live/admission", "live/tokens", "live/preflight", "live/exchange",
                 "agents/trade", "agents/proof", "data/entry_quotes", "data/route_preview"):
        path = "outputs/crypto_consensus/" + name + ".py"
        sources[path] = pinned[path]
    for rel, digest in sources.items():
        path = ROOT / rel
        check(path == path.resolve() and not path.is_symlink() and sha256(path.read_bytes()).hexdigest() == digest)
    return len(sources)


def model(target, rate, width, sol=60):
    """Exact fractions in microdollars. Permit arbitrary in-band rates, with no grid rounding."""
    check(type(target) is int and 420000 <= target <= 820000 and width in (165, 170))
    check(type(rate) is F and F(".995") <= rate <= F("1.005"))
    lo, hi = min(F(1),rate), max(F(1),rate)
    fee = F(sol * 50000, 1000)
    deposit = F(sol * (754475 + {165:754475, 170:767350}[width]),1000)
    baseline = ceil(420000 / lo)
    room = floor((820000 - fee - 5000*sol) / hi)
    check(room >= baseline)
    proposed = floor(target/rate)
    raw = max(baseline,min(proposed,room))
    if proposed > raw:
        raw = min(floor((820000 - fee - deposit)/hi), proposed)
    cost = raw * hi + fee + deposit
    check(cost <= 820000)
    threshold = F(85,100)*cost + fee
    return dict(raw=raw, resized=raw != target, fee_estimate=ceil(fee/100)*100,
                stop_possible=F(97,100)*raw*lo > threshold,
                need_95=ceil((F(95,100)*raw*hi + fee*2)/lo), need_stop=floor(threshold/lo)+1,
                independent_must_exceed=str(threshold))


def archive_example(target, rate, width, return_raw, lot, decimals, price):
    """Scope checks for synthetic facts, never a grading function for a real decision."""
    if rate is None:
        return "unbound_rate"
    if width not in (165,170):
        return "unverified_program"
    case = model(target, rate, width)
    if not case["stop_possible"]:
        return "impossible_mark_ceiling"
    if case["resized"]:
        return "different_size"
    if type(decimals) is not int or not 0 <= decimals <= 18:
        return "unknown_scale"
    mark = F(lot*1000000,10**decimals)*price
    if mark < F(97,100)*target*rate:
        return "preview_band_conflict"
    if return_raw < case["need_95"]:
        return "below_95"
    if return_raw < case["need_stop"] or mark <= F(case["independent_must_exceed"]):
        return "below_stop"
    return "historical_arithmetic_only"


def evidence():
    n = check_sources()
    parity = F(1)
    eligible = {}
    for width, expected in ((165,[69,70,71,72]),(170,[70,71,72])):
        yes = []
        for cents in range(42,83):
            result = model(cents*10000, parity, width)
            if result["stop_possible"] and not result["resized"]:
                yes.append(cents)
        check(yes == expected)
        eligible[str(width)] = yes
    tests = 0
    for width in (165,170):
        for milli in range(995000,1005001):
            rate = F(milli,1000000)
            for target in (420000,620000):
                check(not model(target, rate, width)["stop_possible"])
            check(model(820000, rate, width)["resized"])
            tests += 3
    cold = model(690000, parity, 170, 59)
    warm = model(690000, parity, 170, 60)
    small = model(690000, parity, 165, 60)
    check(cold["fee_estimate"] == warm["fee_estimate"] == 3000)
    check(cold["stop_possible"] and not warm["stop_possible"] and small["stop_possible"])
    exact = model(700000, parity, 170)
    check(exact["need_95"] == 671000 and exact["need_stop"] == 678164)
    check(model(700000, F("1.00000001"),170)["raw"] == 699999)
    check(model(700000, F(".999999"),170)["raw"] == 700000)
    check(model(700000, F(".999998"),170)["raw"] == 700001)
    check(model(420000, F(".9995"),170)["raw"] == 420211)
    check(model(820000, parity,170)["raw"] == 725690)
    args = [700000, parity, 170, 678164, 679000, 6, F(1)]
    variants = {
        "historical_arithmetic_only": {},
        "unbound_rate": {1:None},
        "unverified_program": {2:None},
        "unknown_scale": {5:19},
        "impossible_mark_ceiling": {0:620000},
        "different_size": {0:820000},
        "below_95": {3:670999},
        "below_stop": {3:678163},
        "preview_band_conflict": {4:678999},
    }
    for expected, edits in variants.items():
        check(archive_example(*(edits.get(i,x) for i,x in enumerate(args))) == expected)
    for unknown in (True,None,-1,255):
        check(archive_example(*args[:5],unknown,args[-1]) == "unknown_scale")
    return dict(synthetic_only=True, source_count=n, rate_grid_checks=tests,
                unchanged_whole_cents_at_par=eligible, outcome_probes=list(variants),
                common_fee_different_result={"59_SOL_170":cold,"60_SOL_170":warm,"60_SOL_165":small},
                positive_control=exact)


if __name__ == "__main__":
    check(sys.argv[1:] in ([], ["--record"]))
    data = json.dumps(evidence(),sort_keys=True,indent=2).encode() + b"\n"
    file = BASE / "Receipt.json"
    if sys.argv[1:]:
        with file.open("xb") as f:
            f.write(data)
    check(data == file.read_bytes())
    print("Static and synthetic checks matched",sha256(data).hexdigest())
