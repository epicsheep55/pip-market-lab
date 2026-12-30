"""PIP-282. One long-only fund, assumed fills, no live prices or account APIs."""
from math import floor, fsum, isfinite

INITIAL, TARGET, SAVE = 40000.0, 4000.0, 60
COST = {"standard": (1., .0005), "stress": (1., .002), "zero": (0., 0.)}
EPS = .00001


def check(condition, item):
    if not condition:
        raise ValueError(item)


def close(x, y, item):
    check(abs(x - y) < EPS, (item, x, y))


def price(x):
    check(isinstance(x, (float, int)) and isfinite(x) and x > 0, "missing or invalid adjusted value")
    return x


def cents(dollars):
    return max(0, floor(dollars * 100 + 1e-7)) / 100


def timeline(data, start, fund, scenario):
    """Apply the design's retrospective shocks without changing any calendar row."""
    anchor = None
    for n, (month, clock) in enumerate(((m, ds) for m, ds in data.items() if m >= start), 1):
        dates = [d for d, _ in clock]
        check(len(dates) > 15 and dates[0][:7] == dates[-1][:7] == month, "incomplete month")
        values = [price(p[fund]) if fund != "CASH" else 1. for _, p in clock]
        if n > SAVE + 1 and scenario == "gap_down":
            values = [p * .9 for p in values]
        if n > SAVE + 1 and scenario == "flat_gap":
            scale = anchor / values[3]
            values = [anchor] * 4 + [v * scale for v in values[4:]]
        anchor = values[-1]
        yield n, month, dates, values


class Account:
    def __init__(self, cost):
        self.fixed, self.rate = COST[cost]
        self.units = 0.
        self.cash = INITIAL
        self.mature = 0
        self.reset()

    def reset(self):
        self.fees = self.turnover = 0.
        self.buys = self.sales = self.full_sales = 0
        self.sale_gross = self.buy_gross = 0.

    def exit_cost(self, p):
        return self.fixed + self.rate * self.units * p if self.units > 0 else 0.

    def net(self, p):
        return self.cash + self.units * p - self.exit_cost(p)

    def charge(self, dollars):
        check(isfinite(dollars) and dollars > 0, "trade size")
        fee = self.fixed + self.rate * dollars
        self.fees += fee
        self.turnover += dollars
        return fee

    def buy(self, p, session):
        price(p)
        if self.cash < 25:
            return
        check(session >= self.mature, "unsettled proceeds used")
        value = (self.cash - self.fixed) / (1 + self.rate)
        self.units += value / p
        close(value + self.charge(value), self.cash, "purchase funding")
        self.cash = 0.
        self.buy_gross += value
        self.buys += 1

    def liquidate(self, p, maturity):
        price(p)
        if not self.units:
            return
        before = self.net(p)
        dollars = self.units * p
        self.cash += dollars - self.charge(dollars)
        self.units = 0.
        self.sales += 1
        self.sale_gross += dollars
        self.full_sales += 1
        self.mature = maturity
        close(before, self.cash, "exit fee charged twice")
        check(self.cash >= 0, "unfunded liquidation")

    def earmark(self, p, principal, request, partial):
        """Raise the requested dollars. No payment is released at the trade close."""
        price(p)
        value = self.net(p)
        check(request >= 0 and (partial or not self.units), "withdrawal setup")
        if not partial or not self.units:
            return min(request, cents(value - principal))
        # The passive fund uses all new cash on the first trading close.
        check(self.cash == 0, "unmodeled mixture of idle cash and shares")
        amount = min(request, cents(value - principal - self.fixed))
        if amount <= 0:
            return 0.
        dollars = (amount + self.fixed) / (1 - self.rate)
        check(0 < dollars < self.units * p, "partial size")
        self.units -= dollars / p
        close(dollars - self.charge(dollars), amount, "net sale proceeds")
        self.cash = amount
        self.sales += 1
        self.sale_gross += dollars
        close(self.net(p), value - self.fixed, "residual exit reserve")
        return amount


def crossing(before_gross, retained_gross, amount, cost):
    """One-step break-even at the same order date, holdings and bill."""
    fixed, rate = COST[cost]
    cash_after_sale = before_gross * (1 - rate) - fixed - amount
    check(cash_after_sale >= 25 and retained_gross > 0, "paired repurchase")
    repurchased = (cash_after_sale - fixed) / (1 + rate)
    return repurchased, repurchased / retained_gross


