"""Read-only synthetic tests for the normalized December 31 status rules."""
from copy import deepcopy
from pathlib import Path
import runpy
import sys
import unittest


if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.no_site
        and sys.flags.isolated and sys.dont_write_bytecode):
    raise SystemExit("Use Python 3.12 -B -I -S")

api = runpy.run_path(str(Path(__file__).with_name("progression.py")))
taiwan, us = api["taiwan"], api["us"]
BEFORE = "2026-12-30T22:10:00Z"
END = "2027-01-01T00:00:00Z"


def t(hms):
    return "2026-12-31T" + hms + "Z"


def tw(slot="early", prior=False, **kwargs):
    h = "08:00:" if slot == "early" else "15:36:"
    data = dict(slot=slot, requested=t(h+"00"), received=t(h+"01"), replayed=True,
                http_status=200, date="2026-12-30" if prior else "2026-12-31",
                server=t(h+"00"), rows=1100, supported=1090,
                basket=None if prior else 10, reference=None if prior else 1075)
    return dict(data, **kwargs)


def entry(**kwargs):
    data = dict(slot="opening", requested=t("15:00:00"), received=t("15:00:01"),
                replayed=True, sealed=t("15:03:05"), seal_id="a"*64,
                pair=["AAPL", "MSFT"], asks={
                    "AAPL": ["100", 100, 39], "MSFT": ["50", 3, 3],
                    "GOOGL": ["3999", 1, 0], "AMZN": None, "NVDA": ["9.7", 2, 2]})
    return dict(data, **kwargs)


def exit_row(**kwargs):
    data = dict(slot="later", requested=t("20:00:00"), received=t("20:00:01"),
                replayed=True, opening_id="a"*64, cost_bps=[0, 5, 20],
                bids={"AAPL": ["99", 39], "MSFT": ["53", 50], "NVDA": ["8", 2]})
    return dict(data, **kwargs)


