"""PIP-332. Independent arithmetic from sanitized receipts, never a live reader."""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from hashlib import sha256
import json
from pathlib import Path
import runpy


FIRST = 17738
BASE = Path(__file__).resolve().parents[3]
PINS = {
    "First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "screens/17738.json": "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d",
    "screens/17742.json": "be9c1b0024f386f9ee5cd7666bfbb8412f623034fe31725651f50d66e9f5d324",
}
SKIPS = {"safety", "recency", "account", "chart", "deferral", "setup", "no_reader"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def natural(x):
    return type(x) is int and x >= 0


def read(name):
    raw = (BASE / "operator" / name).read_bytes()
    require(sha256(raw).hexdigest() == PINS[name], "changed first receipt")
    return json.loads(raw, parse_float=Decimal)


def vocabulary():
    path = BASE / "route_class" / "classify.py"
    require(sha256(path.read_bytes()).hexdigest() ==
            "bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36", "label source")
    source = runpy.run_path(str(path))
    return (set(source["_EXACT"].values()) | {kind for _, _, kind in source["_IMPACT"]}
            | {"unknown", "entry_http", "exit_http"})


def audit(row):
    c = row["counts"]
    n, checks, pairs, until, now = (c[k] for k in
        ("candidates", "requested", "complete", "fresh_until_ms", "now_ms"))
    skipped, failed = row["skipped"], row["failed"]
    require(all(natural(x) for x in (n, checks, pairs, until, now, skipped, failed)), "invalid count")
    require(n == skipped + checks and checks == failed + pairs, "inconsistent counts")
    require((until > 0) == (pairs > 0) and now > 0, "invalid latest deadline")
    current = pairs > 0 and now <= until
    gap = pairs > 0 and now == until + 1
    may_be_current = current or (gap and Decimal(str(row.get("published", row["at"]))) * 1000 < now)
    return dict(candidates=n, skipped=skipped, requested=checks, failed=failed, complete=pairs,
                fresh_lower=int(current), fresh_upper=pairs if may_be_current else 0,
                one_ms_miss=int(gap))


def check_packet(screens):
    require(type(screens) is list, "screen list required")
    known = vocabulary()
    totals = dict.fromkeys(("candidates", "skipped", "requested", "failed", "complete",
                            "fresh_lower", "fresh_upper", "one_ms_miss"), 0)
    last, marks_without_checks, unknown = FIRST - 1, 0, 0
    reasons = {}
    for row in screens:
        i = row["cycle"]
        require(natural(i) and last < i < FIRST + 12, "cycle duplicate, order or range")
        last = i
        result = audit(row)
        require(Decimal(str(row["at"])) * 1000 <= row["counts"]["now_ms"], "future publication")
        labels = row["label_totals"]
        require(type(labels) is dict and set(labels) <= known and all(natural(v) for v in labels.values()),
                "invalid labels")
        require(sum(labels.values()) == result["candidates"] and
                labels.get("complete", 0) == result["complete"], "coverage mismatch")
        identified = sum(labels.get(k, 0) for k in SKIPS)
        ambiguous = labels.get("unknown", 0)
        require(identified <= result["skipped"] <= identified + ambiguous, "skip mismatch")
        unknown += ambiguous
        for label, quantity in labels.items():
            reasons[label] = reasons.get(label, 0) + quantity
        for key, value in result.items():
            totals[key] += value
        marks_without_checks += int(row.get("price_marks") is True and result["requested"] == 0)
    return dict(totals, cycles=len(screens), fresh_cycles=totals["fresh_lower"], unknown=unknown,
                marks_without_checks=marks_without_checks, measured_http_calls=None,
                identified_provider_outages=None, reasons=reasons)


def boundaries():
    offsets = (Decimal("-.1"), Decimal(0), Decimal(".1"))
    early = withheld = passes = 0
    for review in offsets:
        for deadline in offsets:
            actual = review <= deadline
            passed = review.to_integral_value(rounding=ROUND_CEILING) <= deadline.to_integral_value(rounding=ROUND_FLOOR)
            early += int(passed and not actual)
            withheld += int(actual and not passed)
            passes += int(passed)
    require((early, withheld, passes) == (0, 2, 4), "directed rounding changed")
    indistinguishable = {}
    for left, right in (("999999.2", "999999.8"), ("999999.8", "999999.2")):
        review, deadline = Decimal(left), Decimal(right)
        visible = (review.to_integral_value(rounding=ROUND_CEILING),
                   deadline.to_integral_value(rounding=ROUND_FLOOR))
        indistinguishable.setdefault(visible, set()).add(review <= deadline)
    require(indistinguishable == {(1000000, 999999): {True, False}}, "one-ms ambiguity lost")
    return dict(trials=9, false_fresh=early, valid_but_withheld=withheld, passed=passes,
                identical_millisecond_pairs=2)


def check():
    first, screen, split = (read(k) for k in PINS)
    require(first["cycle"] == screen["cycle"] == FIRST and first["published"] == screen["at"], "publication")
    require(first["counts"]["now_ms"] == int((first["at"] * 1000).to_integral_value(rounding=ROUND_CEILING)),
            "rounded first review")
    lag = screen["counts"]["now_ms"] - first["counts"]["now_ms"]
    require(lag == 1176 and (first["counts"] | {"now_ms": screen["counts"]["now_ms"]}) == screen["counts"],
            "matched aggregate")
    require(audit(first) == audit(screen) and screen["label_totals"] == {"safety": 3}, "first labels")
    packet = check_packet([screen])
    require(packet["requested"] == packet["failed"] == packet["complete"] == 0 and
            packet["marks_without_checks"] == 1 and screen["quote_health"] is False, "false coverage")

    require(split["cycle"] == 17742 and split["label_totals"] == {"safety": 2, "entry_split_refused": 1},
            "wrong second diagnostic")
    interpretations = {"entry_split_refused": "route check refused", "entry_http_400": "HTTP 400",
                       "entry_unavailable": "cause unknown"}
    for reason in interpretations:
        test = dict(split, label_totals={"safety": 2, reason: 1})
        observed = check_packet([test])
        require(audit(test) == audit(split) and observed["reasons"][reason] == 1 and
                observed["identified_provider_outages"] is None and observed["complete"] == 0,
                "same totals cannot establish source")
    for original in (screen, split):
        ambiguous = dict(original, label_totals={"safety": 2, "unknown": 1})
        require(check_packet([ambiguous])["unknown"] == 1, "unknown silently assigned")

    def two(deadline):
        return check_packet([dict(cycle=FIRST, at=999.0, label_totals={"complete": 2, "safety": 1},
            skipped=1, failed=0, counts=dict(candidates=3, requested=2, complete=2,
                                             now_ms=1000000, fresh_until_ms=deadline))])

    at_limit, rounding_gap, expired = (two(t) for t in (1000000, 999999, 999998))
    require((at_limit["fresh_lower"], at_limit["fresh_upper"]) == (1, 2), "false exact coverage")
    witnesses = ((999000, 1000000), (1000000, 1000000))
    require(len({max(w) for w in witnesses}) == 1 and
            {sum(v >= 1000000 for v in w) for w in witnesses} == {1, 2}, "lost ambiguity")
    require(rounding_gap["fresh_lower"] == 0 and rounding_gap["fresh_upper"] == 2
            and rounding_gap["one_ms_miss"] == 1 and expired["fresh_upper"] == 0, "rounding bound")
    for mutant in ([screen, screen], [dict(screen, failed=1)], [dict(screen, skipped=True)],
                   [dict(screen, label_totals={"complete": 3})],
                   [dict(screen, counts=screen["counts"] | {"fresh_until_ms": 1})]):
        try:
            check_packet(mutant)
        except ValueError:
            continue
        raise ValueError("false evidence accepted")
    return dict(first=packet, review_clock_difference_ms=lag, safety=3, clock_tests=boundaries(),
                second=check_packet([split]), same_counts_different_labels=interpretations,
                rejected_mutations=5, identical_maximum_different_fresh_counts=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
