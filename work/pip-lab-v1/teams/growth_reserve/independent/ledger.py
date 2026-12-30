"""PIP-251 independent implementation. A dated journal with separate settlement and custody ledgers."""
from __future__ import annotations
from collections import Counter
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_EVEN, getcontext
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calendar_check import Market, DAY, require

getcontext().prec = 50
getcontext().rounding = ROUND_HALF_EVEN
ZERO, ORIGINAL, HURDLE = D(0), D(40000), D(44000)
POLICIES = ("Hold", "Keep", "Protect", "Split", "SplitNoBTC", "SplitNoETH", "Pay")
RATES = {"Base": (D("0.0005"), D("0.002")), "Stress": (D("0.002"), D("0.005"))}


def cents(v):
    require(v >= 0, "negative requested spending")
    return v.quantize(D(".01"), rounding=ROUND_DOWN)


def scenarios(market):
    months = list(market.months)
    periods = dict(Long=months, Early=months[:48], Late=months[48:])
    periods.update({months[i]:months[i:i+12] for i in range(67)})
    require(len(periods) == 70 and periods["Late"][0] == "2024-01", "periods")
    for span, block in periods.items():
        for policy in POLICIES:
            for cost in RATES:
                yield (span, policy, cost), block


def split(q, h, rule):
    # Here q = initial capital + all closed net Growth profit, independently of transfers.
    require(rule != "Hold", "Hold cannot reset")
    transfer = cents(max(ZERO, q - h) / 2) if rule != "Keep" else ZERO
    lock = transfer if rule == "Protect" else cents(transfer / 2)
    return max(q,h), lock, transfer - lock


def allowed(available, net, realized, taken):
    return cents(max(ZERO, min(D(4000), available, net - ORIGINAL, realized - taken)))


