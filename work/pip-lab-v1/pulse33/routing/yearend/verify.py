"""PIP-608 synthetic challenges. No operator implementation or observations used."""
import copy
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import runpy
import unittest


HERE = Path(__file__).resolve().parent
MODULE = runpy.run_path(str(HERE/"identity.py"))
choose = MODULE["choose"]
UNIVERSE = set("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
CUT = "2026-12-31T09:00:00Z"
OLD = "2026-12-31T08:59:59.999999999Z"
NOW = "2026-12-31T15:01:00.000000003Z"
MINUS_ONE = "2026-12-31T15:01:00.000000002Z"
PLUS_ONE = "2026-12-31T15:01:00.000000004Z"


def tag(*names, key=1, created=CUT, updated=None, source="fiscal.ai"):
    return {"id": key, "created_at": created, "updated_at": updated or created,
            "symbols": list(names), "source": source}


def page(*rows):
    return {"news":list(rows), "more":False}


def price(bid="100", ask="100.01", at=NOW):
    return {"bid":bid, "ask":ask, "source_utc":at}


def quoted(*symbols):
    return {s: price() for s in symbols}


class Synthetic(unittest.TestCase):
    def test_frozen_sources(self):
        pinned = json.loads((HERE/"Seal.json").read_text(encoding="utf-8"))
        paths = {"identity.py": HERE/"identity.py", "verify.py": HERE/"verify.py",
                 "yearend/Plan.md": HERE.parents[1]/"operator/yearend/Plan.md",
                 "forward/Plan.md": HERE.parents[1]/"operator/paper/forward/Plan.md",
                 "forward/Terms.md": HERE.parents[1]/"operator/paper/forward/Terms.md"}
        self.assertEqual({k:sha256(p.read_bytes()).hexdigest() for k,p in paths.items()},
                         pinned["sha256"])

    def test_no_substitute(self):
        for items in ([], ["AAPL"], ["NVDA"], ["SPY", "AAPL"], ["VNQ", "TEVA", "AAPL"]):
            self.assertIsNone(choose(page(tag("AAPL")), quoted(*items), NOW, UNIVERSE))
        self.assertIsNone(choose(page(), quoted("MSFT","NVDA"), NOW, UNIVERSE))
        # Every quoted core issuer was tagged. No runner-up or fixed-panel fallback.
        self.assertIsNone(choose(page(tag("AAPL", created=NOW), tag("NVDA", key=2)),
                                 quoted("AAPL","NVDA"), NOW, UNIVERSE))

    def test_class_collision_and_named_class(self):
        event = page(tag("GOOG"))
        self.assertIsNone(choose(event, quoted("GOOGL","MSFT"), NOW, UNIVERSE))
        self.assertIsNone(choose(event, quoted("GOOG","GOOGL"), NOW, UNIVERSE))
        self.assertEqual(choose(event, quoted("GOOG","GOOGL","MSFT"), NOW, UNIVERSE),
                         ("GOOG", "MSFT"))
        named = page(tag("GOOGL","GOOG"))
        quotes = quoted("GOOG","GOOGL","MSFT") | {"GOOG":price(ask="100.03")}
        self.assertEqual(choose(named, quotes, NOW, UNIVERSE), ("GOOGL","MSFT"))

    def test_revisions_no_promotion_and_no_contaminated_control(self):
        old = tag("GOOG")
        new = tag("AAPL", updated=NOW)
        multi = tag("NVDA", "TSLA", key=2, created=MINUS_ONE)
        quotes = quoted("GOOGL","AAPL","NVDA","TSEM")
        for items in permutations([old,new,multi]):
            self.assertEqual(choose(page(*items), quotes, NOW, UNIVERSE), ("AAPL","TSEM"))
        # Revision becomes multi-issuer. Earlier eligible version cannot be reused.
        revised = page(tag("AAPL"), tag("AAPL","NVDA",updated=NOW))
        self.assertIsNone(choose(revised, quotes, NOW, UNIVERSE))
        self.assertIsNone(choose(page(tag("AAPL","TSLA")), quotes, NOW, UNIVERSE))

    def test_old_revised_identity_is_a_control_exclusion_only(self):
        old = tag("GOOG", key=2, created=OLD, updated=CUT)
        prices = quoted("AAPL","GOOGL","GOOG","TSEM")
        self.assertIsNone(choose(page(old), prices, NOW, UNIVERSE))
        self.assertEqual(choose(page(tag("AAPL"),old), prices, NOW, UNIVERSE), ("AAPL","TSEM"))
        self.assertEqual(choose(page(tag("AAPL"),tag("GOOG",key=2,created=OLD)),
                                prices, NOW, UNIVERSE), ("AAPL","GOOG"))

    def test_nanoseconds_and_distinct_receipts(self):
        revision = page(tag("AAPL", updated=NOW))
        for at, answer in [(MINUS_ONE,None), (NOW,("AAPL","NVDA")), (PLUS_ONE,("AAPL","NVDA"))]:
            quotes = {"AAPL":price(at=at),"NVDA":price()}
            self.assertEqual(choose(revision, quotes, NOW, UNIVERSE), answer)
        self.assertIsNone(choose(page(tag("AAPL",updated=PLUS_ONE)),quoted("AAPL","NVDA"),
                                 NOW, UNIVERSE))
        self.assertIsNone(choose(page(tag("AAPL",created=CUT,updated=OLD)),quoted("AAPL","NVDA"),
                                 NOW, UNIVERSE))

    def test_publication_order_beats_later_revision(self):
        first = tag("AAPL", updated=NOW)
        second = tag("NVDA", key=2, created="2026-12-31T09:00:00.000000001Z",source="benzinga")
        quotes = quoted("AAPL","NVDA","MSFT") | {"NVDA":price(ask="100.04")}
        self.assertEqual(choose(page(first,second), quotes, NOW, UNIVERSE), ("NVDA","MSFT"))

    def test_half_open_news_receipt_and_malformed_time(self):
        for t in ("2026-12-31T14:59:59.999999999Z","2026-12-31T15:03:00Z",
                  "2026-12-31T15:00:00.0000000000Z","2026-12-30T15:00:00Z"):
            self.assertIsNone(choose(page(tag("AAPL")), quoted("AAPL","NVDA"), t, UNIVERSE))
        for t in ("2026-12-31T15:00:00Z","2026-12-31T15:02:59.999999999Z"):
            quotes = {"AAPL":price(at=t),"NVDA":price(at=t)}
            self.assertEqual(choose(page(tag("AAPL")),quotes,t,UNIVERSE), ("AAPL","NVDA"))

    def test_incomplete_or_conflicted_page_blocks_both(self):
        base = tag("AAPL")
        prices = quoted("AAPL","NVDA","TSEM")
        invalid = [{"news":[base]}, {"news":[base],"more":True}, {"news":[base],"more":0},
                   page(*([base]*50)), page(base,tag("GOOG",source="unknown",key=2)),
                   page(base,tag("AAPL",source="benzinga")),
                   page(base,tag("AAPL",created=MINUS_ONE)),
                   page(base,tag("GOOG"),tag("AAPL",updated=NOW)),
                   page(base,tag("AAPL",key=True)), page(base,tag(" NVDA",key=2))]
        for item in invalid:
            self.assertIsNone(choose(item, prices, NOW, UNIVERSE))
        self.assertEqual(choose(page(*([base]*49)), prices, NOW, UNIVERSE), ("AAPL","NVDA"))

    def test_exact_rational_spreads_and_tiebreaks(self):
        events = page(tag("AAPL"), tag("NVDA",key=2))
        q = quoted("NVDA","AAPL","TSEM","MSFT")
        self.assertEqual(choose(events,q,NOW,UNIVERSE), ("AAPL","MSFT"))
        # Float conversion would collapse the one-unit difference in the last place.
        q = {"AAPL":price("1000000","1000001.0000000001"), "NVDA":price("1000000","1000001"),
             "MSFT":price("1000000","1000001.0000000001"), "TSEM":price("1000000","1000001")}
        self.assertEqual(choose(events,q,NOW,UNIVERSE), ("NVDA","TSEM"))
        # Equal relative gaps at a different price level beat equal dollar gaps.
        q = {"AAPL":price(), "NVDA":price("200","200.02"),"MSFT":price("200","200.01")}
        self.assertEqual(choose(page(tag("AAPL")),q,NOW,UNIVERSE), ("AAPL","NVDA"))

    def test_impossible_quotes_and_wrong_panel(self):
        valid = quoted("AAPL","NVDA")
        for bad in (price(at="2026-12-31T15:03:00Z"), price(at="2026-12-31T15:00:55Z"),
                    price(ask="99"),price(bid="0"),price(ask="100.5"),price(ask="1e2")):
            self.assertIsNone(choose(page(tag("AAPL")), valid | {"AAPL":bad}, NOW, UNIVERSE))
        self.assertIsNone(choose(page(tag("AAPL")),valid,NOW,UNIVERSE-{"RAVE"}|{"SPY"}))

    def test_no_mutation_or_dependence_on_prior_call(self):
        args = (page(tag("AAPL")), quoted("AAPL","NVDA"), NOW, UNIVERSE.copy())
        frozen = copy.deepcopy(args)
        self.assertEqual(choose(*args), ("AAPL","NVDA"))
        self.assertIsNone(choose(page(),{},NOW,UNIVERSE))
        self.assertEqual(choose(*args), ("AAPL","NVDA"))
        self.assertEqual(args, frozen)


if __name__ == "__main__":
    unittest.main(verbosity=2)