class Progress(unittest.TestCase):
    def check(self, state, expected, **fields):
        self.assertEqual(state["status"], expected, state)
        self.assertIs(state["execution_allowed"], False)
        for key in ("qualifying_sales", "orders", "milestone_credit"):
            self.assertEqual(state[key], 0)
        for key, expected_value in fields.items():
            self.assertEqual(state[key], expected_value, state)
        if "locked" in state:
            priced, missing = set(state["priced"]), set(state["unpriced"])
            self.assertFalse(priced & missing)
            self.assertFalse((priced | missing) & set(state["no_entry"]))
            if expected != "pending":
                self.assertEqual(priced | missing, set(state["locked"]))
        else:
            self.assertEqual(state["verified_pairs"], 0)

    def test_initial(self):
        self.check(taiwan(BEFORE), "pending", target_files=0, basket=None, reference=None)
        self.check(us(BEFORE), "pending", observed_readings=0, unpriced=[])

    def test_strict_time(self):
        for bad in ("2026-12-31", "2026-12-31T15:00:00", t("15:00:00.0000000000"), 0):
            with self.assertRaises(ValueError):
                us(bad)
        self.check(taiwan(BEFORE, tw()), "failed")
        self.check(us(BEFORE, entry()), "failed")

    def test_tw_first_deadline(self):
        self.check(taiwan(t("08:29:59.999999999")), "pending")
        self.check(taiwan(t("08:30:00")), "failed", slots={"early":"missed", "late":"blocked"})
        self.check(taiwan(END, tw(requested=t("08:29:59"), received=t("08:29:59.999999"))), "observed")
        for row in (tw(requested=t("07:59:59.999999")), tw(requested=t("08:29:59"),received=t("08:30:00")),
                    tw(requested=t("08:00:02")), tw(replayed=1), tw(http_status=200.0),
                    tw(http_status=403), tw(supported=True), tw(rows=90), tw(supported=0),
                    tw(date="2026-12-29"), tw(server=t("06:29:59.999999")), {}, []):
            self.check(taiwan(END, row), "failed", target_files=0)

    def test_tw_elapsed_and_source_clock(self):
        self.check(taiwan(END, tw(received=t("08:00:26"))), "observed")
        self.check(taiwan(END, tw(server=t("08:01:01"))), "observed")
        for row in (tw(received=t("08:00:26.000001")), tw(received=t("08:00:01.0000001")),
                    tw(server=t("08:01:01.000001")), tw(server=t("08:00:00.0000001"))):
            self.check(taiwan(END, row), "failed", target_files=0)
        for server in ("bad", "2026-12-29T15:59:59.999999Z", t("08:01:01.000001")):
            self.check(taiwan(END, tw(prior=True,server=server), tw("late")), "failed", target_files=0)
        self.check(taiwan(END, tw(prior=True, server="2026-12-29T16:00:00Z"), tw("late")), "observed")

    def test_tw_conditional(self):
        first = tw(prior=True)
        self.check(taiwan(t("15:51:59.999999999"), first), "pending", target_files=0,
                   basket=None, slots={"early":"prior_day_only", "late":"pending"})
        self.check(taiwan(t("15:52:00"), first), "failed", target_files=0,
                   slots={"early":"prior_day_only", "late":"missed"})
        self.check(taiwan(END, first, tw("late", prior=True)), "failed", target_files=0)
        self.check(taiwan(END, first, tw("late", requested=t("15:51:59"),received=t("15:52:00"))), "failed")
        self.check(taiwan(END, first, tw("late", requested=t("15:35:59.999999"))), "failed")
        self.check(taiwan(END, first, tw("late", requested=t("15:51:59"),received=t("15:51:59.999999"))),
                   "observed", target_files=1, basket=10, reference=1075)

    def test_tw_no_backfill(self):
        for first in (None, tw(prior=True, replayed=False), tw(prior=True, supported=0),
                      tw(prior=True, basket=0), tw(prior=True, http_status=503)):
            self.check(taiwan(END, first, tw("late")), "failed", target_files=0)
        self.check(taiwan(END, tw(), tw("late")), "failed", target_files=1,
                   slots={"early":"observed", "late":"rejected"})

    def test_tw_coverage(self):
        self.check(taiwan(END, tw(server=t("06:30:00"))), "observed", comparison_complete=True)
        self.check(taiwan(END, tw(server=None)), "observed", comparison_complete=True)
        for b, r in ((9,1075), (11,1075), (10,9), (-1,10), (False,0), (10,1076)):
            self.check(taiwan(END, tw(basket=b, reference=r)), "failed")
        self.check(taiwan(END, tw(reference=1074)), "unpriced", target_files=1,
                   basket_complete=True, comparison_complete=False)
        self.check(taiwan(END, tw(basket=9, reference=1074)), "unpriced",
                   target_files=1, basket_complete=False)

    def test_us_opening(self):
        self.check(us(t("15:02:59.999999999")), "pending")
        self.check(us(t("15:03:00")), "failed", unpriced=[])
        self.check(us(END, None, exit_row()), "failed")
        for opening in (entry(requested=t("14:59:59.999999999")),
                        entry(requested=t("15:02:59"),received=t("15:03:00")),
                        entry(sealed=t("20:00:00")), entry(sealed=t("15:00:00")), entry(replayed=1),
                        entry(pair=["GOOG","GOOGL"]), entry(pair=["AAPL","SPY"]), entry(asks={}),
                        entry(orders=0), entry(seal_id="x"), {}):
            self.check(us(END, opening, exit_row()), "failed", observed_readings=0, unpriced=[])

    def test_us_original_sizing(self):
        for bad in (["100",100,40], ["100",100,38], ["100",True,1], ["100",2,True],
                    ["0",5,0], ["NaN",0,0], [100.0,100,39], None):
            opening = entry()
            opening["asks"]["AAPL"] = bad
            self.check(us(END, opening), "failed", unpriced=[])

    def test_us_source_bounds(self):
        for bad in (["100", 1_000_000_001, 39], ["10000001", 9, 0],
                    ["0.0000001", 9, 9], ["1.00000000000", 9, 9]):
            opening = entry()
            opening["asks"]["AAPL"] = bad
            self.check(us(END, opening), "failed", observed_readings=0)
        for bad in (["102", 0], ["102", 1_000_000_001], ["10000001", 39]):
            self.check(us(END, entry(), exit_row(bids={"AAPL":bad})), "unpriced", observed_readings=1)
        self.check(us(END, entry(received=t("15:01:00.000000001"))), "failed")
        self.check(us(END, entry(received=t("15:01:00")), exit_row()), "observed")

    def test_us_asymmetric_price_endpoints(self):
        opening, later = entry(), exit_row()
        opening["asks"]["AAPL"] = ["0.000001",39,39]
        self.check(us(END, opening, later), "failed", observed_readings=0)
        opening["asks"]["AAPL"] = ["0.0000010001",39,39]
        later["bids"]["AAPL"] = ["10000000",39]
        self.check(us(END, opening, later), "unpriced", observed_readings=1)
        for bid in ("9999999.99", "0.000001"):
            later["bids"]["AAPL"] = [bid,39]
            self.check(us(END, opening, later), "observed", observed_readings=2)
        opening["asks"]["GOOGL"] = ["10000000",39,0]
        self.check(us(END, opening, later), "observed", observed_readings=2)

    def test_no_entry(self):
        opening = entry(pair=None, asks={"AAPL":None, "AMZN":None, "GOOGL":["3999",1,0], "NVDA":None})
        self.check(us(END, opening), "observed", observed_readings=1, locked=[], unpriced=[],
                   slots={"opening":"observed", "later":"skipped"})
        self.check(us(END, opening, exit_row()), "failed", observed_readings=1, unpriced=[])

    def test_pending_and_expired(self):
        self.check(us(t("20:02:59.999999999"), entry()), "pending", unpriced=[], observed_readings=1)
        self.check(us(t("20:03:00"), entry()), "unpriced", unpriced=["AAPL","MSFT","NVDA"],
                   no_entry=["AMZN","GOOGL"], observed_readings=1)

    def test_us_partial(self):
        self.check(us(END, entry(), exit_row(bids={"AAPL":["102",38], "MSFT":["55",3]})),
                   "unpriced", priced=["MSFT"], unpriced=["AAPL","NVDA"], fixed_priced=0,
                   pair_priced=False, observed_readings=2)
        self.check(us(END, entry(), exit_row(bids={"AAPL":["102",39], "MSFT":["55",3]})),
                   "unpriced", priced=["AAPL","MSFT"], unpriced=["NVDA"], pair_priced=True)

    def test_us_no_news(self):
        opening = entry(pair=None)
        del opening["asks"]["MSFT"]
        later = exit_row()
        del later["bids"]["MSFT"]
        self.check(us(END, opening, later), "observed", news_pair=False, pair_priced=False, fixed_priced=2)

    def test_us_no_substitution(self):
        for later in (exit_row(requested=t("20:02:59"),received=t("20:03:00")),
                      exit_row(requested=t("19:59:59.999999999")),
                      exit_row(opening_id="b"*64), exit_row(cost_bps=[0,5]), exit_row(replayed=False),
                      exit_row(bids={"AAPL":["5", True]}), exit_row(bids={"AMD":["2",99]}),
                      exit_row(bids={"AMZN":["30",99]}), exit_row(cost_bps=[False,5,20]), {}):
            self.check(us(END, entry(), later), "unpriced", priced=[], observed_readings=1,
                       unpriced=["AAPL","MSFT","NVDA"])

    def test_us_receipt_edges_and_overlap(self):
        for start, stop in (("15:00:00", "20:02:59.999999999"), ("15:02:59.999999999", "20:00:00")):
            opening = entry(requested=t(start[:8]), received=t(start))
            later = exit_row(requested=t(stop[:8]), received=t(stop))
            original = deepcopy((opening, later))
            self.check(us(END, opening, later), "observed", observed_readings=2,
                       priced=["AAPL","MSFT","NVDA"], pair_priced=True, fixed_priced=2)
            self.assertEqual((opening, later), original)


if __name__ == "__main__":
    unittest.main()