class Journal:
    def __init__(self, key, market):
        self.key = key
        self.market = market
        self.rule = key[1]
        self.stockfee, self.coinfee = RATES[key[2]]
        self.available = {"G": ORIGINAL, "C": ZERO}
        self.pending = {"G": ZERO, "C": ZERO}
        self.closed = {"G": ZERO, "C": ZERO}
        self.positions = {}
        self.floor = self.taken = self.sent = self.fees = ZERO
        self.crest = HURDLE
        self.count = Counter()
        self.last_close = None
        self.growth_budgets = {}
        self.payouts = []
        self.transfers = []
        self.coin_days = []
        self.first_lot = None
        self.risk = {}

    def price_terms(self, ticker):
        return (D(1),self.stockfee) if ticker == "SPY" else (ZERO,self.coinfee)

    def fill(self, side, acct, ticker, d, budget=None):
        price = self.market.mark[d][ticker]
        if ticker != "SPY":
            if side == "buy":
                price = self.market.coin[ticker][d][0]
                prior = d - 2 * DAY
            else:
                prior = d - DAY
            volume_limit = self.market.coin[ticker][prior][2] / 100
            self.coin_days.append((d, prior))
        else:
            require(d in self.market.session, "SPY holiday trade")
        flat, rate = self.price_terms(ticker)
        leg = acct,ticker
        previous, book = self.positions.get(leg, (ZERO, ZERO))
        if side == "buy":
            budget = cents(budget)
            if budget < 10:
                return
            shares = ((budget-flat) / (price * (1+rate))).quantize(D("0.00000001"),rounding=ROUND_DOWN)
            require(shares > 0, "zero units")
        else:
            require(previous > 0, "selling missing position")
            shares = previous
        gross = shares * price
        charge = gross * rate + flat
        if ticker != "SPY" and (gross < 5 or shares > volume_limit):
            require(side == "buy", "unpriceable liquidation")
            self.count["blocked"] += 1
            return
        if side == "buy":
            debit = gross + charge
            require(debit <= budget <= self.available[acct], "unsettled or joint funds")
            self.available[acct] -= debit
            self.positions[leg] = previous + shares, book + debit
            if acct == "C" and self.first_lot is None:
                self.first_lot = d, shares, debit
        else:
            credit = gross - charge
            require(credit > 0, "nonpositive exit")
            self.closed[acct] += credit - book
            self.pending[acct] += credit
            del self.positions[leg]
            self.last_close = d
        self.count[side] += 1
        self.fees += charge

    def settle(self, d, final=False):
        if not final:
            require(self.last_close is not None and self.last_close < d, "reused exit")
            require(sum(self.last_close < s <= d for s in self.market.us[d.isoformat()[:7]]) >= 5,
                    "cash used before fifth session")
        for acct in ("G", "C"):
            self.available[acct] += self.pending[acct]
            self.pending[acct] = ZERO

    def new_cycle(self, d):
        self.settle(d)
        require(all(k[0] == "C" for k in self.positions), "open Growth at reset")
        q = ORIGINAL + self.closed["G"]
        require(q == self.available["G"] + self.sent, "growth identity")
        self.crest, protected, investable = split(q, self.crest, self.rule)
        delta = protected + investable
        require(delta <= self.available["G"] and self.sent+delta <= max(self.sent, q-ORIGINAL),
                "sweep exceeds cash or prior net profit")
        self.available["G"] -= delta
        self.floor += protected
        self.available["C"] += investable
        self.sent += delta
        if delta > 0:
            self.transfers.append((d.isoformat(), delta, self.floor, self.available["G"], self.sent))

    def pay(self, d):
        require(self.rule == "Pay" and not any(self.pending.values()), "payment on unsettled balance")
        current = self.mark(d - DAY)["liquid"]
        amount = allowed(self.available["C"], current, self.closed["G"], self.taken)
        if amount:
            require(current-amount >= ORIGINAL, "principal lost at release")
            self.available["C"] -= amount
            self.taken += amount
            self.payouts.append((d.isoformat(), amount))

    def enter_fund(self, d):
        funding = self.available["G"]
        self.growth_budgets = {s:funding/10 for s in ("BTC","ETH") if self.rule != "SplitNo"+s}
        self.fill("buy", "G", "SPY", d, funding*D("0.8"))
        if self.rule.startswith("Split"):
            self.fill("buy", "C", "SPY", d, self.available["C"])

    def enter_coin(self, d):
        for ticker, amount in self.growth_budgets.items():
            self.fill("buy", "G", ticker, d, amount)
        self.growth_budgets.clear()

    def mark(self, d):
        group = {"G":ZERO, "C":ZERO}
        for (who, asset), (units, _) in self.positions.items():
            flat, rate = self.price_terms(asset)
            group[who] += self.market.mark[d][asset] * units * (1-rate) - flat
        growth = group["G"] + self.available["G"] + self.pending["G"]
        free = self.available["C"] + self.pending["C"]
        net = growth + group["C"] + free + self.floor
        return dict(growth=growth,locked=self.floor,invested=group["C"],unlocked=free,
                    liquid=net,paid=self.taken,economic=net+self.taken)

    def verify_balances(self):
        for acct in ("G", "C"):
            expected = ORIGINAL - self.sent if acct == "G" else self.sent - self.floor - self.taken
            expected += self.closed[acct]
            open_basis = sum(cost for leg, (_,cost) in self.positions.items() if leg[0] == acct)
            require(self.available[acct] + self.pending[acct] + open_basis == expected, "ledger drift")
            require(self.available[acct] >= 0 and self.pending[acct] >= 0, "borrow")

    def run(self, months):
        start = self.market.months[months[0]][0]
        peak = trough = high_day = start
        high = low = last = ORIGINAL
        dd = worst = ZERO
        link = link_peak = D(1)
        yesterday = ORIGINAL
        link_dd = peak_coins = ref_high = ref_dd = ZERO
        below = 0
        rows = []
        for ordinal, m in enumerate(months):
            sessions, days = self.market.us[m], self.market.months[m]
            last_month = ordinal+1 == len(months)
            new = ordinal%3 == 0 and self.rule != "Hold"
            opening = sessions[0] if ordinal == 0 else sessions[4] if new else None
            closing = last_month or (ordinal%3 == 2 and self.rule != "Hold")
            for d in days:
                prior_sent = self.sent
                if d == sessions[4]:
                    if new and ordinal > 0:
                        self.new_cycle(d)
                    if self.rule == "Pay":
                        self.pay(d)
                if d == opening:
                    self.enter_fund(d)
                elif opening and d == opening + DAY:
                    self.enter_coin(d)
                if closing and d == sessions[-1]:
                    for who in ("G", "C"):
                        if (who,"SPY") in self.positions and (who == "G" or last_month):
                            self.fill("sell", who, "SPY", d)
                if closing and d == days[-1]:
                    for ticker in ("BTC","ETH"):
                        if ("G",ticker) in self.positions:
                            self.fill("sell", "G", ticker, d)
                    if last_month:
                        self.settle(d, final=True)
                self.verify_balances()
                current = self.mark(d)
                economic = current["economic"]
                # Reconstruct unwithdrawn Growth with a chain-linked index.
                link = link * (current["growth"]+self.sent-prior_sent) / yesterday
                yesterday = current["growth"]
                link_peak = max(link_peak,link)
                link_dd = max(link_dd,1-link/link_peak)
                cash = self.floor + sum(self.available.values()) + sum(self.pending.values())
                marks = [(s,u*self.market.mark[d][s]) for (_,s),(u,_) in self.positions.items()]
                gross = cash + sum(v for _,v in marks)
                coins = sum(v for s,v in marks if s!="SPY")
                peak_coins = max(peak_coins, coins/gross)
                if self.first_lot is not None:
                    _,units,cost = self.first_lot
                    reference = units*self.market.mark[d]["SPY"]*(1-self.stockfee)-1
                    ref_high = max(ref_high,cost,reference)
                    ref_dd = max(ref_dd,1-reference/ref_high)
                below += int(current["liquid"] < ORIGINAL)
                low = min(low,economic)
                if economic > high:
                    high, high_day = economic,d
                loss = high - economic
                if loss / high > dd:
                    dd, peak, trough = loss/high,high_day,d
                worst = max(worst,loss)
            events = dict(fees=self.fees,buys=self.count["buy"],sales=self.count["sell"],blocked=self.count["blocked"])
            rows.append(dict(month=m,**current,change=economic-last,realized=sum(self.closed.values()),
                             swept=self.sent,high=self.crest,**events))
            last = economic
        require(not self.positions and not any(self.pending.values()), "incomplete terminal sale")
        require(economic == ORIGINAL + sum(self.closed.values()), "terminal profit")
        require(self.sent + self.closed["C"] == self.floor + self.available["C"] + self.taken,
                "double-counted locked cash or payments")
        self.risk = dict(growth_dd=link_dd,peak_coins=peak_coins,below_initial=below,
                         first_lot_date=self.first_lot[0].isoformat() if self.first_lot else "",
                         first_lot_dd=ref_dd if self.first_lot else "")
        result = dict(months=len(months),final=current["liquid"],paid=self.taken,economic=economic,net=economic-ORIGINAL,
                      locked=self.floor,**events,drawdown=dd,peak=peak.isoformat(),trough=trough.isoformat(),
                      worst_dollars=worst,low=low,**self.risk)
        return result,rows
