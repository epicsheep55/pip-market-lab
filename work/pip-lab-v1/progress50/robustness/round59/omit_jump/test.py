import json
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(date, net, coin="SOL", hours=24):
    d = datetime.fromisoformat(date)
    stamp = lambda h: (d + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
    return dict(decision=stamp(0), entry=stamp(1), exit=stamp(1 + hours), symbol=coin,
                debit=".50", credit=str(D(".5")+D(net)), net=net, settled="ignored")


def check(rows, omit=()):
    key = ("daily", "kucoin", "0")
    kept = [r for i, r in enumerate(rows) if i not in omit]
    result = analyze({key: rows}, {key: dict(control=rows, skip=kept, blocked={})})
    return json.loads(json.dumps(result, allow_nan=False))["|".join(key)]


class Omissions(unittest.TestCase):
    def test_inherited_and_recomputed_winner(self):
        rows = [sale("2025-08-01", ".40"), sale("2025-11-30", ".30", "ZEC"),
                sale("2025-12-03", ".10", "ETH"), sale("2025-12-05", "-.05")]
        x = check(rows)["control"]["B"]
        self.assertEqual((x["best"], x["best_exit"], x["best_symbol"]),
                         (rows[1]["entry"], rows[1]["exit"], "ZEC"))
        self.assertTrue(x["best_inherited"] and x["less_positive"])
        self.assertEqual(D(x["less_sale"]), D(".05"))
        self.assertEqual((x["eligible_entry"], x["eligible_symbol"]), (rows[2]["entry"], "ETH"))
        self.assertEqual((D(x["eligible_net"]), D(x["eligible_best"]), D(x["eligible_less"])),
                         (D(".05"), D(".10"), D("-.05")))

    def test_one_global_winner_and_earliest_tie(self):
        rows = [sale("2025-12-05", ".20", "ZEC"), sale("2026-04-03", ".20", "ETH"),
                sale("2026-08-03", ".10")]
        data = check(rows, omit=(0,))
        x = data["control"]["T"]
        self.assertEqual((x["best_ties"], x["eligible_ties"], x["best_symbol"]), (2, 2, "ZEC"))
        self.assertEqual(D(x["less_sale"]), D(".30"))
        self.assertTrue(all(D(data["control"][p]["less_sale"]) == 0 for p in "BCD"))
        self.assertEqual(data["skip"]["T"]["best_symbol"], "ETH")
        self.assertEqual(D(data["skip"]["T"]["less_sale"]), D(".10"))

    def test_exact_exit_at_boundary(self):
        x = check([sale("2025-11-30", ".11", hours=23), sale("2026-03-31", ".12", hours=23),
                   sale("2026-07-31", ".13", hours=23)])["control"]
        self.assertTrue(x["B"]["best_inherited"])
        self.assertEqual((x["B"]["eligible_entry"], x["B"]["eligible_net"]), ("", "0"))
        self.assertEqual(D(x["C"]["eligible_best"]), D(".12"))
        self.assertEqual(D(x["D"]["eligible_best"]), D(".13"))
        self.assertEqual(D(x["T"]["eligible_less"]), D(".12"))

    def test_losing_carry_and_zero(self):
        x = check([sale("2025-11-30", "-.1"), sale("2025-12-02", ".1"),
                   sale("2025-12-04", ".1")])["skip"]["T"]
        self.assertEqual(x["less_sale"], "0")
        self.assertFalse(x["less_positive"])
        self.assertTrue(x["eligible_less_positive"])
        self.assertEqual(D(x["eligible_less"]), D(".1"))

    def test_no_winner_and_empty(self):
        x = check([sale("2025-12-02", "-.1"), sale("2025-12-07", "0")])["control"]
        self.assertEqual((x["B"]["best"], x["B"]["best_net"], x["B"]["best_ties"]), ("", "0", 0))
        self.assertEqual(D(x["B"]["less_sale"]), D("-.1"))
        self.assertEqual(x["C"]["eligible_less"], "0")

    def test_direct_single_omissions(self):
        for values in product(("-.10", "0", ".10"), repeat=4):
            rows = [sale(date, n) for date, n in zip(("2025-11-30","2025-12-05","2026-04-05","2026-08-05"), values)]
            x = check(rows)["skip"]["T"]
            for start, field in ((0, "less_sale"), (1, "eligible_less")):
                terms = list(map(D, values[start:]))
                expected = min(sum(terms[:i] + terms[i+1:]) for i in range(len(terms)+1))
                self.assertEqual(D(x[field]), expected)

    def test_malformed_or_altered(self):
        inherited = sale("2025-11-30", ".1")
        with self.assertRaises(ValueError):
            check([inherited], omit=(0,))
        for k, v in (("net", "0"), ("credit", "NaN"), ("exit", "2026-12-01T00:00Z")):
            with self.assertRaises(ValueError):
                check([dict(inherited, **{k: v})])


if __name__ == "__main__":
    unittest.main()
