"""PIP-82 scratch calculations. No project imports, files, observations or side effects."""
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil, floor


CASES = ("none", "target", "both")
RENT = {"none": F(0), "target": F(46041), "both": F(182619, 2)}
CUT = 3000
CEILING = 820000
MINIMUM = 420000
SLOT = 1798417800
LENGTH = 10800
RANGES = ((900, 1800), (2700, 3300))


def rat(x):
    return F(str(x))


def measure_input(units, rate):
    """Whole micro-USDC. Measured sizing budgets both deposits in all scenarios."""
    if type(units) is not int or not MINIMUM <= units <= CEILING:
        return None
    r = rat(rate)
    wanted = max(floor(units / r), ceil(MINIMUM / min(r, 1)))
    capacity = lambda setup: floor((CEILING - CUT - setup) / max(r, F(1)))
    first = min(wanted, capacity(F(300000)))
    if floor(units / r) > first:
        return min(wanted, capacity(RENT["both"]))
    return first


@dataclass(frozen=True)
class Cash:
    changed: bool
    cap: bool
    standard: bool
    mark: bool
    strict: bool
    margin: F

    @property
    def opens(self):
        return (not self.changed and self.cap and self.standard and self.mark and self.strict)


def compare(old, later, case):
    """Idealized conditional checks for a same or smaller lot only. Values in microdollars."""
    if later["units"] > old["units"]:
        raise ValueError("Insufficient original units")
    qty = old["entry"]
    r, s = rat(old["price"]), rat(later["price"])
    debit = qty * max(r, F(1))
    immediate = old["proceeds"] * min(r, F(1))
    sale = later["proceeds"] * min(s, F(1))
    opening_fee = max(CUT, rat(old["cost"]))
    later_fee = max(CUT, rat(later["cost"]))
    basis = debit + opening_fee + RENT[case]
    # Cross-multiply rather than round prices, costs or a required minimum.
    return Cash(
        measure_input(qty, r) != qty,
        basis <= CEILING,
        100 * (immediate - opening_fee - CUT) >= 95 * debit,
        97 * qty * min(r, F(1)) - 100 * CUT > 85 * basis,
        100 * (immediate - CUT) > 85 * basis,
        sale - later_fee - basis,
    )


def band(a, b):
    """Index 0 for lower, 1 flat, 2 small rise, 3–6 at each positive threshold."""
    left, right = rat(a), rat(b)
    if right <= left:
        return int(right == left)
    return 2 + sum(1000 * (right - left) >= k * left for k in (7, 20, 50, 100))


def first_in(records, anchor, lo, hi):
    """Choose before any later quality or price checks. Do not advance after failures."""
    start = rat(anchor["at"])
    matches = [r for r in records if lo <= rat(r["at"]) - start <= hi]
    return min(matches, key=lambda r: rat(r["at"]), default=None)


def population(visits, start, end):
    """Independent pool grouping. Pool reappearance in a new interval resets the count."""
    first, repeat, base = [], [], []
    for rows in visits.values():
        within = sorted((q for q in rows if start <= q["at"] < end),
                        key=lambda r: (r["at"], r["cycle"]))
        base.extend(within)
        approvals = [q for q in within if q["approved"]]
        first.extend(approvals[:1])
        repeat.extend(approvals[1:])
    return base, first, repeat


def diagnose(values, anchor, lo, hi):
    """Join table using exact time comparisons before testing any prices."""
    when = rat(anchor["at"])
    candidate = first_in(values, anchor, lo, hi)
    multiplicity = lambda row: sum(rat(v["at"]) == rat(row["at"]) for v in values)
    if multiplicity(anchor) > 1:
        return "tied_anchor", None
    if not anchor["clean"]:
        return "anchor_history", None
    if candidate is None:
        return "absent", None
    if multiplicity(candidate) > 1:
        return "tied_later", None
    if candidate["cycle"] <= anchor["cycle"]:
        return "cycle", None
    if not candidate["clean"]:
        return "later_history", None
    if rat(candidate["at"]) <= when or candidate["pool"] != anchor["pool"]:
        raise ValueError("Invalid synthetic join")
    return "paired", candidate


def screening(anchor, case):
    if anchor["quote_kind"] != "bound":
        return "unpriced"
    lot = anchor["lot"]
    sized = measure_input(lot["entry"], lot["price"])
    if sized is None:
        return "outside"
    x = compare(lot, lot, case)
    checks = (
        (not x.changed, "different"), (x.cap, "cost"), (x.mark, "ceiling"),
        (x.standard, "return"), (x.strict, "stop"),
    )
    return next((label for ok, label in checks if not ok), "screen")


def inspect(rows, a, lo, hi):
    labels = ("below", "zero", "small", "p07", "p2", "p5", "p10")
    why, b = diagnose(rows, a, lo, hi)
    out = dict.fromkeys(("chart", "quantity", "decimals", "chart_time", "sale_time"), "unavailable")
    out["match"] = why
    up = False
    if b:
        timebin = lambda stamp: "inside" if lo <= rat(stamp)-rat(a["at"]) <= hi else "outside"
        marks = [q["observed"] for q in (a, b)]
        readings = [d[k] for d in marks for k in ("price", "observed_at")]
        try:
            valid = all(type(x) in (float, int) and rat(x) > 0 for x in readings)
        except (ValueError, OverflowError):
            valid = False
        if not valid:
            out["chart"] = "invalid"
        elif any(not 0 <= rat(q["at"]) - rat(m["observed_at"]) <= 90 for q, m in zip((a, b), marks)):
            out["chart"] = "age"
        elif rat(marks[1]["observed_at"]) <= rat(a["at"]):
            out["chart"] = "unordered"
        else:
            index = band(*[v["price"] for v in marks])
            up = index > 2
            out.update(chart=labels[index], chart_time=timebin(marks[1]["observed_at"]))
        if a["quote_kind"] != "bound":
            out["quantity"] = "anchor_quote"
        elif b["quote_kind"] != "bound":
            out["quantity"] = "later_quote"
        else:
            x, y = a["lot"], b["lot"]
            scales = {x["scale"], y["scale"]}
            if rat(y["buy"]) <= rat(a["at"]):
                out["quantity"] = "unordered"
            elif None not in scales and len(scales) > 1:
                out["quantity"] = "scale"
            else:
                delta = y["units"] - x["units"]
                out["quantity"] = {1: "more", 0: "same", -1: "partial"}[(delta > 0) - (delta < 0)]
                out["decimals"] = "missing" if None in scales else "both"
                out["sale_time"] = timebin(y["sale"])
    for case in CASES:
        stage = screening(a, case)
        verdict = dict(input=stage, cash="unavailable", eligible="unavailable", exact="unavailable",
                       gain="unmatched" if up else "none")
        if out["quantity"] in {"same", "partial"}:
            economics = compare(a["lot"], b["lot"], case)
            result = "over" if economics.margin > 0 else "low"
            verdict["cash"] = result
            if economics.opens:
                verdict["eligible"] = result
                if out["decimals"] == "both" and out["quantity"] == "same":
                    verdict["exact"] = result
                    if up:
                        verdict["gain"] = result
        out[case] = verdict
    return out
