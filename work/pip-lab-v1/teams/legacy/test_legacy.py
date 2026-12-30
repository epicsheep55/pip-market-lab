"""Offline controls for frozen timing, costs, summary and receipt integrity."""
import csv, json, unittest
from collections import Counter
from pathlib import Path

import legacy as ll
from legacy import sim, rules, tape, HERE, OUT, digest
import report


class Fixture:
    start = tape.ts("2020-02") - ll.WARM*3600
    n = ll.WARM + 29*24
    syms = ll.SYMS

    def __init__(self):
        self.changes = {}

    def col(self,j,i,k):
        if not 0 <= i < self.n:
            raise AssertionError("future read")
        return self.changes.get((j,i,k), (100.,101.,99.,100.,100.,1.,50.)[k])


def sample(x, picks):
    return ll.run_path(x,{(1,1):picks},"2020-02","2020-03",1,1,sim.CASES[0])


class Semantics(unittest.TestCase):
    def test_benchmark_and_trade_timing(self):
        x = Fixture()
        start = ll.WARM
        x.changes.update({(0,start,0):25.,(0,start+1,0):100.,(0,start+25,0):110.,
                          (ll.BTC,start+1,0):20.,(ll.BTC,x.n-1,0):30.})
        p = sample(x,[(start,0),(start+6,0),(x.n-24,0)])
        self.assertEqual(p["n"],1)
        self.assertEqual(p["trades"][0][2:5],[tape.ts("2020-02")+3600,tape.ts("2020-02")+25*3600,"time"])
        self.assertEqual(p["net"],sim.cost(620000,1.1,20,3100))
        self.assertEqual(p["hold_btc"],sim.cost(620000,1.5,20,3100))
        self.assertEqual((p["audit"]["overlap"],p["audit"]["window_end"]),(1,1))
        self.assertEqual(p["trades"][0][-1],8_000_000+p["net"])

    def test_gap_stop(self):
        for price,limit in [(80.,.80),(94.,.85)]:
            x = Fixture()
            x.changes.update({(0,ll.WARM+2,0):price,(0,ll.WARM+2,2):70.})
            p = sample(x,[(ll.WARM,0)])
            self.assertEqual(p["trades"][0][4:7],["stop",620000,limit])
            self.assertEqual(p["net"],sim.cost(620000,limit,20,3100))

    def test_unpriced_is_never_a_win(self):
        x = Fixture()
        x.changes[0,ll.WARM+3,0] = 0
        p = sample(x,[(ll.WARM,0)])
        self.assertIsNotNone(p["unresolved"])
        self.assertIsNone(p["net"])
        self.assertEqual(p["wins"],0)
        s = report.describe([p])
        self.assertEqual((s["unresolved"],s["positive"],s["mean_net_usd"]),(1,0,None))
        x.changes[0,ll.WARM+1,0] = 0
        p = sample(x,[(ll.WARM,0)])
        self.assertEqual((p["audit"]["no_entry"],p["n"],p["net"]),(1,0,0))

    def test_warmup_and_outage(self):
        x = Fixture()
        x.changes[3,0,0] = 0
        x.changes[3,ll.WARM,0] = 0
        x.changes[2,ll.WARM,0] = 0
        gap = ll.coverage(x,"2020-02","2020-03")
        self.assertEqual((gap["covered"],gap["missing_warmup_hours"],gap["missing_test_hours"],
                          gap["asset_hours_missing"]),(False,1,1,3))

    def test_lag_and_missing_sentiment(self):
        audit = []
        x = Fixture()
        x.n = ll.WARM + 30
        date = tape.ts("2020-02")
        import unittest.mock as mock
        with mock.patch.object(ll.features,"feature",return_value=(.1,0.,-.1,*([0.] * 12))):
            grid = ll.signal_grid(x,{date-2*ll.DAY:25,date:50},audit)
        self.assertEqual([r["prior_score"] for r in audit],[None,None,None,None,50])
        self.assertTrue(all(choice is None for _,choice in grid[8,1]))
        self.assertEqual([i for _,i in grid[8,2]], [0,0,0,0,None])


def rows(name):
    with (OUT/name).open("r",encoding="ascii",newline="") as f:
        return list(csv.DictReader(f))


class Receipts(unittest.TestCase):
    def test_all_digests(self):
        summary = json.loads((OUT/"summary.json").read_bytes())
        self.assertFalse(summary["can_qualify"])
        self.assertEqual(summary["inputs"],digest(OUT/"receipt.json"))
        self.assertEqual(summary["reporter"],digest(HERE/"report.py"))
        receipt = json.loads((OUT/"receipt.json").read_bytes())
        self.assertEqual(receipt["code"],digest(HERE/"legacy.py"))
        for name,expected in {**summary["outputs"],**receipt["outputs"]}.items():
            self.assertEqual(digest(OUT/name),expected)

    def test_all_months(self):
        with (ll.ORIGIN/"History-coverage.csv").open("r",encoding="ascii") as f:
            original = list(csv.DictReader(f))
        self.assertEqual(rows("coverage.csv"),original[1:])
        complete = {r["month"] for r in original[1:] if r["covered"]=="True"}
        self.assertEqual((len(complete),sum(m<"2022-02" for m in complete)),(28,6))
        for name,count in (("monthly.jsonl",24),("lag2.jsonl",2)):
            with (OUT/name).open("rb") as f:
                observed = Counter()
                for line in f:
                    row = json.loads(line)
                    observed[row["start"]] += 1
                    self.assertIsNone(row["unresolved"])
                    self.assertEqual(row["net"]+row["exact_cost"],sum(row["gross_ledger"]))
                    self.assertEqual(row["n"],len(row["trades"]))
                    cash = 8_000_000
                    for trade in row["trades"]:
                        self.assertEqual(trade[2]-trade[0],3600)
                        self.assertGreaterEqual(trade[0],tape.ts(row["start"]))
                        self.assertLess(trade[3],tape.ts(row["end"]))
                        self.assertLessEqual(trade[5]+2*row["fee"],cash//10)
                        cash += trade[7]
                        self.assertEqual(cash,trade[8])
                    self.assertEqual(cash-8_000_000,row["net"])
                self.assertEqual(observed,Counter({m:count for m in complete}))

    def test_panel_matches_summary(self):
        panel = rows("panel.csv")
        self.assertEqual(len(panel),728)
        scores = rows("summary.csv")
        self.assertEqual(len(scores),26)
        for score in scores:
            matches = [v for v in panel if all(v[k]==score[k] for k in ("scenario","arm","lag"))]
            pnl = sorted(int(r["net_micro"]) for r in matches)
            self.assertEqual(len(pnl),28)
            self.assertEqual(sum(x>0 for x in pnl),int(score["positive"]))
            self.assertEqual(sum(int(r["closed"]) for r in matches),int(score["closed"]))
            self.assertAlmostEqual(sum(pnl)/28_000_000,float(score["mean_net_usd"]),places=8)
            self.assertAlmostEqual(sum(pnl[:-1])/27_000_000,float(score["mean_without_best_usd"]),places=8)
            self.assertAlmostEqual(sum(int(r["net_micro"])-int(r["btc_micro"]) for r in matches)/28_000_000,
                                   float(score["mean_vs_btc_usd"]),places=8)
            self.assertEqual(int(score["gross_win_trades"]),sum(int(r["gross_wins"]) for r in matches))
            self.assertEqual(int(score["net_win_trades"]),sum(int(r["net_wins"]) for r in matches))


if __name__ == "__main__":
    unittest.main()
