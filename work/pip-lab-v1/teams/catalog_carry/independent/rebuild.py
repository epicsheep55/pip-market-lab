"""PIP-286. Independent arithmetic on normalized in-memory inputs only.

Holdings are current dollar values rolled by exact price relatives. A second
ledger keeps every simulated debit and credit by provider ID. There are no
imports from the lead, collector, calendar, filesystem, or network.
"""
from collections import Counter, defaultdict
from fractions import Fraction as Q

ARMS = ("liquid", "core", "broad")
PATHS = ("carry", "reset", "hold", "reserve", "matched")
SLOTS = tuple(f"{h:02d}40" for h in range(0, 24, 2))


class Mismatch(ValueError):
    """Stop on a discrepancy, without exposing raw observations."""


def require(valid, message):
    if not valid:
        raise Mismatch(message)


def dollars(value):
    """Round exact USD to six places, including ties to the even microdollar."""
    value = Q(value)
    n, remainder = divmod(abs(value.numerator)*1000000, value.denominator)
    if remainder*2 > value.denominator or (remainder*2 == value.denominator and n % 2):
        n += 1
    whole, cents = divmod(n, 1000000)
    sign = "-" if value < 0 and n else ""
    return f"{sign}{whole}.{cents:06d}"


def screen(visit):
    """Derive valid marks and all three ordered lists directly from row fields."""
    if visit is None or visit["status"] == "unknown":
        return None
    require(visit["status"] == "complete", "unrecognized visit status")
    rows = visit["rows"]
    count = Counter(r["id"] for r in rows)
    ranks = Counter(r["rank"] for r in rows)
    symbols = defaultdict(set)
    for r in rows:
        if r["id"] and r["symbol"]:
            symbols[r["symbol"]].add(r["id"])
    marks = {}
    scores = {}
    for r in rows:
        i, rank, name, slug = (r[k] for k in ("id", "rank", "symbol", "slug"))
        if not (i and rank and name and slug and r["active"] is True):
            continue
        if count[i] != 1 or ranks[rank] != 1 or len(symbols[name]) != 1:
            continue
        if r["price"] is None or Q(r["price"]) <= 0:
            continue
        marks[i] = (Q(r["price"]), name, slug)
        data = [r[k] for k in ("h", "d", "w", "cap", "volume")]
        if None in data:
            continue
        h, d, w, cap, v = map(Q, data)
        if (cap >= 100000000 and v >= 10000000 and 0 < h <= 5
                and Q(1, 4) <= d <= 15 and 0 < w <= 60):
            scores[i] = (min(h*168, d*7, w), v, -int(i), rank)
    small = [i for i, s in scores.items() if s[3] <= 100]
    liquid = sorted(small, reverse=True, key=lambda i: scores[i][1:3])
    core = sorted(small, reverse=True, key=lambda i: scores[i][:3])
    broad = sorted(scores, reverse=True, key=lambda i: scores[i][:3])
    picks = dict(liquid=liquid[:5], core=core[:5], broad=broad[:5])
    if "screen" in visit:
        require(picks == visit["screen"]["picks"], "independent selection disagrees")
    return marks, picks


def simulate(views, arm, bp, path):
    """One self-financed account, including reserve in the cash balance."""
    rate = Q(bp, 10000)
    cash = Q(3100)
    locked = Q(600 if path in ("reserve", "matched") else 0)
    gross = turnover = Q()
    buys = sales = repeats = 0
    flows = defaultdict(Q)
    balances = {}
    previous = {}

    for slot, view in zip(SLOTS, views, strict=True):
        def stop(reason):
            return dict(state=reason, slot=slot, end=None, net=None)

        if view is None:
            return stop("unknown")
        marks, picks = view
        if balances.keys() - marks.keys():
            return stop("missing")
        if any(marks[i][1:] != previous[i][1:] for i in balances):
            return stop("changed")

        # These marks have no sale value until an exit is charged and credited.
        current = {i: amt * marks[i][0] / previous[i][0] for i, amt in balances.items()}
        gross += sum(current.values()) - sum(balances.values())
        desired = set(picks[arm])
        if path == "hold" and slot != SLOTS[0]:
            desired = set(current)
        if slot == SLOTS[-1]:
            desired = set()

        common = desired.intersection(current)
        renewing = common if path in ("reset", "matched") else set()
        repeats += len(renewing)
        if path == "matched":
            # The gross renewal proceeds pay exactly the reference cost.
            # The two fees may only reduce the internal $600 compartment.
            locked -= 2 * rate * sum(current[i] for i in renewing)
            if locked < 0:
                return stop("shortfall")

        staying = common - renewing
        balances = {i: current[i] for i in staying}
        for i in current.keys() - staying:
            credit = current[i] * (1-rate)
            flows[i] += credit
            cash += credit
            turnover += current[i]
            sales += 1

        # Use the renewed principal at precisely the same reference value.
        # Only the remaining funds can be divided among open slots.
        if path == "matched":
            for i in renewing:
                debit = current[i] * (1+rate)
                balances[i] = current[i]
                flows[i] -= debit
                cash -= debit
                turnover += current[i]
                buys += 1

        vacancies = 5 - len(balances)
        require(cash >= locked and (vacancies or cash == locked), "available cash")
        if vacancies:
            allocation = (cash-locked) / vacancies
            for i in desired - balances.keys():
                require(allocation > 0, "unfunded selection")
                balances[i] = allocation/(1+rate)
                flows[i] -= allocation
                cash -= allocation
                turnover += balances[i]
                buys += 1

        require(cash >= locked >= 0, "overspend")
        require(desired == balances.keys(), "held names")
        require(buys-sales == len(balances), "open position count")
        require(cash-3100 == sum(flows.values()), "cash book")
        require(cash-3100+sum(balances.values()) == gross-turnover*rate, "marked book")
        previous = marks

    require(not balances and buys == sales, "unsettled endpoint")
    return dict(state="complete", end=dollars(cash), net=dollars(cash-3100),
                gross=dollars(gross), charges=dollars(turnover*rate), turnover=dollars(turnover),
                buys=buys, sales=sales, repeats=repeats,
                by_id={i: dollars(flows[i]) for i in sorted(flows, key=int)})


def calculate(history):
    """Recompute all paths from normalized rows. The source gate validates receipt metadata."""
    require(tuple(history["slots"]) == SLOTS and len(history["visits"]) == 12, "calendar")
    views = []
    for slot, visit in zip(SLOTS, history["visits"], strict=True):
        if visit is not None and "slot" in visit:
            require(visit["slot"] == slot, "receipt slot")
        views.append(screen(visit))
    return {
        arm: {str(bp): {path: simulate(views, arm, bp, path) for path in PATHS}
              for bp in (20, 50)} for arm in ARMS
    }


def _same(expected, reported, label):
    require(type(expected) is type(reported), label + " type")
    if isinstance(expected, dict):
        require(expected.keys() == reported.keys(), label + " keys")
        return sum(_same(v, reported[k], label + "/" + k) for k, v in expected.items())
    require(expected == reported, label + " value")
    return 1


def check(history: dict, summary: dict) -> dict:
    """Require agreement on every field, including explicit nulls and count types."""
    own = calculate(history)
    fields = _same(own, summary, "PIP-286")
    states = Counter(case["state"] for arm in own.values() for costs in arm.values()
                     for case in costs.values())
    return dict(verdict="agree", accounts=sum(states.values()), states=dict(states),
                fields_checked=fields,
                selections_recomputed=3*sum(v is not None and v["status"] == "complete"
                                            for v in history["visits"]),
                attribution="Data provided by [CoinLore](https://www.coinlore.com/)")
