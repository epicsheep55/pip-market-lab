"""One retrospective sale rule. No network or external runtime dependencies."""
import csv
import datetime as dt
import io
import json
import sys
from dataclasses import dataclass
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from math import prod
from pathlib import Path

P = Path(__file__).resolve().parent
sys.path.insert(0, str(P))
import seal

getcontext().prec = 48
assert sys.version_info[:2] == (3, 12) and __debug__
CAP, MIN, HALF = D(40000), D(25), D(".5")
RATE = {"standard": D(".0005"), "higher": D(".0020")}
M, A, C = "../monthly_test/", "../article_extension/", "../carry_through_nov/"
NEW_DATES = ("2025-12-31", "2026-01-30", "2026-02-27", "2026-03-31",
             "2026-04-30", "2026-05-29", "2026-06-30", "2026-07-31",
             "2026-08-31", "2026-09-30", "2026-10-30", "2026-11-30")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def valid(value):
    number = D(value)
    need(number.is_finite() and number > 0, "unusable value")
    return number


def read(name):
    with (P/name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def unique(rows, *fields):
    data = {tuple(r[k] for k in fields): r for r in rows}
    need(len(data) == len(rows), "duplicate record")
    return data


def cents(x):
    return x.quantize(D(".01"), rounding=ROUND_HALF_UP)


@dataclass
class Basket:
    dates: tuple
    names: tuple
    factor: dict             # gross marked USD per original USD by (day, ticker)
    income: list             # (ex, pay, ticker, USD per original USD)
    splits: list             # (effective, ticker, multiplier), already included
    caution: str

    def verify(self):
        need(len(set(self.names)) == len(self.names) == 3, "three names required")
        need(tuple(sorted(set(self.dates))) == self.dates, "wrong mark order")
        need(set(self.factor) == {(d, t) for d in self.dates for t in self.names},
             "missing or extra observation")
        for (d, t), f in self.factor.items():
            valid(f)
            need(d != self.dates[0] or f == 1, "entry basis")
        for ex, pay, t, yld in self.income:
            need(self.dates[0] < ex <= self.dates[-1] and ex <= pay and t in self.names,
                 "entitlement dates")
            valid(yld)


def prior(loader=read):
    roster = [r for r in loader("../december_three/Register.csv") if int(r["rank"]) <= 3]
    names = unique(roster, "year", "ticker")
    obs = unique(loader(M+"Factors.csv"), "year", "ticker", "month")
    coverage = unique(loader(M+"cash_dates/Coverage.csv"), "year", "ticker")
    yields = unique(loader(M+"Yields.csv"), "year", "ticker", "ex_date", "pay_date")
    actions = unique(loader(M+"cash_dates/Action.csv"), "year", "ticker", "ex_date", "pay_date")
    need(len(names) == 30 and names.keys() == coverage.keys(), "coverage")
    need(len(obs) == 390 and len(yields) == 62 and len(actions) == 65, "evidence counts")
    need(yields.keys() == {k for k, row in actions.items() if D(row["cash_per_share"]) > 0},
         "entitlements")
    conflicts = {(r["year"], r["ticker"]) for r in loader(M+"Reconcile.csv")
                 if r["outside_after_rounding"] == "1"}
    need(conflicts == {("2022", "MRO"), ("2022", "DVN")}, "annual conflicts changed")
    result = {}
    for year in range(2016, 2026):
        y = str(year)
        firms = sorted((r for r in roster if r["year"] == y), key=lambda r: int(r["rank"]))
        need([r["rank"] for r in firms] == ["1", "2", "3"], "wrong ranks")
        tickers = tuple(r["ticker"] for r in firms)
        dates = tuple(obs[y, tickers[0], str(i)]["day"] for i in range(13))
        gross, income, splits, caution = {}, [], [], []
        for r in firms:
            t = r["ticker"]
            need(r["published"] < r["start"] == dates[0] and r["end"] == dates[-1], "annual dates")
            if r["disputed"]:
                caution.append(r["disputed"]+" disputed")
            if (y, t) in conflicts:
                caution.append(t+" return conflict")
            for i, d in enumerate(dates):
                row = obs[y, t, str(i)]
                need(row["day"] == d and (i == 0 or d[:7] == f"{year}-{i:02}"), "month mismatch")
                need(row["source"] in ("month labels", "dated archive"), "unrecognized basis")
                gross[d, t] = valid(row["price_factor"])
            mult, cash, n, basis = 1, D(0), 0, None
            for key in sorted(k for k in actions if k[:2] == (y, t)):
                ex, pay = key[2:]
                action = actions[key]
                split = int(action["split_factor"])
                need(split >= 1 and dates[0] < ex <= dates[-1], "split basis")
                mult *= split
                if split > 1:
                    splits.append((ex, t, split))
                if key in yields:
                    yld = valid(yields[key]["yield_on_entry"])
                    per_share = mult*valid(action["cash_per_share"])
                    basis = cents(per_share/yld) if basis is None else basis
                    need(abs(basis*yld-per_share) < D("1e-32"), "inconsistent split or yield")
                    income.append((ex, pay, t, yld))
                    cash += per_share
                    n += 1
            cov = coverage[y, t]
            need(int(cov["dividend_count"]) == n and int(cov["end_shares_per_entry_share"]) == mult
                 and D(cov["entitled_usd_per_entry_share"]) == cash, "actions disagree")
        result[year] = Basket(dates, tickers, gross, sorted(income), sorted(splits),
                              " | ".join(caution))
        result[year].verify()
    return result


def recent(loader=read):
    papers = sorted(loader(A+"Selection.csv"), key=lambda r: int(r["rank"]))[:3]
    tickers = tuple(r["ticker"] for r in papers)
    need(tickers == ("SNDK", "WDC", "MU") and all(r["publication_utc"][:10] < NEW_DATES[0]
         for r in papers), "leader selection")
    prices = {}
    for filename, expected, size in [(A+"Funds.csv", NEW_DATES[:7], 9),
                                     (C+"Funds.csv", NEW_DATES[7:11], 4)]:
        records = loader(filename)
        unique(records, "session", "fund")
        need(len(records) == size and {r["session"] for r in records} == set(expected), "fund coverage")
        for r in records:
            for t in tickers:
                qty, usd = valid(r[t+"_units"]), valid(r[t+"_USD"])
                price = cents(usd/qty)
                tolerance = D(".54") if r["fund"].startswith("Gotham") else D(".50")
                need(abs(qty*price-usd) <= tolerance and prices.setdefault((r["session"], t), price)
                     == price, "fund rounding or basis")
    expected = {(d, t) for d in NEW_DATES[7:] for t in tickers}
    for filename in ("Marks.csv", "crosscheck/Marks.csv"):
        quotes = unique(loader(C+filename), "session", "ticker")
        need(quotes.keys() == expected, "missing later observation")
        for k, r in quotes.items():
            px = valid(r["close"])
            need(prices.setdefault(k, px) == px, "price disagreement")
    events = {}
    for filename, n in [(A+"Dividends.csv", 5), (C+"capital/Events.csv", 4)]:
        source = unique(loader(filename), "ex", "ticker")
        need(len(source) == n, "corporate action coverage")
        for k, r in source.items():
            item = (r["pay"], D(r["amount"]), int(r.get("split", 1)))
            need(events.setdefault(k, item) == item, "corporate action disagreement")
    need(len(events) == 8 and events["2026-11-20", "SNDK"] == ("", D(0), 8), "Sandisk basis")
    splits = [(d, t, s) for (d, t), (_, _, s) in events.items() if s > 1]
    need(splits == [("2026-11-20", "SNDK", 8)], "unexpected split")
    def multiplier(day, ticker):
        return prod(s for d, t, s in splits if d <= day and t == ticker)
    entry = NEW_DATES[0]
    factors = {(d, t): p*multiplier(d, t)/prices[entry, t] for (d, t), p in prices.items()}
    income = [(ex, pay, t, valid(amount)*multiplier(ex, t)/prices[entry, t])
              for (ex, t), (pay, amount, s) in events.items() if s == 1 and ex > entry]
    need(len(income) == 6, "ineligible or missing dividend")
    result = Basket(NEW_DATES, tickers, factors, sorted(income), splits, "partial year | related firms")
    result.verify()
    return result


def settlement(day, known):
    lag = 3 if day < "2017-09-05" else 2 if day < "2024-05-28" else 1
    if day in known:
        return known[day]
    if day[:4] == "2026":
        d = dt.date.fromisoformat(day)+dt.timedelta(days=1)
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        return d.isoformat()
    return f"T+{lag}"


def opening(cap, rate):
    each = (cap/3-1)/(1+rate)
    return each if each >= MIN else D(0)


def margin(x, y):
    need(abs(x-y) < D("1e-30"), "reconciliation failed")


def simulate(basket, horizon, cost, policy, known):
    basket.verify()
    need(policy in ("half", "hold") and 1 <= horizon < len(basket.dates), "bad case")
    names, dates = basket.names, basket.dates
    rate = RATE[cost]
    buy = opening(CAP, rate)
    entry_fee = 3*(1+rate*buy)
    margin(CAP, 3*buy+entry_fee)
    need(buy > 0 and opening(D(8), rate) == 0, "minimum test")
    year = int(dates[1][:4])
    tag = dict(year=year, horizon=horizon, cost=cost, policy=policy)
    original_left, paid, reserve, prev = D(1), D(0), D(0), CAP
    claims, monthly, trades = [], [], []
    hit, status, partial_day, settle = None, "never", "", ""
    half_due = D(0)
    for i in range(1, horizon+1):
        day = dates[i]
        if half_due:
            need(settle.startswith("T+") or partial_day < settle < day, "settlement")
            reserve, half_due = half_due, D(0)
        for ex, pay, t, yld in basket.income:
            if dates[i-1] < ex <= day:
                claims.append((pay, buy*original_left*yld))
        incoming = sum((amt for pay, amt in claims if pay <= day), D(0))
        claims = [(pay, amt) for pay, amt in claims if pay > day]
        pending = sum((amt for pay, amt in claims), D(0))
        paid += incoming
        leg = {t: buy*original_left*basket.factor[day, t] for t in names}
        full = sum(leg.values())
        before = full*(1-rate)-3 + paid+reserve
        if hit is None and before >= 2*CAP:
            hit = i
            status = ("last_mark" if i == horizon else "next_is_final"
                      if i+1 == horizon else "committed")
        fraction, event = D(0), ""
        if i == horizon:
            fraction, event = D(1), "final"
        elif policy == "half" and hit == i-1:
            if min(leg.values())*HALF >= MIN:
                fraction, event, status, partial_day = HALF, "half", "sold", day
            else:
                status = "below_minimum"
        gross, fees, due, settle = D(0), D(0), D(0), ""
        if fraction:
            settle = settlement(day, known)
            for t, value in leg.items():
                sold = value*fraction
                need(sold >= MIN and (fraction == 1 or value-sold >= MIN), "unpriceable sale")
                fee = 1+rate*sold
                basis = CAP/3*original_left*fraction
                split = prod(s for d, name, s in basket.splits if d <= day and name == t)
                trades.append(dict(**tag, day=day, event=event, ticker=t, settlement=settle,
                                   split_multiple=split, original_fraction_sold=original_left*fraction,
                                   gross=sold, fee=fee, sale_due=sold-fee, basis_including_entry=basis,
                                   realized_gain=sold-fee-basis))
                gross += sold
                fees += fee
            due = gross-fees
            if event == "half":
                half_due = due
            original_left *= 1-fraction
        opened = full-gross
        closing = opened*rate+3 if original_left else D(0)
        value = opened-closing+reserve+paid+due
        margin(before-value, 3 if event == "half" else 0)
        monthly.append(dict(**tag, day=day, first_hit=int(hit == i), event=event,
                            net=value, change=value-prev, open_gross=opened, fee_if_exit=closing,
                            paid_dividends=paid, incoming_dividends=incoming, pending_dividends=pending,
                            locked=reserve, sale_due=due, settlement=settle, sale_fee=fees,
                            buy_fees=entry_fee if i == 1 else D(0), original_fraction_left=original_left,
                            settled_cash=paid+reserve))
        prev = value
    margin(sum(r["basis_including_entry"] for r in trades), CAP)
    margin(sum(r["realized_gain"] for r in trades)+paid, prev-CAP)
    need(len(trades) == (6 if partial_day else 3) and not original_left, "sale count")
    return monthly, trades, status


def stats(rows):
    worst = min(rows, key=lambda r: r["change"])
    return dict(end=rows[-1]["net"], gain=rows[-1]["net"]-CAP,
                losses=sum(r["change"] < 0 for r in rows),
                hits_4000=sum(r["change"] >= 4000 for r in rows),
                worst=worst["day"], worst_change=worst["change"],
                fees=sum(r["buy_fees"]+r["sale_fee"] for r in rows),
                paid=rows[-1]["paid_dividends"], pending=rows[-1]["pending_dividends"],
                june=rows[5]["net"], after_june=rows[-1]["net"]-rows[5]["net"])


def pair(b, n, cost, known):
    h, ht, _ = simulate(b, n, cost, "hold", known)
    a, at, status = simulate(b, n, cost, "half", known)
    signal = next((r for r in h if r["first_hit"]), None)
    sale = next((r for r in a if r["event"] == "half"), None)
    receipt = sale["sale_due"] if sale else D(0)
    delta = a[-1]["net"]-h[-1]["net"]
    need(sum(r["first_hit"] for r in a) == int(bool(signal)), "first hit missing")
    if sale:
        k = a.index(sale)
        need(signal is h[k-1] and a[k+1]["locked"] == receipt, "signal lag")
        # Saved proceeds versus the relinquished half of the final gross after variable fees.
        lost = h[-1]["paid_dividends"]-a[-1]["paid_dividends"]
        margin(delta, receipt-sum(r["gross"] for r in ht)*HALF*(1-RATE[cost])-lost)
        margin(h[k]["net"]-a[k]["net"], 3)
    else:
        need(all(x["net"] == y["net"] for x, y in zip(h, a, strict=True)), "unexpected change")
    record = dict(year=h[0]["year"], horizon=n, cost=cost, basket=" ".join(b.names),
                  caution=b.caution, first_hit=signal["day"] if signal else "",
                  hit_value=signal["net"] if signal else "", status=status,
                  half_sale=sale["day"] if sale else "", settlement=sale["settlement"] if sale else "",
                  partial_fee=sale["sale_fee"] if sale else D(0), net_receipt=receipt,
                  principal_covered=min(CAP, receipt), shortfall_if_sold=max(D(0), CAP-receipt) if sale else "",
                  excess_over_40000=receipt-CAP if sale else "",
                  realized_on_half=receipt-CAP*HALF if sale else "",
                  sale_to_final=a[-1]["net"]-sale["net"] if sale else "",
                  hold_same_interval=h[-1]["net"]-h[k]["net"] if sale else "",
                  max_missed_at_mark=max(D(0), max(x["net"]-y["net"] for x, y in zip(h, a, strict=True))),
                  final_difference=delta, cash=CAP, hurdle=CAP+n*4000,
                  final_receivable=a[-1]["sale_due"], final_settlement=a[-1]["settlement"],
                  final_sale_fee=a[-1]["sale_fee"])
    for label, rows in (("hold", h), ("half", a)):
        record.update({label+"_"+key: val for key, val in stats(rows).items()})
    return record, h+a, ht+at


def table(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: f"{v:.9f}" if isinstance(v, D) else v for k, v in row.items()})
    return stream.getvalue().encode()


