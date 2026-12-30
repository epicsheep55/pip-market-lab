"""PIP-377. Synthetic cross-check of one extension and its hourly ordering."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path

here = Path(__file__).resolve().parent
code = here.parent / "retest" / "renew.py"
digest = sha256(code.read_bytes()).hexdigest()
print("renew.py SHA-256", digest)
gate = run_path(str(code))
evaluate, Unpriced = gate["evaluate"], gate["Unpriced"]
sample = run_path(str(here / "fixtures.py"))
hour, stamp, debit, sale, prices, RULE, STOP = (
    sample[k] for k in ("hour", "stamp", "debit", "sale", "prices", "RULE", "STOP"))
counts = Counter()


def expect(group, *conditions):
    if not all(conditions):
        raise AssertionError((group, counts[group], conditions))
    counts[group] += 1


def case(*, micro=0, fresh="BNB", free="7.5", end=72, stop=None, gap=None,
         bars=None, daily_price=None, rule=None):
    bars = prices() if bars is None else bars
    if stop is not None:
        if gap is not None:
            bars[hour(stop)]["open"] = D(gap)
        bars[hour(stop)]["low"] = min(STOP, bars[hour(stop)]["open"])
    if stop is not None and stop < 25:
        original = sale(stop, "stop", bars[hour(stop)]["low"], micro)
    else:
        original = sale(25, "time", daily_price or bars[hour(25)]["open"], micro)
    daily = dict(original, symbol="BNB")
    return (hour(0), daily, RULE.copy() if rule is None else rule, bars, micro,
            fresh, D(free), hour(end))


def must_withhold(label, data):
    try:
        evaluate(*data)
    except Unpriced:
        counts["missing or inconsistent"] += 1
        return
    raise AssertionError(label)


for micro in (0, 200):
    extension = sale(49, "time", ".52", micro)
    normal = sale(25, "time", ".51", micro)
    exact = 10*debit(".6000", micro)
    assert exact == D("6.012006") + D(micro)/100000
    for free, status in ((exact, "extended"), (exact+D(".000001"), "extended"),
                         (exact-D(".000001"), "close"), (D("8"), "extended")):
        result, info = evaluate(*case(micro=micro, free=free))
        expect("cash and fees", result == (extension if status == "extended" else normal),
               info["status"] == status, info["review"] == stamp(24),
               info["cap"] == min(D(".62"), free/10))
    bars = prices()
    bars[hour(17)]["close"] = D(".55")
    result, info = evaluate(*case(micro=micro, free=exact-D(".000001"), bars=bars))
    expect("cash and fees", info["status"] == "open", result == normal)
    for end, fresh, answer in ((49, "BNB", "late"), (50, "BNB", "extended"),
                               (72, "ETH", "different"), (72, "", "different")):
        result, info = evaluate(*case(micro=micro, end=end, fresh=fresh))
        expect("horizon and same nominee", info["status"] == answer,
               result == (extension if answer == "extended" else normal))
    for h, field, status in ((16, "close", "extended"), (17, "close", "close"),
                             (18, "open", "extended"), (18, "close", "extended"),
                             (19, "open", "open"), (19, "close", "extended"),
                             (20, "open", "extended"), (23, "close", "extended"),
                             (24, "close", "extended"), (25, "open", "extended"),
                             (42, "close", "extended"), (43, "open", "extended")):
        bars = prices()
        bars[hour(h)][field] = D(".64")
        result, info = evaluate(*case(micro=micro, bars=bars))
        expect("exact eligibility hours", info["status"] == status,
               result == (extension if status == "extended" else normal))

    for h in (1, 17, 23, 24, 25, 26, 42, 48):
        result, info = evaluate(*case(micro=micro, stop=h))
        expect("touch and priority", result == sale(h, "stop", STOP, micro),
               info["status"] == ("stopped" if h < 24 else "extended"))
    for h in (23, 24, 25, 48, 49):
        result, info = evaluate(*case(micro=micro, stop=h, gap=".4000"))
        expect("gap and priority", result == sale(h, "time" if h == 49 else "stop", ".4", micro),
               info["status"] == ("stopped" if h < 24 else "extended"))
    for h in (24, 25):
        result, info = evaluate(*case(micro=micro, fresh="", stop=h))
        expect("original sale priority", result == (normal if h == 25 else sale(h, "stop", STOP, micro)),
               info["status"] == "different")

# Original unit count cannot shrink when the eligibility test uses fewer units.
bars = prices()
for bar in bars.values():
    for field in bar:
        bar[field] /= 2
bars[hour(17)]["close"] = bars[hour(19)]["open"] = D(".6000")
terms = RULE | {"tick": ".00005"}
args = case(bars=bars, rule=terms)
args[1].update(sale(25, "time", ".51", 0))
args[1].update(units=D(2), buy=D(".24975"), sell=args[1]["sell"]/2)
actual, info = evaluate(*args)
expected = sale(49, "time", ".52", 0)
expected.update(units=D(2), buy=D(".24975"), sell=expected["sell"]/2)
expect("original quantity", actual == expected, info["status"] == "extended")

# Removing observations after a sale must be immaterial. Every intervening mark matters.
for h, fresh in ((1, "BNB"), (23, "BNB"), (24, "BNB"), (25, ""), (25, "BNB"),
                 (48, "BNB"), (49, "BNB")):
    stopped = h not in (25, 49) or (h == 25 and fresh == "BNB")
    data = case(stop=h if stopped else None, fresh=fresh)
    expected = evaluate(*data)
    bars = data[3]
    for t in list(bars):
        if t > hour(h):
            del bars[t]
    del bars[hour(h)]["close"]
    if not stopped:
        del bars[hour(h)]["low"]
    expect("after sale", evaluate(*data) == expected)
for h in range(1, 49):
    for field in ("low", "close"):
        data = case()
        del data[3][hour(h)][field]
        must_withhold((h, field), data)
for h, options in ((1, {}), (19, {}), (24, {"stop": 24}), (25, {"fresh": ""}),
                   (25, {"stop": 25}), (48, {"stop": 48}), (49, {})):
    data = case(**options)
    del data[3][hour(h)]["open"]
    must_withhold(("open", h), data)

# A new lot has to remain sellable at its own stress level, even though the
# original holding still has a valid ordinary mark.
for h, field in ((17, "close"), (19, "open")):
    data = case(rule=RULE | {"quote_min": ".4"})
    data[3][hour(h)].update({field: D(".45"), "low": D(".44")})
    result, info = evaluate(*data)
    expect("stressed new lot", info["status"] == field,
           result == sale(25, "time", ".51", 0))

# Full-cap shortcuts must agree with fresh arithmetic for a verified repeat.
for status in ("ok", "open", "close"):
    data = case(free="6.2")
    if status != "ok":
        data[3][hour(17 if status == "close" else 19)][status] = D(".64")
    expect("verified eligibility", evaluate(*data, shadow=status) == evaluate(*data))
try:
    evaluate(*case(free="6.199999"), shadow="ok")
except (AssertionError, Unpriced):
    counts["verified eligibility"] += 1
else:
    raise AssertionError("Full-size cached terms applied below the cap")

# A declined close, a different symbol or the end boundary makes the later
# opening unnecessary, provided that same hour never triggers a stop.
for expected_status in ("close", "different", "late"):
    data = case(fresh="" if expected_status == "different" else "BNB",
                end=49 if expected_status == "late" else 72)
    if expected_status == "close":
        data[3][hour(17)]["close"] = D(".64")
    del data[3][hour(19)]["open"]
    result, info = evaluate(*data)
    expect("eligibility priority", info["status"] == expected_status,
           result == sale(25, "time", ".51", 0))

# Deliberately change only a hypothetical sale that can never be booked
# when a renewal has already committed. Only the actual D+49 credit counts.
data = case()
for key in ("sell", "gross", "credit", "net"):
    data[1][key] = D("99")
expect("no intermediate proceeds", evaluate(*data) == evaluate(*case()))
for h in (11, 24, 25):
    data = case(stop=h if h < 25 else None, fresh="ETH")
    data[1]["credit"] = D("99")
    must_withhold(("mismatched booked receipt", h), data)
for field, value in (("buy", ".4994"), ("debit", ".4999995"), ("units", "2")):
    data = case(micro=200)
    data[1][field] = D(value)
    must_withhold(("bad original", field), data)
must_withhold("original expiry too late", case(end=25))
for h in (24, 48):
    data = case()
    data[3][hour(h)]["close"] = D("NaN")
    must_withhold(("invalid held mark", h), data)
for micro in (0, 200):
    raw = prices()
    del raw[hour(25)]
    try:
        gate["original"](hour(0), "BNB", D(".6001"), RULE, raw, micro)
    except Unpriced as failure:
        expect("unresolved retained debit", failure.debit == debit(".4990", micro))
    else:
        raise AssertionError("Missing first-day expiry did not retain debit")

assert digest == sha256(code.read_bytes()).hexdigest()
for label, n in counts.items():
    print(label, n)
print("Total cases passed", sum(counts.values()))
