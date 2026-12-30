"""Compare leaders on original and retained exits, without changing the omission rule."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43",
         "r47", "r49", "r51", "r55")
KEYS = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
EDGES = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01")


def money(x):
    return format(x, "f") if x else "0"


def block(stamp):
    dt = datetime.strptime(stamp, "%Y-%m-%dT%H:00Z")
    if dt.strftime("%Y-%m-%dT%H:00Z") != stamp or not EDGES[0] <= stamp[:10] < EDGES[-1]:
        raise ValueError("Invalid UTC block timestamp")
    return "ABCD"[sum(stamp[:10] >= day for day in EDGES[1:-1])]


def leader(by_coin):
    return min((s for s, v in by_coin.items() if v > 0), key=lambda s: (-by_coin[s], s), default="")


def index(rows):
    book = {r["decision"]: r for r in rows}
    if len(book) != len(rows):
        raise ValueError("Duplicate decision")
    return book


def compare(rows, path):
    original, retained = index(rows), index(path["skip"])
    if index(path["control"]) != original or not retained.keys() <= original.keys():
        raise ValueError("Purchase set differs from archived control")
    if any(original[d] != row for d, row in retained.items()):
        raise ValueError("Retained purchase terms changed")
    reference = {b: defaultdict(D) for b in "ABCD"}
    kept = {b: defaultdict(D) for b in "ABCD"}
    omitted = {b: [] for b in "ABCD"}
    for d, row in original.items():
        coin = row["symbol"]
        if not coin or not d <= row["entry"] <= row["exit"]:
            raise ValueError("Invalid purchase identity or order")
        decision_block, exit_block = block(d), block(row["exit"])
        excluded = decision_block != "A" and coin == path["blocked"][decision_block]
        if excluded == (d in retained):
            raise ValueError("Omission at the original decision was not preserved")
        credit, debit, net = (D(row[k]) for k in ("credit", "debit", "net"))
        if not all(v.is_finite() for v in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Settlement mismatch")
        reference[exit_block][coin] += credit - debit
        if d in retained:
            kept[exit_block][coin] += net
        else:
            omitted[exit_block].append(net)

    result = {}
    for prior, current in zip("ABC", "BCD"):
        training, now = reference[prior], reference[current]
        chosen = leader(training)
        if chosen != path["blocked"][current]:
            raise ValueError("Blocked coin differs from the original training leader")
        skipped_net = sum(omitted[prior], D(0))
        if sum(training.values(), D(0)) != sum(kept[prior].values(), D(0)) + skipped_net:
            raise ValueError("Training net attribution mismatch")
        positives = sorted(s for s in training if training[s] > 0)
        result[current] = dict(
            leader=chosen, current_leader=leader(now), lagged_net=money(now.get(chosen, D(0))),
            source_skipped_n=len(omitted[prior]), source_skipped_net=money(skipped_net),
            retained_source_leader=leader(kept[prior]),
            prior_positive_n=len(positives),
            reversed_coins=[s for s in positives if s in now and now[s] < 0],
            flat_coins=[s for s in positives if s in now and not now[s]],
            absent_coins=[s for s in positives if s not in now])
    return result


def analyze(cases, paths):
    if set(cases) != set(KEYS) or set(paths) != set(KEYS):
        raise ValueError("Expected 52 matched full histories")
    with localcontext() as context:
        context.prec = 60
        return {"|".join(key): compare(cases[key], paths[key]) for key in KEYS}
