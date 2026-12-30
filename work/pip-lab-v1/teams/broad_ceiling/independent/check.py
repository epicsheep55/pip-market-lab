"""Independent PIP-290 arithmetic. No files, external services, or mutable state."""
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction


def _value(field):
    # The source contract supplies normalized decimal strings or None.
    return Fraction(Decimal(field)) if field is not None else None


def _usable(visit):
    """Test identity against the entire visit before any economic filtering."""
    if visit is None or visit["status"] != "complete":
        return None
    grouped = defaultdict(list)
    occupied = defaultdict(int)
    tickers = defaultdict(set)
    for row in visit["rows"]:
        identifier = row["id"]
        grouped[identifier].append(row)
        occupied[row["rank"]] += 1
        if identifier and row["symbol"]:
            tickers[row["symbol"]].add(identifier)

    usable = {}
    for identifier, bucket in grouped.items():
        if not identifier or len(bucket) != 1:
            continue
        row = bucket[0]
        if not (row["slug"] and row["rank"] and row["active"] is True):
            continue
        if occupied[row["rank"]] != 1 or len(tickers[row["symbol"]]) != 1:
            continue
        price = _value(row["price"])
        if price is not None and price > 0:
            usable[identifier] = row
    return usable


def _ordered(entries):
    """Apply entry-only constraints and sort by the frozen PIP-236 rule."""
    scores = {}
    for identifier, row in entries.items():
        cap, volume, h, d, w = map(_value, (row["cap"], row["volume"], row["h"],
                                          row["d"], row["w"]))
        if None in (cap, volume, h, d, w):
            continue
        if cap < 10**8 or volume < 10**7:
            continue
        if not (0 < h <= 5 and 1 <= 4 * d <= 60 and 0 < w <= 60):
            continue
        scores[identifier] = (min(h * 24 * 7, d * 7, w), volume, -int(identifier))
    return sorted(scores, key=scores.get, reverse=True)


def _gain(row, sale, bps):
    """Spend the full ticket including the entry charge and sell those units."""
    entry = _value(row["price"])
    exit_price = _value(sale["price"])
    charge = Fraction(bps, 10_000)
    units = Fraction(620) / (entry + entry * charge)
    gross_receipt = units * exit_price
    return gross_receipt - gross_receipt * charge - 620


def _case(order, k, before, after):
    universe = tuple(sorted(order, key=int))
    chosen = tuple(order[:k])
    statuses, ratios = {}, {}
    for identifier in universe:
        old = before[identifier]
        if after is None:
            state = "unknown"
        elif identifier not in after:
            state = "missing"
        else:
            new = after[identifier]
            if (old["slug"], old["symbol"]) != (new["slug"], new["symbol"]):
                state = "changed"
            else:
                state = "matched"
                ratios[identifier] = _value(new["price"]) / _value(old["price"])
        statuses[identifier] = state
    if before is None or after is None:
        state = "unknown"
    elif len(ratios) != len(universe):
        state = "incomplete"
    elif k == 0:
        state = "idle"
    else:
        state = "observed"

    fees = {}
    for bps in (20, 50):
        gains = {i: _gain(before[i], after[i], bps) for i in ratios}

        def net(ids):
            return sum((gains[i] for i in ids), Fraction())

        f = dict.fromkeys(("ranked", "uniform", "forced", "cash", "forced_net", "cash_net"))
        if state != "unknown" and all(i in gains for i in chosen):
            f["ranked"] = net(chosen)
        if state in ("observed", "idle"):
            by_profit = sorted(universe, key=lambda i: (gains[i], -int(i)), reverse=True)
            forced = tuple(by_profit[:k])
            optional = tuple(i for i in forced if gains[i] > 0)
            # Each name has inclusion weight k/n in a uniform draw without replacement.
            expectation = net(universe) * Fraction(k, len(universe)) if k else Fraction()
            f.update(uniform=expectation, forced=forced, cash=optional,
                     forced_net=net(forced), cash_net=net(optional))
        fees[bps] = f
    return dict(eligible=universe, selected=chosen, k=k, state=state,
                status=statuses, ratios=ratios, fees=fees)


def pair(left, right):
    """Evaluate one scheduled pair. Receipt validity and adjacency belong upstream."""
    before, after = _usable(left), _usable(right)
    all_names = _ordered(before or {})
    top = [i for i in all_names if before[i]["rank"] <= 100]
    limit = min(5, len(top))
    return {
        "core": _case(top, limit, before, after),
        "broad": _case(all_names, min(5, len(all_names)), before, after),
        "matched": _case(all_names, limit, before, after),
    }


def rate(summed_ratios, ticket_count):
    """Signed per-side bps where equal-ticket sale proceeds equal the initial spend."""
    if ticket_count == 0:
        return None
    principal = 620 * ticket_count
    gross = 620 * Fraction(summed_ratios)
    return (gross - principal) * 10_000 / (gross + principal)


def leave(rows):
    """Remove all legs of the best positive total by ID without refilling its slots."""
    by_id = defaultdict(Fraction)
    for period in rows:
        for identifier, change in period.items():
            by_id[identifier] += change
    best = max((i for i in by_id if by_id[i] > 0),
               key=lambda i: (by_id[i], -int(i)), default=None)
    remaining = sum((v for i, v in by_id.items() if i != best), Fraction())
    return best, remaining
