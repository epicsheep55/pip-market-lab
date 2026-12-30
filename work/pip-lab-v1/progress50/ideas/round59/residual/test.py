"""Invented ledgers only. No schedule, outcome or archive input."""
from datetime import datetime, UTC
from fractions import Fraction as Q
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute59 import (BRIDGE, END, H, KEYS, PLAN, check, checks, compare, inspect,
                         overlap, release, tables, turnover)

check(release / "Plan.md", PLAN)
START = datetime(2026, 8, 1, tzinfo=UTC)
STOP = (END - START)//H
EXTRA = Q(".0002")


def stamp(offset):
    return (START+offset*H).strftime("%Y-%m-%dT%H:%MZ")


def made(hold, events, fee=Q(0)):
    """Each event specifies a recorded status or a sale hour and adjusted price."""
    sales, reviews, coin = {}, {}, {}
    cash, g, best = Q(8), Q(0), Q(0)
    for h, name, event in events:
        t = stamp(h)
        reviews[t] = dict(status=event if isinstance(event, str) else "bought", symbol=name)
        if isinstance(event, str):
            continue
        dt, sale = event
        buy, sell = Q(".5"), Q(sale)
        debit, credit = buy*Q("1.001")+fee, sell*Q(".999")-fee
        gross, net = sell-buy+Q(".002"), credit-debit
        cash += net
        g += gross
        best = max(best, net)
        coin[name] = coin.get(name, Q(0))+net
        sales[t] = dict(decision=t, symbol=name, entry=stamp(h+1), exit=stamp(h+dt),
                        reason="time" if dt==hold+1 else "stop", units="1", buy=buy,
                        sell=sell, debit=debit, credit=credit, gross=gross, net=net,
                        settled=cash, cap=".62")
    top = min((c for c in coin if coin[c] > 0), key=lambda c: (-coin[c], c), default="")
    account = dict(sales=len(sales), cash=cash, no_best=cash-best, top=top,
                   no_asset=cash-coin.get(top, 0), no_zec=cash-coin.get("ZEC",0),
                   gross=g, cost=g+8-cash, missing="0", unresolved="0")
    return sales, reviews, account


def paired(a, b, fee=Q(0)):
    old, before, _ = made(24,a,fee)
    new, after, _ = made(72,b,fee)
    result = compare(old, new, before, after, fee)
    bridge = turnover(old, new, fee, result[-1])
    return result, dict(zip(BRIDGE[3:], bridge, strict=True))


def whole(hold):
    books, reviews, accounts = {}, {}, {}
    for k in KEYS:
        fee = EXTRA if k[-1]=="200" else Q(0)
        start = -365*24 if k[0]=="full" else 0
        events = [(h, "ZEC", (hold+1, ".54" if hold==24 else ".52")) if h==0
                  else (h, "", "blank") for h in range(start, STOP, 6)]
        books[k], reviews[k], account = made(hold, events, fee)
        accounts[k] = {"": account}
    return accounts, books, reviews


