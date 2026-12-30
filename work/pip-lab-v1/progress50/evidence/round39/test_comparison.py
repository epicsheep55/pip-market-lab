"""Independent release-level checks on case matching and denominators."""
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from unittest.mock import patch
import json
import unittest

HERE = Path(__file__).resolve().parent
M = run_path(str(HERE/"comparison.py"))
ASSESS = M["assess"]
ROWS = M["_rows"]
COUNTS = M["counts"]


class Comparison(unittest.TestCase):
    def test_complete_periods(self):
        values, benchmarks = ASSESS()
        self.assertEqual(set(values),{"25","27","29","31","35","37"})
        self.assertEqual(len(benchmarks),8)
        for windows in values.values():
            self.assertEqual(set(windows),{"full","restart"})
            for cases in windows.values():
                self.assertEqual(tuple(cases),M["KEYS"])
                self.assertTrue(all(type(n) is int and 0 <= n <= (2 if k=="extra" else 4)
                                    for k,n in cases.items()))
                self.assertTrue(0 <= cases["cash"]-cases["extra"] <= 2)
                self.assertLessEqual(max(cases["no_best"],cases["no_asset"]),cases["cash"])

    def test_exact_amount_above_display_tie(self):
        rows = [r for r in ROWS(35) if r["window"]=="restart"]
        row, = [r for r in rows if r["feed"]=="binance" and r["micro"]=="0"]
        actual, baseline = Decimal(row["cash"]), Decimal(row["control"])
        self.assertEqual(actual-baseline,Decimal("0.002183270621"))
        self.assertEqual(round(actual,2),round(baseline,2))
        self.assertEqual(COUNTS(rows)["control"],1)
        self.assertEqual(COUNTS(rows)["cash"],0)

    def test_control_swap_fails(self):
        def swapped(n):
            rows = ROWS(n)
            if n == 31:
                rows[0]["control"] = rows[1]["control"]
            return rows
        with patch.dict(ASSESS.__globals__,{"_rows":swapped}):
            with self.assertRaises(ValueError):
                ASSESS()

    def test_cannot_pool_windows(self):
        rows = ROWS(27)
        self.assertEqual({r["window"] for r in rows[:4]},{"full","restart"})
        with self.assertRaises(ValueError):
            COUNTS(rows[:4])
        with self.assertRaises(ValueError):
            COUNTS(rows)

    def test_no_ambient_decimal_rounding(self):
        reference = ASSESS()
        with localcontext() as context:
            context.prec=3
            self.assertEqual(ASSESS(),reference)

    def test_frozen_result(self):
        result, _ = ASSESS()
        buf = (json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
        self.assertEqual(sha256(buf).hexdigest(),"3f029535e3c3e99138835f498c26ff2620c9cc02b6dbf2d31ed9cfcbeeb4f770")
        mutated = deepcopy(result)
        mutated["35"]["restart"]["control"] = 0
        self.assertNotEqual(ASSESS()[0],mutated)


if __name__=="__main__":
    unittest.main()
