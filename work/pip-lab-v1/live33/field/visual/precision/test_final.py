"""Test the real report and in-memory alterations without changing any published file."""
from pathlib import Path
import runpy
import unittest


ROOT=Path(__file__).resolve().parent
check=runpy.run_path(str(ROOT/"final.py"))["check"]
page=(ROOT.parent/"PriceChecks.html").read_text(encoding="utf-8")


class ReleaseReport(unittest.TestCase):
    def mutate(self, before, after):
        self.assertIn(before,page)
        self.assertRaises(ValueError,check,page.replace(before,after,1))

    def test_actual_report(self):
        self.assertTrue(check(page))

    def test_first_included_exactly_once(self):
        self.mutate('data-cycle="17749">17749','data-cycle="17738">17738')
        self.mutate('data-cycle="17743">17743','data-cycle="17743">17744')
        self.mutate("The first cycle is included once","The first cycle is included twice")
        self.mutate(">Partial</span>",">Skipped</span>")

    def test_clock_and_denominators(self):
        for before,after in (("03:11:53.069","03:11:53.070"),("03:11:53.310","03:11:53.309"),
                             ('data-window="pass">0/12','data-window="pass">0/11'),
                             ('data-window="later">0/11','data-window="later">0/12'),
                             ('data-window="workers">12/12','data-window="workers">12/11'),
                             ('data-window="reports">30/31','data-window="reports">31/31'),
                             ('data-window="checked">9/31','data-window="checked">9/30')):
            self.mutate(before,after)

    def test_scope_and_reason(self):
        for before,after in (("<dt>Entries</dt>","<dt>Vetoed</dt>"),
                             ('data-window="entered"','data-window="vetoed"'),
                             ("372 votes","372 approvals"),("21 candidates for safety","22 candidates for safety"),
                             ("All 9 checks","All 8 checks"),("the recency check failed","the data was too old"),
                             ("307 timeout reviews","308 timeout reviews"),("No labels carried over","Labels carried over")):
            self.mutate(before,after)


if __name__=="__main__":
    unittest.main()
