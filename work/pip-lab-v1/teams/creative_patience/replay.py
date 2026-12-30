"""PIP-178. Local archived daily candles. No network, orders or external inputs."""
from collections import Counter, namedtuple
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from pathlib import Path
import csv
import hashlib
import io
import json
import sys

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parents[1] / "three_places"
FROZEN = "388b3f5a8867cdd0f8ed5a65d318453a89a03425bd233eece3beeacecae927c9"
TICKERS = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
FIXED = ("BNB", "BTC", "ETH")
FUNDS, STAKE, CAP = 8_000_000, 620_000, 820_000
FEES = {"standard": (20, 3100), "stress": (50, 6200)}
WINDOWS = {"early": (date(2020,1,1), date(2023,12,31)),
           "later": (date(2024,1,1), date(2026,11,30))}
MODES = ("Wait", "Once", "Hold")
Bar = namedtuple("Bar", "o h l c")
Lot = namedtuple("Lot", "date price number")
DAY = timedelta(days=1)


def check(test, label):
    if not test:
        raise ValueError(label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text_json(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def table(rows, columns=None):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, list(rows[0]) if rows else columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def calendar(start, last):
    return [start + i*DAY for i in range((last - start).days + 1)]


def units(raw, factor=100_000_000):
    x = Decimal(raw) * factor
    check(x.is_finite() and x > 0 and x == int(x), "invalid positive decimal")
    return int(x)


def read_pair(ticker, price_path, support_path, dates):
    prices = {}
    with Path(price_path).open(encoding="utf-8", newline="") as pa, Path(support_path).open(encoding="utf-8", newline="") as pb:
        a, b = csv.reader(pa), csv.reader(pb)
        check(next(a, []) == "date open high low close".split(), ticker + " price header")
        check(next(b, []) == "open_ms volume close_ms trades".split(), ticker + " support header")
        for day, (dt, o, h, l, c), (ms, vol, end, trades) in zip(dates, a, b, strict=True):
            expected = (day - date(1970,1,1)).days*86400000
            volume = Decimal(vol)
            check(dt == str(day) and day not in prices and int(ms) == expected and int(end) == expected + 86399999,
                  f"missing/irregular day {ticker} {day}. Withhold all marks and unpriced exits")
            check(volume.is_finite() and volume > 0 and int(trades) > 0, f"inactive {ticker} {day}")
            bar = Bar(*map(units, (o, h, l, c)))
            check(bar.l <= min(bar.o, bar.c) <= max(bar.o, bar.c) <= bar.h, f"bad OHLC {ticker} {day}")
            prices[day] = bar
    return prices


def inputs():
    check(digest(ROOT/"Freeze.json") == FROZEN, "freeze changed")
    freeze = json.loads((ROOT/"Freeze.json").read_bytes())
    for path, expected in freeze["sha256"].items():
        check(digest(ROOT/path) == expected, "archive changed, withhold outcomes " + path)
    receipt = json.loads((SOURCE/"Source.json").read_bytes())
    for group in (receipt["sources"], json.loads((SOURCE/"Computed.json").read_bytes())):
        for name, expected in group.items():
            check(digest(SOURCE/name) == expected, name)
    dates = calendar(date(2019,11,1), date(2026,11,30))
    panel, minima = {}, {}
    requests = json.loads((SOURCE/"Requests.json").read_bytes())
    market = json.loads((SOURCE/"Reference.json").read_bytes())["market"]
    for t, req, ref in zip(TICKERS, requests, market, strict=True):
        check(t+"USDT" == req["symbol"] == ref["symbol"] and req["timeZone"] == "UTC" and req["interval"] == "1d", t)
        check(ref["notional"][0]["applyMinToMarket"] and ref["status"] == "TRADING" and ref["permitted"], t)
        minima[t] = units(ref["notional"][0]["minNotional"], 1_000_000)
        check(minima[t] == units(receipt["minimum"][t+"USDT"], 1_000_000), "inconsistent minimum")
        panel[t] = read_pair(t, SOURCE/"prices"/(t+".csv"), SOURCE/"support"/(t+".csv"), dates)
    check(len(dates) == receipt["calendar_days"] == 2587 and sum(map(len,panel.values())) == 31044, "calendar count")
    return panel, minima


def affordable(free, settled, fixed):
    return STAKE + 2*fixed <= min(free, settled//10, CAP)


def next_allowed(day):
    year, month = divmod(day.year * 12 + day.month - 1 + 2, 12)
    return date(year, month + 1, 1)


def run(panel, days, basket, window, cost, mode, minima, enforce=False, detail=True):
    """One shared cash account. Unrequested days never generate synthetic sales."""
    check(mode in MODES and cost in FEES, "unknown case")
    check(len(set(basket)) == len(basket) == 3 and tuple(sorted(basket)) == tuple(basket), "three ordered names")
    check(len(days) > 0 and all(d.toordinal() == days[0].toordinal()+i for i,d in enumerate(days)), "missing day")
    for t in basket:
        check(all(d in panel[t] for d in days), "missing price for " + t + ". Withhold all sales and marks")
    first = next(d for d in days if d.weekday() == 0)
    last = days[-1]
    bp, fixed = FEES[cost]
    debit = STAKE + 2*fixed
    rate_num = STAKE*(10000-bp)**2
    free = settled = peak = FUNDS
    key = dict(window=window, cost=cost, mode=mode, basket="+".join(basket))
    lots, counts, waiting = {}, Counter(), {t: first for t in basket}
    sales, denied, daily, orders = [], [], [], []
    min_free, top, lot_days, held_days, closing_lots, active_closes = FUNDS, 0, 0, 0, 0, 0
    worst, dd_num, dd_den = 0, 0, FUNDS
    high_date = from_peak = trough = days[0]
    recovery = None
    stopped = mode != "Hold"

    def sell(t, numerator, denominator, reason):
        nonlocal free, settled
        lot = lots.pop(t)
        raw = STAKE * numerator // denominator
        credit = rate_num * numerator // (100000000 * denominator)
        net = credit - debit
        free += credit
        settled += net
        if mode == "Wait" and reason != "end":
            waiting[t] = next_allowed(day)
        sales.append(dict(**key, ticker=t, entry=str(lot.date), exit=str(day), reason=reason, stake=STAKE,
                          gross=raw-STAKE, net=net, cash=free, costs=raw-STAKE-net, fixed=2*fixed,
                          credit=credit, realized=settled, sequence=len(sales)+1, elapsed=(day-lot.date).days,
                          purchase=lot.number, below_min_buy=int(STAKE < minima[t]), below_min_sale=int(raw < minima[t]),
                          price_ratio_num=numerator, price_ratio_den=denominator,
                          worse_open=int(reason=="gap" and 100*numerator < 85*denominator),
                          next_eligible=str(waiting.get(t, ""))))

    for day in days:
        if stopped:
            for t in basket:
                if t in lots and 100*panel[t][day].o <= 85*lots[t].price:
                    sell(t, panel[t][day].o, lots[t].price, "gap")
        if day == first or (mode == "Wait" and day.day == 1):
            for t in basket:
                if t in lots or t not in waiting or day < waiting[t]:
                    continue
                assert len(lots) < 3
                reason = ("budget" if not affordable(free,settled,fixed) else
                          "minimum" if enforce and STAKE < minima[t] else "accepted")
                event = dict(**key, date=str(day), ticker=t, eligible=str(waiting[t]), purchase=counts[t]+1,
                             free=free, settled=settled, debit=debit, limit=min(CAP,settled//10,free),
                             minimum=minima[t], status=reason)
                orders.append(event)
                if reason != "accepted":
                    denied.append(event)
                    if mode != "Wait":
                        waiting.pop(t)
                    continue
                free -= debit
                waiting.pop(t)
                counts[t] += 1
                lots[t] = Lot(day, panel[t][day].o, counts[t])
                min_free = min(free, min_free)
                assert free >= 0 and free + len(lots)*debit == settled
        n = len(lots)
        top = max(top,n)
        lot_days += n
        held_days += bool(n)
        if stopped:
            for t in basket:
                if t in lots and 100*panel[t][day].l <= 85*lots[t].price:
                    sell(t, 85, 100, "stop")
        if day == last:
            for t in basket:
                if t in lots:
                    sell(t, panel[t][day].c, lots[t].price, "end")
        assert free >= 0 and free + len(lots)*debit == settled and 0 <= len(lots) <= 3
        value = free
        for t, lot in lots.items():
            value += rate_num * panel[t][day].c // (100000000 * lot.price)
        closing_lots += len(lots)
        active_closes += bool(lots)
        if value >= peak:
            peak, high_date = value, day
        draw = peak - value
        worst = max(worst, draw)
        if draw * dd_den > dd_num * peak:
            dd_num, dd_den = draw, peak
            from_peak, trough, recovery = high_date, day, None
        elif dd_num and recovery is None and value >= dd_den and day > trough:
            recovery = day
        if detail:
            daily.append(dict(**key, date=str(day), positions=len(lots), cash=free, settled=settled,
                              equity=value, high=peak, draw=draw, before_low=n,
                              holdings="+".join(sorted(lots)), reserved=len(lots)*debit))
    net = settled - FUNDS
    assert not lots and free == settled and sum(x["net"] for x in sales) == net
    assert len(sales) == sum(counts.values()) == len(orders)-len(denied)
    assert sum(x["credit"] for x in sales) - debit*len(sales) == net
    assert sum(x["gross"]-x["costs"] for x in sales) == net
    best = max([0]+[s["net"] for s in sales])
    years, assets = Counter(), Counter()
    for s in sales:
        years[s["exit"][:4]] += s["net"]
        assets[s["ticker"]] += s["net"]
    account = dict(**key, sales=len(sales), wins=sum(s["net"]>0 for s in sales), final=free, net=net,
                   gross=sum(s["gross"] for s in sales), costs=sum(s["costs"] for s in sales),
                   debits=debit*len(sales), credits=sum(s["credit"] for s in sales),
                   rejected=len(denied), rejected_days=len({s["date"] for s in denied}),
                   stops=sum(s["reason"]!="end" for s in sales), gaps=sum(s["reason"]=="gap" for s in sales),
                   worse_gaps=sum(s["worse_open"] for s in sales),
                   best_gain=best, without_best=net-best, without_year=net-max([0]+list(years.values())),
                   without_top_name=net-max([0]+list(assets.values())),
                   repeated=sum(s["purchase"]>1 for s in sales),
                   repeat_net=sum(s["net"] for s in sales if s["purchase"]>1),
                   below_min_buys=sum(s["below_min_buy"] for s in sales),
                   below_min_sales=sum(s["below_min_sale"] for s in sales),
                   missing=0, unpriced_exits=0, open_final=len(lots),
                   peak=peak, worst_usd_micro=worst, drawdown_pct=round(float(Fraction(100*dd_num, dd_den)),9),
                   from_peak=str(from_peak), trough=str(trough), recovery=str(recovery or ""),
                   max_positions=top, held_days=held_days, lot_days=lot_days, closing_lot_days=closing_lots,
                   active_closes=active_closes, days=len(days), min_free=min_free)
    return account, sales, denied, daily, orders


def main(cmd):
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and __debug__, "use Python 3.12 -B")
    check(cmd in ("seal", "build", "check"), "command")
    code = digest(ROOT/"replay.py")
    if cmd == "seal":
        with (ROOT/"Methods.json").open("xb") as f:
            f.write(text_json(dict(utc=datetime.now(UTC).isoformat(), source=code, freeze=FROZEN)))
        return
    seal = json.loads((ROOT/"Methods.json").read_bytes())
    check(seal["source"] == code and seal["freeze"] == FROZEN, "method changed")
    panel, minima = inputs()
    records, sales, declined, daily, primary_orders, screened, screened_orders = [], [], [], [], [], [], []
    for window, dates in WINDOWS.items():
        days = calendar(*dates)
        for cost in FEES:
            for basket in combinations(TICKERS,3):
                for mode in MODES:
                    primary = basket == FIXED
                    args = panel, days, basket, window, cost, mode, minima
                    rec, s, r, d, b = run(*args, detail=primary)
                    records.append(rec)
                    sales.extend(s)
                    declined.extend(r)
                    if primary:
                        daily.extend(d)
                        primary_orders.extend(b)
                        acct, a, z, _, attempts = run(*args, enforce=True, detail=False)
                        assert not a and len(z)==len(attempts) and acct["final"]==FUNDS
                        screened.append(acct)
                        screened_orders.extend(attempts)
            print("Finished", window, cost, flush=True)
    assert len(records)==2640 and len(screened)==12 and len(daily)==15156
    out = {"Accounts.csv": table(records), "Sales.csv": table(sales),
           "Denied.csv": table(declined, list(primary_orders[0])), "Daily.csv": table(daily),
           "Orders.csv": table(primary_orders), "Screen.csv": table(screened),
           "ScreenOrders.csv": table(screened_orders)}
    for name,data in out.items():
        if cmd=="build":
            with (ROOT/name).open("xb") as f:
                f.write(data)
        check((ROOT/name).read_bytes() == data, "reproduction mismatch "+name)
    print(len(records), "accounts", len(sales), "sales rows", len(declined), "refusals", len(daily), "primary dates")


if __name__ == "__main__":
    main(sys.argv[1])