def run(data, label, idle=()):
    start, fund, contribution, cost, scenario, policy = label.values()
    check(policy in ("full", "partial", "retain") and fund in ("SPY", "QQQ", "IEF", "CASH"), "design")
    bal = Account(cost)
    schedule = list(timeline(data, start, fund, scenario))
    check(schedule[0][1] == start and schedule[-1][1] == "2026-06", "calendar endpoints")
    previous = principal = INITIAL
    latest_p = 1.
    serial = 0
    peak = unit = 1.
    dd = deficit = 0.
    peak_day = trough = "initial"
    dd_origin = principal_day = None
    lag = 2 if scenario == "delay" else 1
    queue = {}
    gains, rows, breakeven = [], [], []
    for n, month, dates, prices in schedule:
        spending = n > SAVE
        final_month = n == len(schedule)
        cash_target = fund == "CASH" or month in idle
        earned = 0 if scenario == "interruption" and SAVE < n <= SAVE + 6 else contribution
        deposit, income = (0, earned) if spending else (earned, 0)
        check(deposit + income == earned and not deposit * income, "income double use")
        due_to_release = queue.pop(n, None)
        release = due_to_release[0] if due_to_release else 0.
        if release:
            check(due_to_release[1] < dates[3], "same-month spending")
        received = income + release
        bill = TARGET if spending else 0.
        paid = min(received, bill)
        excess = received - paid
        opening_exit = bal.exit_cost(latest_p)
        close(bal.net(latest_p), previous, "opening balance")
        bal.reset()
        gross_gap = gross_other = 0.
        held = idle_sessions = blocked = 0
        idle_dollars = exposure_dollars = blocked_dollars = 0.
        min_net, min_day = float("inf"), None
        monthly_deficit = 0.
        order_date = sale_date = None
        allocation = 0.
        next_buy = max(serial + 1, bal.mature)
        free_conversion = None
        for j, (day, p) in enumerate(zip(dates, prices, strict=True)):
            serial += 1
            price(p)
            last = j == len(prices) - 1
            # Exposure and idle dollars held going into each close, before trading.
            idle_sessions += int(bal.units == 0)
            held += int(bal.units > 0)
            idle_dollars += bal.cash
            if serial <= bal.mature and bal.cash > 0:
                blocked += 1
                blocked_dollars += bal.cash
            exposure_dollars += bal.units * latest_p
            change = bal.units * (p - latest_p)
            if n > SAVE + 1 and j <= 3:
                gross_gap += change
            else:
                gross_other += change
            latest_p = p
            if j == 0 and cash_target and bal.units:
                bal.liquidate(p, serial + 3)
                sale_date = day
            if not cash_target and serial == next_buy:
                before_buy = bal.net(p)
                bal.buy(p, serial)
                if bal.buys:
                    order_date = day
                    if bal.fixed == bal.rate == 0.:
                        free_conversion = p, bal.units, bal.cash, before_buy
            if last:
                before_sale_gross = bal.units * p
                before_sale_net = bal.net(p)
                if final_month or (spending and policy == "full"):
                    bal.liquidate(p, serial + 4)
                if spending and policy != "retain":
                    allocation = bal.earmark(p, principal, TARGET - income, policy == "partial" and not final_month)
                if before_sale_gross > bal.units * p:
                    sale_date = day
                if n > SAVE and not final_month and not cash_target and policy == "partial":
                    check(bal.sales == int(allocation > 0), "unnecessary partial sale")
                    close(before_sale_net - bal.net(p), bal.fixed if allocation else 0., "incremental charge")
                    if scenario == "base" and cost != "zero":
                        next_fourth = schedule[n][3][3]
                        repurchased, ratio = crossing(before_sale_gross, bal.units * p, allocation, cost)
                        actual = next_fourth / p
                        advantage = bal.units * next_fourth - repurchased
                        close(advantage, bal.units * p * (actual - ratio), "crossing identity")
                        breakeven.append(dict(**label, n=n, month=month, next_fourth=schedule[n][2][3],
                                             allocation=allocation, before_gross=before_sale_gross,
                                             retained_gross=bal.units * p, repurchased_gross=repurchased,
                                             break_even_ratio=ratio, actual_ratio=actual, partial_advantage=advantage))
            value = bal.net(p)
            # A free purchase preserves wealth exactly at the same price and holdings,
            # including repeated prices on later sessions. Keep the earliest tied low.
            if free_conversion and free_conversion[:3] == (p, bal.units, bal.cash):
                value = free_conversion[3]
            check(value > 0 and isfinite(value) and min(bal.cash, bal.units) >= 0, "invalid balance")
            if value < min_net:
                min_net, min_day = value, day
            monthly_deficit = max(monthly_deficit, principal - value)
            if principal - value > deficit:
                deficit, principal_day = principal - value, day
            current = unit * (value / previous)
            if current > peak:
                peak, peak_day = current, day
            if 1 - current / peak > dd:
                dd, dd_origin, trough = 1 - current / peak, peak_day, day
        unit = current
        gain = value - previous
        gross_gain = gross_gap + gross_other
        closing_exit = bal.exit_cost(latest_p)
        close(gain, gross_gain - bal.fees - closing_exit + opening_exit, "market change and cost reconciliation")
        check(0 <= allocation <= bal.cash, "overspent cash")
        close(allocation * 100, round(allocation * 100), "fractional cent payout")
        if allocation:
            queue[n + lag] = allocation, dates[-1]
        bal.cash += deposit - allocation
        principal += deposit
        closing = bal.net(latest_p)
        close(closing + allocation - deposit - previous, gain, "external flow reconciliation")
        check(not allocation or closing + EPS >= principal, "distribution consumed supplied principal")
        if cash_target and not bal.sales:
            check(gain == 0, "cash gained or lost")
        if not spending:
            check(not (allocation or release or paid or excess), "early bill")
        if n == SAVE + 1:
            check(release == 0 and paid == income, "first payment funded by future cash")
        gains.append(gain)
        rows.append(dict(**label, n=n, month=month, start_day=dates[0], end_day=dates[-1],
                         target="CASH" if cash_target else fund, spending=int(spending),
                         opening=previous, closing=closing, earned=earned, deposit=deposit, supplied=principal,
                         external_spent=income, gain=gain, rolling_12=fsum(gains[-12:]) if n >= 12 else None,
                         allocated=allocation, released=release, release_day=dates[3] if release else None,
                         release_from=due_to_release[1] if release else None, pending=fsum(a for a, _ in queue.values()),
                         mix_available=received, paid=paid, gap_available=bill - paid, excess=excess,
                         gap_allocated=bill - income - allocation, fees=bal.fees, turnover=bal.turnover,
                         buys=bal.buys, sales=bal.sales, full_sales=bal.full_sales,
                         buy_date=order_date, sale_date=sale_date, buy_gross=bal.buy_gross,
                         sale_gross=bal.sale_gross, gross_gap=gross_gap, gross_other=gross_other,
                         gross_gain=gross_gain, exit_reserve=closing_exit, invested_close=bal.units * latest_p,
                         cash_close=bal.cash, held_sessions=held, idle_sessions=idle_sessions,
                         awaiting_reentry_sessions=blocked, idle_dollar_sessions=idle_dollars,
                         awaiting_reentry_dollar_sessions=blocked_dollars, exposure_dollar_sessions=exposure_dollars,
                         drawdown=dd, peak_principal_gap=deficit, monthly_principal_gap=monthly_deficit,
                         min_daily_value=min_net, min_daily_day=min_day))
        previous = closing
    check(bal.units == 0 and bal.cash == previous and rows[-1]["exit_reserve"] == 0, "unliquidated holding")
    account = summary(label, rows, dd_origin, trough, principal_day, idle)
    return account, rows, breakeven


