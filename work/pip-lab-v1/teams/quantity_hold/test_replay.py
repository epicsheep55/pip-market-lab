"""Synthetic boundary checks only. No historical candles are read here."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from record import LAB, TICKERS, check, encode, output, require_version, verify_scope
from replay import (D, START, FEE, ZERO, H, Rule, Bar, bounds, size, ticked, parse, features,
                    rank, history, read_rules, run, best, challenge, WINDOWS)
from dataclasses import replace
from random import Random
import unittest

sys.path.insert(1,str(LAB/"engine"))
from rules import row as reference_row, pick as reference_pick

S = 200*H
R = S+90*H
BASE = Rule(D(".001"),D("10000"),D(".001"),D(".01"),D(".1"),D(50),D(".1"),D(".01"))
RULES = {s:BASE for s in TICKERS}
OTHER = dict.fromkeys(TICKERS,BASE)
HEADER = b"epoch,open,high,low,close,volume,turnover\n"


def bar(p=10, lo=None, close=None):
    a,b,c = D(p),D(lo if lo is not None else p),D(close if close is not None else p)
    return Bar(a,max(a,c),min(a,b,c),c)


def account(*, ticker="BNB", kind="lot", bp=0, right=R, edits=None, picks=None,
            terms=RULES, all_names=False, modified=False):
    book = {s:{t:bar() for t in range(S-168*H,right,H)} for s in TICKERS}
    for offset,value in (edits or {}).items():
        if value is None:
            del book[ticker][S+offset*H]
        else:
            book[ticker][S+offset*H] = value
    scans = {t:((picks or {}).get((t-S)//H,ticker),"up",7) for t in range(S,right,6*H)}
    if modified:
        scans[S] = (None,"missing",None)
    output,logs,effects = run(book,scans,terms,S,right,bp,kind,events=True)
    if all_names:
        challenge(output,book,{k:scans for k in [None,*TICKERS]},terms,S,right,bp,kind)
    return output


class DatesAndInputs(unittest.TestCase):
    def test_header_and_dates(self):
        self.assertEqual(WINDOWS["all"][1]-WINDOWS["december"][0],27*24*H)
        self.assertEqual(WINDOWS["first"][0],WINDOWS["prior"][0])
        self.assertEqual(WINDOWS["prior"][1],WINDOWS["december"][0])
        with self.assertRaises(ValueError):
            parse(b"bad\n",0,H)

    def test_absences_are_not_patched(self):
        data = HEADER+b"0,1,1,1,1,1,1\n7200,1,1,1,1,0,1\n10800,2,1,1,1,1,1\n"
        bars,cov = parse(data,0,4*H)
        self.assertEqual(set(bars),{0})
        self.assertEqual(cov["missing"],[H])
        self.assertEqual(set(cov["invalid"]),{2*H,3*H})

    def test_nans_and_nonpositive(self):
        data = HEADER+b"0,NaN,1,1,1,1,1\n3600,1,1,1,1,1,0\n7200,1,1,1,1,1,\n"
        bars,cov = parse(data,0,3*H)
        self.assertFalse(bars)
        self.assertEqual(len(cov["invalid"]),3)

    def test_malformed_dates(self):
        r = b",1,1,1,1,1,1\n"
        for data in (b"3600"+r+b"0"+r,b"0"+r+b"0"+r,b"1"+r,b"-1"+r,b"7200"+r,b"0,1\n"):
            with self.assertRaises(ValueError):
                parse(HEADER+data,0,2*H)

    def test_full_seven_histories(self):
        book = {s:{t:bar() for t in range(S-168*H,S,H)} for s in TICKERS}
        self.assertEqual(rank(history(book,S)),(None,"down",0))
        del book["ZEC"][S-168*H]
        self.assertEqual(rank(history(book,S),"ZEC"),(None,"missing",None))

    def test_unusual_turnover_is_flagged(self):
        rows,cov = parse(HEADER+b"0,1,1,1,1,5,20\n",0,H)
        self.assertTrue(rows)
        self.assertEqual(cov["turnover_price_warnings"],[0])

    def test_snapshot_consistency(self):
        r = read_rules()
        self.assertEqual(list(r),list(TICKERS))
        self.assertEqual(r["BTC"].minimum,D(".00001"))
        self.assertEqual(r["SOL"].step,D(".001"))


class Signals(unittest.TestCase):
    def test_original_engine_on_200_random_reviews(self):
        generator = Random(215)
        for _ in range(200):
            originals = []
            own = {}
            for s in TICKERS:
                closes = [10+generator.random()*2 for i in range(168)]
                bars = [(c,c,c,c,1.,1.,0.) for c in closes]
                features_ref = reference_row(bars)
                originals.append(features_ref)
                own[s] = features(closes)
                self.assertEqual(own[s],tuple(features_ref[i] for i in (1,2,9,11)))
            j = reference_pick(11,originals,[s+"USDT" for s in TICKERS],None)
            self.assertEqual(rank(own)[0],None if j is None else TICKERS[j])

    def test_ranking_and_ties(self):
        rows = {s:(.03,.05,.2,-1.) for s in reversed(TICKERS)}
        rows["SOL"] = (0,.4,.2,0)
        self.assertEqual(rank(rows)[0],"BNB")
        self.assertEqual(rank(rows,"BNB")[0],"BTC")

    def test_z_rsi_strict(self):
        rows = {s:(0,0,0,-1.75) for s in TICKERS}
        rows["BTC"] = (0,-.2,.4,-3.)
        self.assertIsNone(rank(rows)[0])
        rows["ZEC"] = (0,-.2,.39,-1.76)
        self.assertEqual(rank(rows)[0],"ZEC")

    def test_neutral_and_breadth_recomputed(self):
        rows = {s:(.01,.1 if i<4 else -.2,.3,-2.) for i,s in enumerate(TICKERS)}
        self.assertEqual(rank(rows),(None,"neutral",4))
        self.assertEqual(rank(rows,"XRP"),("BNB","up",4))
        self.assertEqual(rank(rows,"BNB"),(None,"neutral",3))


class Money(unittest.TestCase):
    def test_precision_and_caps(self):
        t = size(START,D(10),BASE,0)
        self.assertEqual((t.units,t.principal,t.debit,t.refused),(D(".061"),D(".61"),D(".61061"),None))
        self.assertEqual(size(D("4.25"),D(10),BASE,0).cap,D(".425"))
        self.assertEqual(size(D("4.20419"),D(10),BASE,0).refused,"cash_floor")
        self.assertIsNone(size(D("4.2042"),D(10),BASE,0).refused)
        self.assertEqual(size(D(100),D(10),BASE,0).cap,D(".62"))

    def test_lot_rounding_floor(self):
        t = size(START,D(400),BASE,0)
        self.assertEqual(t.units,D(".001"))
        self.assertEqual(t.refused,"lot_floor")
        self.assertEqual(size(START,D(900),BASE,0).refused,"base_min")
        self.assertIsNone(size(START,D(900),BASE,0,True).refused)

    def test_tick_down_up(self):
        self.assertEqual(ticked(D("10.001"),BASE,10,True),D("10.02"))
        self.assertEqual(ticked(D("10.001"),BASE,10,False),D("9.99"))
        self.assertEqual(ticked(D("10"),BASE,0,True),D("10"))

    def test_quote_increment_does_not_round_product(self):
        t = size(START,D("10.11"),BASE,0)
        self.assertNotEqual(t.principal % BASE.quote_step,ZERO)
        self.assertEqual(t.principal,t.price*t.units)

    def test_stress_minimum(self):
        t = size(START,D(10),replace(BASE,min_funds=D(".55")),0)
        self.assertEqual(t.refused,"stress_min_funds")
        self.assertIsNone(size(START,D(10),replace(BASE,min_funds=D(".5185")),0).refused)

    def test_sale_bounds(self):
        for px,q,why in (("100",".001",None), ("100",".0009","base_min"),
                         ("100",".0011","base_step"),("100","1","quote_max"),
                         ("99.9",".001","min_funds"),("1","10001","base_max")):
            self.assertEqual(bounds(BASE,D(px),D(q),False),why)
        self.assertEqual(bounds(replace(BASE,quote_min=D(".2")),D(100),D(".001"),False),"quote_min")

    def test_fractional_fee(self):
        r = account(kind="frac",right=S+26*H)
        self.assertEqual(r["sales"][0][8],D(".62"))
        self.assertLess(abs(r["cash"]-START+D(".62")*(1-D(".999")/D("1.001"))),D("1e-44"))


class Chronology(unittest.TestCase):
    def test_schedule_and_overlap(self):
        r = account()
        self.assertEqual([t[0] for t in r["sales"]],[S,S+30*H,S+60*H])
        self.assertEqual(r["busy"],12)
        self.assertEqual(r["sales"][0][2:5],[S+H,S+25*H,"time"])
        self.assertGreaterEqual(r["marked_dd"],r["settled_dd"])

    def test_late(self):
        self.assertEqual(account(right=S+25*H)["late"],5)
        self.assertEqual(len(account(right=S+26*H)["sales"]),1)

    def test_gate_recheck(self):
        r = account(edits={-1:bar(900)},right=S+26*H)
        self.assertEqual(r["rejected_close"],1)
        self.assertFalse(r["sales"])
        r = account(edits={1:bar(900)},right=S+26*H)
        self.assertEqual(r["rejected_open"],1)
        r = account(edits={1:bar(12)},right=S+26*H)
        self.assertEqual(r["sales"][0][5],D(".051"))

    def test_delayed_hour_not_used(self):
        self.assertEqual(account(edits={0:None}),account())

    def test_adjusted_threshold_entry_hour(self):
        r = account(edits={1:bar(10,"8.508")},bp=10,right=S+26*H)
        self.assertEqual(r["stops"],1)
        self.assertEqual(r["sales"][0][3],S+H)
        self.assertEqual(r["sales"][0][7],D("8.49"))

    def test_gap_stop_below_floor_on_sale(self):
        r = account(edits={2:bar(5)},right=S+26*H)
        self.assertEqual(r["sales"][0][7],D(5))
        self.assertEqual(r["sales"][0][4],"stop")
        self.assertLess(r["sales"][0][9],D(".42"))

    def test_delayed_reuse_after_stop(self):
        r = account(edits={6:bar(5)})
        self.assertEqual(r["sales"][1][0],S+12*H)

    def test_scheduled_exit_low_is_ignored(self):
        r = account(edits={25:bar(10,1)})
        self.assertEqual(r["stops"],0)

    def test_missing_held_or_exit(self):
        for gap in (2,24,25):
            r = account(edits={gap:None})
            self.assertEqual(r["unresolved"],S+gap*H)
            self.assertEqual(r["reviews"],1)
            self.assertIsNone(r["cash"])
            self.assertIsNone(r["net"])
            self.assertEqual(r["closed_net"],ZERO)
            self.assertEqual(r["pending"]["retained_cash"],START-r["pending"]["debit"])

    def test_gap_below_sale_minimum(self):
        r = account(edits={4:bar(1)})
        self.assertIsNone(r["cash"])
        self.assertEqual(r["pending"]["reason"],"sale_min_funds")

    def test_skip_missing_entry_and_missing_history(self):
        self.assertEqual(account(edits={1:None})["missed_entry"],1)
        self.assertEqual(account(modified=True)["missed_history"],1)

    def test_passive_never_stops(self):
        r = account(kind="sol",ticker="SOL",edits={1:bar(10,1),2:bar(1)})
        self.assertEqual(r["missing_marks"],1)
        self.assertEqual(r["stops"],0)
        self.assertEqual(r["sales"][0][3],R-H)
        for gap in (-1,1,3,89):
            r = account(kind="sol",ticker="SOL",edits={gap:None})
            self.assertEqual(r["unresolved"],S+gap*H)

    def test_no_best_and_alphabetical_tie(self):
        a = [S,"ZEC",*([None]*8),D(".1")]
        b = [S+H,"BNB",*([None]*8),D(".1")]
        self.assertEqual(best([a,b])[:2],(S,"BNB"))
        r = account(all_names=True,edits={25:bar(12)})
        self.assertEqual(r["best_d"],S)
        self.assertLess(r["no_best"],START)
        self.assertEqual(r["no_best_sales"],2)
        self.assertEqual(r["best_asset"],"BNB")
        r = account(all_names=True)
        self.assertIsNone(r["best_d"])
        self.assertIsNone(r["rerank"])


if __name__ == "__main__":
    require_version()
    action, pin = sys.argv[1:]
    check(action in ("issue","repeat"), "issue or repeat")
    verify_scope(pin)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    names = [t.id() for group in suite for t in group]
    report = unittest.TextTestRunner(verbosity=2).run(suite)
    if not report.wasSuccessful():
        sys.exit(1)
    print("Tests.json", output("Tests.json",encode(dict(passed=report.testsRun,tests=names,
                                          reference_reviews=200,scope=pin)),action=="issue"))
