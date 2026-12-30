"""PIP-212. Integer prices in 1e-8 USDT, money in 1e-6 USD. No I/O here."""
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction
from statistics import median
from typing import NamedTuple

NAMES = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
START, END = date(2019, 11, 1), date(2026, 11, 30)
PERIOD = {"early": (date(2020, 1, 1), date(2023, 12, 31)),
          "later": (date(2024, 1, 1), END)}
FEES = {"standard": (20, 3_100), "stress": (50, 6_200)}
PRINCIPAL, CAPITAL = 620_000, 8_000_000
DAY = timedelta(days=1)


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Bar(NamedTuple):
    o: int
    h: int
    l: int
    c: int


class Case(NamedTuple):
    window: str
    cost: str
    mode: str
    weekday: int = 0
    excluded: str = ""


class Lot(NamedTuple):
    entry: date
    px: int


class Signal(NamedTuple):
    breadth: int
    choices: tuple
    retain: frozenset


def days(lo, hi):
    return (lo + k * DAY for k in range((hi - lo).days + 1))


def review_dates(lo, hi, weekday):
    first = lo + ((weekday - lo.weekday()) % 7) * DAY
    return tuple(first + k * DAY for k in range(0, (hi - first).days - 5, 7))


def features(closes):
    """One trailing set of 57 closes, ordered oldest to newest."""
    require(len(closes) == 57 and min(closes) > 0, "signal history")
    start, end = closes[0], closes[-1]
    square = sum((y - x) ** 2 for x, y in zip(closes, closes[1:]))
    over = 56 * end - sum(closes[1:])
    gain = end - start
    return dict(c0=start, c28=closes[28], c56=end, above_margin=over,
                gain=gain, squared_changes=square,
                steady=Fraction(gain * gain, square) if gain > 0 else None,
                raw=Fraction(end, start), keep=Fraction(end, closes[28]))


def snapshot(panel, decision):
    # A one-day information buffer. This function never asks for an opening
    # quote, a daily range, or anything later than the last usable close.
    return {name: features([panel[name][decision - k * DAY].c
                            for k in range(58, 1, -1)]) for name in NAMES}


def signal(info, mode, excluded=""):
    names = [n for n in NAMES if n != excluded]
    if mode == "Keep":
        rising = [n for n in names if info[n]["keep"] > 1]
        ranked = sorted(rising, key=lambda n: (-info[n]["keep"], n))
        return Signal(len(rising), tuple(ranked[:3]), frozenset(ranked[:5]))
    require(mode in ("Steady", "Raw"), "invalid mode")
    trend = frozenset(n for n in names if info[n]["above_margin"] > 0)
    eligible = (n for n in trend if info[n]["gain"] > 0)
    ranked = sorted(eligible, key=lambda n: (-info[n][mode.lower()], n))
    return Signal(len(trend), tuple(ranked[:3]), trend)


def proceeds(entry, exit100, bps):
    """exit100 is the price scaled by 1e10, including exact stop levels."""
    require(min(entry, exit100) > 0, "missing execution price")
    numerator, denominator = PRINCIPAL * exit100, 100 * entry
    gross = numerator // denominator - PRINCIPAL
    credit = numerator * (10_000 - bps) ** 2 // (denominator * 100_000_000)
    return gross, credit


def affordable(debit, cash, settled):
    return debit <= cash and debit <= 820_000 and 10 * debit <= settled


def drawdown(rows, field):
    peak, top, bottom = CAPITAL, CAPITAL, CAPITAL
    worst, dollars = Fraction(0), 0
    when = before = after = rows[0]["date"]
    for row in rows:
        mark = row[field]
        if mark >= peak:
            peak, when = mark, row["date"]
        dollars = max(dollars, peak - mark)
        loss = Fraction(peak - mark, peak)
        if loss > worst:
            worst, top, bottom = loss, peak, mark
            before, after = when, row["date"]
    recover = next((r["date"] for r in rows if r["date"] > after and r[field] >= top), "") if worst else ""
    return dict(peak=peak, draw_top=top, draw_bottom=bottom,
                draw_pct=f"{100 * float(worst):.9f}", worst_dollars_micro=dollars,
                from_peak=before, trough=after, recovery=recover)