def summary(label, rows, dd_origin, trough, principal_day, idle):
    saving, spend = rows[:SAVE], rows[SAVE:]
    last = rows[-1]
    def total(name, scope=rows):
        return fsum(row[name] for row in scope)

    def count(name, scope=rows):
        return int(total(name, scope))

    def first(scope, condition, key="month"):
        return next((r[key] for r in scope if condition(r)), None)

    final, supplied = last["closing"], last["supplied"]
    gain = total("gain")
    pending = last["pending"]
    spent = total("paid")
    phase_gain, allocation = total("gain", spend), total("allocated")
    close(final + allocation - supplied, gain, "investment account")
    close(total("released") + pending, allocation, "transfer queue")
    close(total("earned"), total("deposit") + total("external_spent"), "outside income")
    close(INITIAL + total("earned") + gain, final + spent + pending + total("excess"), "household")
    close(total("gross_gain") - total("fees"), gain, "terminal costs")
    close(total("gap_available") + spent, len(spend) * TARGET, "bills")
    close(total("fees"), count("buys") * COST[label["cost"]][0] + count("sales") * COST[label["cost"]][0] +
          total("turnover") * COST[label["cost"]][1], "fee count")
    if label["fund"] == "CASH":
        check(gain == allocation == total("fees") == 0 and final == supplied, "cash benchmark")
    if label["policy"] == "retain":
        check(not (allocation or pending or total("released")), "retain made payment")
    worst = min(rows, key=lambda r: r["gain"])
    best = max(rows[11:], key=lambda r: r["rolling_12"])
    worst_year = min(rows[11:], key=lambda r: r["rolling_12"])
    return dict(**label, months=len(rows), end=last["month"], spending_months=len(spend),
                idle_from=idle[0] if idle else None, idle_to=idle[-1] if idle else None,
                total_earned=total("earned"), deposits=total("deposit"), supplied=supplied,
                start_spending_cash=spend[0]["opening"], final_cash=final, gain=gain, average_gain=gain/len(rows),
                first_12_gain=total("gain", rows[:12]), first_16_gain=total("gain", rows[:16]),
                after_12_gain=total("gain", rows[12:]), last_12_gain=total("gain", rows[-12:]),
                last_month_gain=last["gain"], months_4k=sum(r["gain"] >= TARGET for r in rows),
                losing_months=sum(r["gain"] < 0 for r in rows), worst_month=worst["month"],
                worst_gain=worst["gain"], best_rolling_start=rows[best["n"] - 12]["month"],
                best_rolling_end=best["month"], best_rolling_gain=best["rolling_12"],
                worst_rolling_end=worst_year["month"], worst_rolling_gain=worst_year["rolling_12"],
                drawdown=last["drawdown"], drawdown_high=dd_origin, drawdown_low=trough if dd_origin else None,
                max_below_principal=last["peak_principal_gap"], max_gap_date=principal_day,
                spend_max_below_principal=max(r["monthly_principal_gap"] for r in spend),
                spend_months_below=sum(r["closing"] < r["supplied"] - EPS for r in spend),
                ending_below_supplied=max(0., supplied - final), accumulation_gain=total("gain", saving),
                spending_phase_gain=phase_gain, spending_negative=sum(r["gain"] < 0 for r in spend),
                external_spent=total("external_spent"), allocated=allocation, released=total("released"),
                pending=pending, paid=spent, full_allocations=sum(r["gap_allocated"] == 0 for r in spend),
                zero_allocations=sum(r["allocated"] == 0 for r in spend),
                partial_allocations=sum(0 < r["allocated"] < TARGET - r["external_spent"] for r in spend),
                full_available=sum(r["gap_available"] == 0 for r in spend),
                full_from_current=sum(r["gain"] + r["external_spent"] >= TARGET for r in spend),
                first_short=first(spend, lambda r: r["gap_allocated"] > 0),
                first_release=first(spend, lambda r: r["released"] > 0, "release_day"),
                last_release=first(reversed(spend), lambda r: r["released"] > 0, "release_day"),
                first_short_after_start=first(spend[1:], lambda r: r["gap_available"] > 0),
                target=TARGET*len(spend), allocated_shortfall=total("gap_allocated"),
                available_shortfall=total("gap_available"), available_excess=total("excess"),
                opening_wealth_used=max(0., min(allocation, allocation - phase_gain)),
                phase_gain_less_allocations=phase_gain - allocation,
                fees=total("fees"), accumulation_fees=total("fees", saving), spending_fees=total("fees", spend),
                turnover=total("turnover"), buys=count("buys"), sales=count("sales"),
                full_sales=count("full_sales"), sale_gross=total("sale_gross"), buy_gross=total("buy_gross"),
                gross_gap=total("gross_gap"), gross_other=total("gross_other"), gross_gain=total("gross_gain"),
                held_sessions=count("held_sessions"), idle_sessions=count("idle_sessions"),
                awaiting_reentry_sessions=count("awaiting_reentry_sessions"),
                idle_dollar_sessions=total("idle_dollar_sessions"),
                awaiting_reentry_dollar_sessions=total("awaiting_reentry_dollar_sessions"),
                exposure_dollar_sessions=total("exposure_dollar_sessions"),
                spend_idle_dollar_sessions=total("idle_dollar_sessions", spend))