def build():
    seal.check("Freeze.json")
    seal.check("ScoreLock.json")
    baskets = {**prior(), 2026: recent()}
    known = {}
    for r in read(M+"Settlement.csv"):
        need(known.setdefault(r["sale"], r["settlement"]) == r["settlement"], "date disagreement")
    old = {(r["session"], r["cost"]): r for r in read(C+"Months.csv") if r["case"] == "carry"}
    summary, months, tickets = [], [], []
    for n in (11, 12):
        for year, b in baskets.items():
            if year == 2026 and n == 12:
                continue
            for cost in RATE:
                r, m, t = pair(b, n, cost, known)
                summary.append(r)
                months += m
                tickets += t
                if year == 2026:
                    for row in m[:n]:
                        original = old[row["day"], cost]
                        for key, past in (("net","net"), ("change","change"),
                                          ("paid_dividends","cumulative_cash"),
                                          ("pending_dividends","pending_excluded")):
                            need(cents(row[key]) == D(original[past]), "2026 control differs")
    grouped = []
    for n in (11, 12):
        for cost in RATE:
            cases = [r for r in summary if r["cost"] == cost and r["horizon"] == n]
            deltas = [r["final_difference"] for r in cases]
            best = max(deltas)
            grouped.append(dict(horizon=n, cost=cost, starts=len(cases),
                 first_hits=sum(bool(r["first_hit"]) for r in cases),
                 sales=sum(bool(r["half_sale"]) for r in cases),
                 receipts_covering_40000=sum(r["net_receipt"] >= CAP for r in cases),
                 improved=sum(x > 0 for x in deltas), worse=sum(x < 0 for x in deltas),
                 tied=deltas.count(D(0)), mean_difference=sum(deltas)/len(cases),
                 omitted_best_year=cases[deltas.index(best)]["year"] if best > 0 else "",
                 mean_without_best=(sum(deltas)-best)/(len(deltas)-1) if best > 0 else "",
                 hold_hits=sum(r["hold_end"] >= r["hurdle"] for r in cases),
                 half_hits=sum(r["half_end"] >= r["hurdle"] for r in cases),
                 beat_cash=sum(r["half_end"] > CAP for r in cases)))
    return {"Summary.csv": table(summary), "Months.csv": table(months),
            "Sales.csv": table(tickets), "Comparison.csv": table(grouped)}


if __name__ == "__main__":
    for name, raw in build().items():
        if sys.argv[1:] == ["--write"] and not (P/name).exists():
            with (P/name).open("xb") as out:
                out.write(raw)
        need((P/name).read_bytes() == raw, name+" changed")
        print(name, len(raw.splitlines())-1)