def best_positive(amounts):
    # Ties among positive asset or year contributions use the earlier key.
    key = min(amounts, key=lambda k: (-amounts[k], k), default=None)
    return (key, amounts[key]) if key is not None and amounts[key] > 0 else ("", 0)


def account(panel, case, schedule, limits=None):
    """Fund one independent path, feeding only past observations to decisions."""
    lo, hi = limits or PERIOD[case.window]
    bps, flat = FEES[case.cost]
    debit = PRINCIPAL + 2 * flat
    active = case.mode in ("Steady", "Raw", "Keep")
    require(active or case.mode in ("Hold", "Cash"), "unknown mode")
    opened = review_dates(lo, hi, case.weekday)
    if active:
        require(tuple(sorted(schedule)) == opened, "incorrect weekly schedule")
    key = case._asdict()
    cash = settled = CAPITAL
    lots = {}
    purchases, sales, denials, reviews, daily = [], [], [], [], []
    exposure = Counter()
    held_days = lot_days = max_positions = 0

    def buy(name):
        nonlocal cash
        require(name not in lots and name not in sold and len(lots) < 3, "lot conflict")
        if not affordable(debit, cash, settled):
            denials.append(dict(**key, date=stamp, ticker=name, cash=cash,
                                settled=settled, required=debit, limit=min(820_000, settled // 10)))
            return
        entry = panel[name][day].o
        cash -= debit
        lots[name] = Lot(day, entry)
        purchases.append(dict(**key, date=stamp, ticker=name, entry_ticks=entry,
                              required=debit, cash=cash, settled=settled))

    def sell(name, exit100, reason):
        nonlocal cash, settled
        lot = lots.pop(name)
        gross, credit = proceeds(lot.px, exit100, bps)
        net = credit - debit
        cash += credit
        settled += net
        sold.add(name)
        sales.append(dict(**key, sequence=len(sales) + 1, ticker=name, entry=str(lot.entry),
                          exit=stamp, reason=reason, gross=gross, credit=credit, net=net,
                          cash=cash, settled=settled, entry_ticks=lot.px, exit_ticks100=exit100,
                          costs=gross-net, fixed=2 * flat, required=debit, elapsed=(day - lot.entry).days))

    for day in days(lo, hi):
        stamp = str(day)
        sold = set()
        if active:
            for name in sorted(lots):
                opening = panel[name][day].o
                if 100 * opening <= 85 * lots[name].px:
                    sell(name, 100 * opening, "gap")
            if day in schedule:
                sig = schedule[day]
                for name in sorted(lots):
                    if name not in sig.retain:
                        sell(name, panel[name][day].o * 100, "rank" if case.mode == "Keep" else "trend")
                survivors = sorted(lots)
                if sig.breadth >= 6:
                    for name in sig.choices:
                        if len(lots) == 3:
                            break
                        if name not in lots and name not in sold:
                            buy(name)
                reviews.append(dict(**key, date=stamp, known_close=str(day - 2 * DAY),
                                    breadth=sig.breadth, top3=" ".join(sig.choices),
                                    held=" ".join(sorted(lots)), survivors=" ".join(survivors),
                                    blocked_today=" ".join(sorted(sold))))
        elif case.mode == "Hold" and day == opened[0]:
            for name in ("BTC", "ETH", "BNB"):
                buy(name)
        require(0 <= len(lots) <= 3 and not sold.intersection(lots), "same day re-entry")
        max_positions = max(max_positions, len(lots))
        held_days += int(bool(lots))
        lot_days += len(lots)
        exposure.update(lots.keys())
        if active:
            for name in sorted(lots):
                stop = 85 * lots[name].px
                if 100 * panel[name][day].l <= stop:
                    sell(name, stop, "stop")
        if day == hi:
            for name in sorted(lots):
                sell(name, 100 * panel[name][day].c, "end")
        require(cash >= 0 and cash + len(lots) * debit == settled, "cash identity")
        mark = cash + sum(proceeds(lot.px, 100 * panel[name][day].c, bps)[1]
                          for name, lot in lots.items())
        daily.append(dict(**key, date=stamp, positions=len(lots), cash=cash,
                          settled=settled, equity=mark, names=" ".join(sorted(lots))))

    net = settled - CAPITAL
    require(not lots and settled == cash and settled == daily[-1]["equity"]
            and len(sales) == len(purchases) and sum(s["net"] for s in sales) == net,
            "outstanding or unpriced sale")
    require(sum(exposure.values()) == lot_days, "exposure identity")
    gross = sum(r["gross"] for r in sales)
    fees = sum(r["costs"] for r in sales)
    require(gross - fees == net, "fee identity")
    by_asset = {t: 0 for t in NAMES if t != case.excluded}
    by_year = {str(y): 0 for y in range(lo.year, hi.year + 1)}
    for sale in sales:
        by_asset[sale["ticker"]] += sale["net"]
        by_year[sale["exit"][:4]] += sale["net"]
    top_sale = max(sales, key=lambda s: s["net"], default=None)
    if top_sale and top_sale["net"] <= 0:
        top_sale = None
    best_sale = top_sale["net"] if top_sale else 0
    asset, best_asset = best_positive(by_asset)
    year, best_year = best_positive(by_year)
    drop = drawdown(daily, "equity")
    booked = drawdown(daily, "settled")
    summary = dict(**key, sales=len(sales), wins=sum(x["net"] > 0 for x in sales),
                   rejected=len(denials), gross=gross, fees=fees, net=net, final=settled,
                   **drop, lot_days=lot_days, held_days=held_days,
                   without_sale=net-best_sale, without_asset=net-best_asset,
                   without_year=net-best_year, settled_draw_pct=booked["draw_pct"],
                   best_sale=best_sale, best_sequence=top_sale["sequence"] if top_sale else "",
                   top_asset=asset, best_asset=best_asset, top_year=year, best_year=best_year,
                   losses=sum(x["net"] < 0 for x in sales), open_lots=len(lots),
                   stops=sum(x["reason"] == "stop" for x in sales),
                   gaps=sum(x["reason"] == "gap" for x in sales),
                   on_entry_stops=sum(x["elapsed"] == 0 and x["reason"] == "stop" for x in sales),
                   median_elapsed_days=median(x["elapsed"] for x in sales) if sales else "",
                   assets=len(exposure), max_positions=max_positions, reviews=len(reviews),
                   broad_reviews=sum(r["breadth"] >= 6 for r in reviews),
                   credits=sum(x["credit"] for x in sales), debits=len(purchases)*debit,
                   missing=0, short_of_100=max(0, 100-len(sales)))
    contributions, years = [], []
    for name, pnl in by_asset.items():
        part = [s for s in sales if s["ticker"] == name]
        contributions.append(dict(**key, ticker=name, sales=len(part), lot_days=exposure[name],
                                  gross=sum(s["gross"] for s in part), fees=sum(s["costs"] for s in part),
                                  net=pnl, others=net-pnl))
    prev = CAPITAL
    for year, pnl in by_year.items():
        end_mark = next(r["equity"] for r in reversed(daily) if r["date"][:4] == year)
        years.append(dict(**key, year=year, sales=sum(s["exit"][:4] == year for s in sales),
                          net=pnl, mark_change=end_mark-prev, end_equity=end_mark))
        prev = end_mark
    require(sum(y["mark_change"] for y in years) == sum(by_asset.values()) == sum(by_year.values()) == net,
            "attribution mismatch")
    return dict(Summary=[summary], Sales=sales, Daily=daily, Denials=denials, Reviews=reviews,
                Buys=purchases, Assets=contributions, Years=years)
