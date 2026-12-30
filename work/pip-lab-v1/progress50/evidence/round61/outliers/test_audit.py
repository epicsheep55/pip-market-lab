"""Independent exact-fraction attribution from the approved input tuple."""
from collections import defaultdict
from decimal import Decimal as D
from fractions import Fraction as F
import json
from pathlib import Path
from runpy import run_path
import unittest

HERE = Path(__file__).resolve().parent
audit = run_path(str(HERE/"audit.py"))


class MatchedPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = run_path(str(HERE.parent/"inputs.py"))["load"]()
        cls.output = audit["proof"](*cls.inputs)

    def test_fraction_groups_and_individual_maxima(self):
        sales,reviews,_,_ = self.inputs
        for label,count in (("full",4),("all_eight",8)):
            target = self.output[label]
            groups, maxima = defaultdict(list), {}
            for r in sales:
                if count==4 and r["window"]!="full":
                    continue
                path = tuple(r[k] for k in ("decision","symbol","entry","exit","reason"))
                case = "|".join(r[k] for k in ("window","feed","micro"))
                net = F(r["credit"])-F(r["debit"])
                groups[path].append(net)
                maxima[case] = max(net,maxima.get(case,net))
            eligible = {p:min(g) for p,g in groups.items() if len(g)==count}
            self.assertEqual(len(eligible),target["matched_paths"])
            self.assertEqual(sum(v>0 for v in eligible.values()),target["positive_in_all"])
            k = max(sorted(eligible),key=eligible.get)
            self.assertEqual(tuple(target["path"].values()),k)
            self.assertEqual(F(target["minimum_net"]),eligible[k])
            self.assertEqual(len(target["components"]),count)
            for c,item in target["components"].items():
                sale = sales[item["sale_index"]]
                review = reviews[item["review_index"]]
                self.assertEqual((sale["decision"],sale["symbol"]),k[:2])
                self.assertEqual((review["decision"],review["symbol"],review["status"]),(*k[:2],"bought"))
                self.assertEqual(F(item["net"]),F(sale["net"]))
                self.assertEqual(F(item["individual_max"]),maxima[c])
                self.assertEqual(item["is_maximum"],maxima[c]==F(item["net"]))

    def test_selected_paths(self):
        self.assertEqual(json.loads(json.dumps(self.output)),self.output)
        for case,n,pos,symbol,low in (("full",59,28,"ZEC","0.2266901464"),
                                      ("all_eight",11,3,"ETH","0.031322313869")):
            r = self.output[case]
            self.assertEqual((r["matched_paths"],r["positive_in_all"],r["path"]["symbol"],
                              r["minimum_net"]),(n,pos,symbol,low))
            self.assertFalse(any(x["is_maximum"] for x in r["components"].values()))

    def test_tied_minimum_prioritizes_time_then_symbol(self):
        paths = [("2","A","e","x","time"),("1","B","e","x","time"),("1","A","e","x","time")]
        records = {key:(D("1"),i,i) for i,key in enumerate(paths)}
        r = audit["_winner"]({("a",):records,("b",):records})
        self.assertEqual(tuple(r["path"].values()),paths[-1])

    def test_zero_or_negative_minimum_yields_no_positive_choice(self):
        path = ("1","A","e","x","time")
        for nonpositive in (0,-1):
            r = audit["_winner"]({("a",):{path:(D(2),0,0)},("b",):{path:(D(nonpositive),0,0)}})
            self.assertEqual(r["matched_paths"],1)
            self.assertEqual(r["positive_in_all"],0)
            self.assertIsNone(r["path"])

    def test_exit_reason_prevents_match(self):
        p = ("1","A","e","x","time")
        r = audit["_winner"]({("a",):{p:(D(2),0,0)},("b",):{(*p[:-1],"stop"):(D(1),0,0)}})
        self.assertEqual(r["matched_paths"],0)

    def test_bad_ledger_or_review_rejected(self):
        for index, field, wrong in ((0,"net","0"),(0,"symbol",""),(0,"reason","other"),
                                    (1,"decision","2026-08-01T12:00Z"),(2,"no_best","0"),
                                    (2,"unresolved","1"),(2,"sales","0")):
            args = list(self.inputs)
            args[index] = [dict(args[index][0],**{field:wrong})]+args[index][1:]
            with self.subTest(field=field),self.assertRaises(ValueError):
                audit["proof"](*args)


if __name__ == "__main__":
    unittest.main()
