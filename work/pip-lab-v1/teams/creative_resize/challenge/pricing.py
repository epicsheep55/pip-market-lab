"""Independent PIP-175 Keep ledger, integer microdollars and original spot-price ticks."""
import csv
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
MARKET = HERE.parents[2] / "three_places"
SYMBOLS = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
BOUNDS = {"early": ("2020-01-01", "2023-12-31"), "later": ("2024-01-01", "2026-11-30")}
COSTS = {"standard": (20, 3100), "stress": (50, 6200)}
MODES = ("Fixed62", "Flexible", "Fixed42")
INITIAL, CENT, TICKS = 8_000_000, 10_000, 100_000_000
DAY = timedelta(days=1)


def must(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


def market():
    for name, expected in load(HERE / "Freeze.json")["sha256"].items():
        must(digest(HERE / name) == expected, "frozen source " + name)
    source = load(MARKET / "Source.json")
    for receipt in (source["sources"], load(MARKET / "Computed.json"), load(MARKET / "Code.json")):
        for name, expected in receipt.items():
            must(digest(MARKET / name) == expected, "upstream hash " + name)
    references = load(MARKET / "Reference.json")["market"]
    must([r["symbol"] for r in references] == [s + "USDT" for s in SYMBOLS], "symbols")
    floors = {}
    for r, sym in zip(references, SYMBOLS, strict=True):
        rule, = r["notional"]
        must(rule["applyMinToMarket"] is True and rule["filterType"] == "NOTIONAL", "reference")
        minimum = Decimal(rule["minNotional"]) * 1_000_000
        must(minimum == (1_000_000 if sym == "DOGE" else 5_000_000), "floor")
        floors[sym] = int(minimum)
    prices = {}
    for sym in SYMBOLS:
        d = date(2019, 11, 1)
        quotes = rows(MARKET / "prices" / f"{sym}.csv")
        bars = rows(MARKET / "support" / f"{sym}.csv")
        for q, b in zip(quotes, bars, strict=True):
            t = (d - date(1970, 1, 1)).days * 86_400_000
            must(q["date"] == str(d) and int(b["open_ms"]) == t and
                 int(b["close_ms"]) == t + 86_399_999 and Decimal(b["volume"]) > 0 and int(b["trades"]) > 0,
                 f"calendar {sym} {d}")
            px = [Decimal(q[k]) * TICKS for k in ("open", "high", "low", "close")]
            must(all(x == int(x) and x > 0 for x in px), "precision")
            start, high, low, end = map(int, px)
            must(low <= min(start, end) <= max(start, end) <= high, "bar")
            prices[d, sym] = start, low, end
            d += DAY
        must(d == date(2026, 12, 1), "end of history")
    must(len(prices) == source["price_rows"] == 31_044, "bars")
    return prices, floors


def choose(mode, settled, free, fee):
    budget = min(settled // 10, free, 820_000)
    if mode == "Flexible":
        amount = min(62, (budget - 2 * fee) // CENT) * CENT
    else:
        amount = {"Fixed62": 620_000, "Fixed42": 420_000}[mode]
    return amount if amount >= 420_000 and amount + 2 * fee <= budget else 0


def value(amount, ratio, cost):
    bp, fee = COSTS[cost]
    rate = Fraction(10_000 - bp, 10_000)
    gross = int(amount * ratio)
    offered = int(amount * ratio * rate)
    credit = int(amount * ratio * rate ** 2)
    return dict(gross=gross - amount, credit=credit, estimated_notional=offered,
                net=credit - amount - 2 * fee, fixed=2 * fee,
                proportional=gross - credit, costs=gross - credit + 2 * fee)


def simulate(px, floors, window, cost, mode):
    start, finish = map(date.fromisoformat, BOUNDS[window])
    fee = COSTS[cost][1]
    free = settled = INITIAL
    held, cuts, sales, denials = {}, {}, [], []
    d = start
    while d <= finish:
        sold = set()

        def exit_sale(sym, ratio, reason):
            nonlocal free, settled
            opened, _, stake = held.pop(sym)
            result = value(stake, ratio, cost)
            free += result["credit"]
            settled += result["net"]
            sold.add(sym)
            sales.append(dict(ticker=sym, entry=str(opened), exit=str(d), reason=reason,
                              sequence=len(sales) + 1, stake=stake, **result, cash=free, realized=settled,
                              elapsed=(d - opened).days, minimum=floors[sym]))

        def reconcile():
            must(len(held) <= 3 and free >= 0, "positions or available cash")
            must(settled == free + sum(p + 2 * fee for _, _, p in held.values()), "reserved cash")

        for sym, (_, entry, _) in sorted(held.items()):
            opening = px[d, sym][0]
            if opening * 20 <= entry * 17:
                exit_sale(sym, Fraction(opening, entry), "gap")
        if d.weekday() == 0 and (finish - d).days >= 6:
            prior = d - 30 * DAY
            recent = d - 2 * DAY
            rank = sorted((Fraction(px[recent, s][2], px[prior, s][2]), s) for s in SYMBOLS)
            rising = [s for ratio, s in sorted(rank, key=lambda p: (-p[0], p[1])) if ratio > 1]
            for sym in sorted(set(held) - set(rising[:5])):
                exit_sale(sym, Fraction(px[d, sym][0], held[sym][1]), "rank")
            reconcile()
            cuts[str(d)] = dict(settled=settled, free=free, pending=sorted(held), accepted=[])
            if len(rising) >= 6:
                for sym in rising[:3]:
                    if len(held) >= 3 or sym in held or sym in sold:
                        continue
                    stake = choose(mode, settled, free, fee)
                    if not stake:
                        denials.append(dict(date=str(d), ticker=sym, free=free, settled=settled,
                                            limit=settled // 10))
                        continue
                    must((stake + 2 * fee) * 10 <= settled and stake + 2 * fee <= free and
                         stake + 2 * fee <= 820_000 and stake % CENT == 0, "stake")
                    held[sym] = d, px[d, sym][0], stake
                    free -= stake + 2 * fee
                    cuts[str(d)]["accepted"].append(sym)
                    reconcile()
        for sym, (_, entry, _) in sorted(held.items()):
            if px[d, sym][1] * 20 <= entry * 17:
                exit_sale(sym, Fraction(17, 20), "stop")
        if d == finish:
            for sym in sorted(held):
                exit_sale(sym, Fraction(px[d, sym][2], held[sym][1]), "end")
        reconcile()
        d += DAY
    must(not held and free == INITIAL + sum(s["net"] for s in sales), "incomplete cycle")
    return dict(sales=sales, refused=denials, cuts=cuts, final=free)


def stress_cases():
    records = []
    for cost, (bp, fee) in COSTS.items():
        for cents in range(42, 63):
            amount = cents * CENT
            debit = amount + 2 * fee
            funds = 10 * debit
            lower = amount - CENT if cents > 42 else 0
            must(choose("Flexible", funds, funds, fee) == amount, "exact funding")
            must(choose("Flexible", funds - 1, funds - 1, fee) == lower, "one micro under funding")
            must(choose("Flexible", funds, debit, fee) == amount, "available equality")
            must(choose("Flexible", funds, debit - 1, fee) == lower, "one micro under available")
            must(choose("Flexible", funds, 0, fee) == 0, "empty")
            if cents in (42, 62):
                name = f"Fixed{cents}"
                must(choose(name, funds, debit, fee) == amount and
                     not choose(name, funds - 1, funds, fee) and not choose(name, funds, debit - 1, fee),
                     "fixed threshold")
            rate = Fraction(10_000 - bp, 10_000)
            required = Fraction(debit, amount) / (rate ** 2)
            price_ticks = -(-(required * TICKS).numerator // (required * TICKS).denominator)
            at = value(amount, Fraction(price_ticks, TICKS), cost)["net"]
            below = value(amount, Fraction(price_ticks - 1, TICKS), cost)["net"]
            must(at == 0 and below == -1, "price tick rounding")
            flat = value(amount, Fraction(1), cost)["net"]
            stop = value(amount, Fraction(17, 20), cost)["net"]
            gap = value(amount, Fraction(4, 5), cost)["net"]
            must(gap < stop < flat < 0, "adverse ordering")
            records.append(dict(cost=cost, cents=cents, debit=debit, min_settled=funds,
                                when_one_micro_short=lower, fixed=2 * fee, flat_net=flat, stop_net=stop,
                                gap_net=gap, required_ratio=str(required), min_exit_ticks_at_one=price_ticks,
                                rise_pct=round(float(100 * (required - 1)), 8),
                                net_at_threshold=at, net_one_tick_below=below))
    return records