class Reconcile(unittest.TestCase):
    def test_same_stops_bind_through_last_hour(self):
        for h in (1, 24):
            event = [(0, "ZEC", (h, ".41"))]
            (r, _, exits, _, _), _ = paired(event, event)
            self.assertEqual(exits["stop","stop"][0], 1)
            self.assertEqual([r[10],r[-1]], [0,0])
            with self.assertRaises(AssertionError):
                paired(event, [(0,"ZEC",(h+1,".41"))])
            with self.assertRaises(AssertionError):
                paired(event, [(0,"ZEC",(h,".40"))])
            with self.assertRaises(AssertionError):
                paired(event, [(0,"ZEC",(73,".54"))])

    def test_longer_stop_window_and_time_exit(self):
        old = [(0,"ETH",(25,".54"))]
        for h in (25, 72):
            (r, _, exits, _, _), _ = paired(old, [(0,"ETH",(h,".41"))])
            self.assertEqual(exits["time","stop"][0], 1)
            self.assertEqual(r[4], Q("-.13"))
        for h in (24,74):
            with self.assertRaises(AssertionError):
                paired(old, [(0,"ETH",(h,".41"))])
        (r, _, exits, _, _), bridge = paired(old, [(0,"ETH",(73,".52"))])
        self.assertEqual(exits["time","time"][0], 1)
        self.assertEqual(r[4:8], [Q("-.02"), 0, Q(".00002"), Q("-.01998")])
        self.assertEqual(bridge["cost_delta"], Q("-.00002"))
        self.assertEqual(bridge["cash_delta"], Q("-.01998"))

    def test_displaced_and_new_due_to_occupancy(self):
        a = [(0,"ZEC",(25,".54")), (30,"SOL",(25,".55")),
             (60,"BTC",(25,".51")), (78,"ETH","busy")]
        b = [(0,"ZEC",(73,".52")), (30,"SOL","busy"),
             (60,"BTC","busy"), (78,"ETH",(73,".54"))]
        (r, _, _, rows, _), bridge = paired(a,b,EXTRA)
        self.assertEqual(r[:4], [1,2,1,0])
        self.assertEqual([(row[0],row[1],row[2]) for row in rows if row[2]],
                         [("lost","busy",2),("added","busy",1)])
        self.assertEqual(bridge["fixed_delta"], Q("-.0004"))
        self.assertEqual(bridge["debit_delta"], Q("-.5007"))
        self.assertEqual(bridge["lost_gross_delta"], Q("-.064"))
        self.assertEqual(bridge["added_gross_delta"], Q(".042"))

    def test_blank_busy_late_refusal_order(self):
        a = [(STOP-78,"BTC",(25,".54")), (STOP-48,"SOL",(25,".54")),
             (STOP-12,"","blank"), (STOP-6,"ETH","late")]
        b = [(STOP-78,"BTC",(73,".53")), (STOP-48,"SOL","busy"),
             (STOP-12,"","blank"), (STOP-6,"ETH","busy")]
        paired(a,b)
        b[-1] = (STOP-6,"ETH","late")
        with self.assertRaises(AssertionError):
            paired(a,b)
        late = [(STOP-73,"SOL","late")]
        (result, _, _, why, _), _ = paired([(STOP-73,"SOL",(25,".51"))], late)
        self.assertEqual(result[1], 1)
        self.assertEqual([row[1] for row in why if row[2]], ["late"])
        for hold in (24,72):
            record = [(STOP-hold-1,"ZEC",(1,".41"))]
            with self.assertRaises(AssertionError):
                inspect(*made(hold,record)[:2],hold,Q(0))

    def test_occupied_through_sale_hour(self):
        pair = [(0,"SOL",(6,".41")), (6,"ETH","busy"), (12,"ZEC","open")]
        paired(pair,pair)
        with self.assertRaises(AssertionError):
            paired(pair, [pair[0],(6,"ETH","open"),pair[2]])

    def test_empty_no_gain_tie_and_missing(self):
        for events, name in (([], ""), ([(0,"SOL",(2,".41"))],""),
                             ([(0,"ZEC",(73,".54")), (78,"BTC",(73,".54"))],"BTC")):
            trades, _, account = made(72,events)
            fields = checks(account,trades,Q(0))
            self.assertEqual(fields[4],name)
            self.assertEqual(fields[-1],"1/2" if name else "")
            account["unresolved"] = "1"
            with self.assertRaises(AssertionError):
                checks(account,trades,Q(0))

    def test_repeated_lot_needs_same_order_terms(self):
        event = [(0,"SOL",(73,".54"))]
        a = made(72,[(-96,"ETH",(73,".53"))]+event)[0]
        b = made(72,event)[0]
        self.assertEqual(overlap(a,b), [2,1,1,0,0,2,Q(".03896")])
        self.assertEqual(overlap(a,made(72,event,EXTRA)[0])[:6], [2,1,0,1,1,3])

    def test_complete_output(self):
        data = tables(whole(24),whole(72))
        self.assertEqual({k: len(v)-1 for k,v in data.items()},
                         {"Attribution.csv":8, "Symbols.csv":56, "Exits.csv":64,
                          "Repeated.csv":8, "Reasons.csv":64, "Checks.csv":16, "Bridge.csv":8})
        for row in data["Repeated.csv"][-4:]:
            self.assertEqual(row[:1]+row[5:6], ["PIP-426", 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
