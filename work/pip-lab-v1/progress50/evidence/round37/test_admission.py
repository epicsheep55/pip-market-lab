"""Reconcile exposed days, archived retries and an isolated synthetic reservation."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from datetime import date
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from admission import status, blocklist, rehearse, Rehearsal
from book import begin, reserve


def case(start="2099-01-02T00:00:00Z", end="2099-01-03T00:00:00Z",
         frozen="2099-01-01T00:00:00Z", name="control"):
    refs={key:sha256((name+key).encode()).hexdigest() for key in ("source","profile","rule","review")}
    return dict(refs,start=start,end=end,frozen=frozen)


class Boundaries(unittest.TestCase):
    def test_days_from_dates_and_gap(self):
        record = blocklist()
        total = record["outcome_days"]
        self.assertEqual(total, (date(2026,12,28)-date(2024,7,8)).days)
        self.assertEqual(876+514-487,total)
        self.assertEqual(record["input_days"], total+7)
        prior = [r for r in record["records"] if r["source"]=="binance" and r["role"]=="used"]
        self.assertTrue(any(r["start"] <= "2025-07-25" and r["end"] >= "2025-08-01" for r in prior))
        self.assertEqual(record["venues"]["kucoin"]["days"],514)

    def test_archive_and_intersecting_seconds(self):
        for a,b,why in (("2024-06-30T23:59:59Z","2024-07-01T00:00:01Z","known_calendar"),
                        ("2025-07-25T00:00:00Z","2025-08-01T00:00:00Z","known_calendar"),
                        ("2026-12-27T23:59:59Z","2026-12-28T01:00:00Z","known_calendar"),
                        ("2026-12-28T21:44:00Z","2026-12-28T21:45:00Z","incomplete_previous_attempt"),
                        ("2026-12-29T23:52:59Z","2026-12-29T23:53:01Z","separately_reserved")):
            result = rehearse(case(a,b,"2024-01-01T00:00:00Z"),[])
            self.assertEqual(result["reason"], why)
            self.assertEqual(result["next_prior"],[])
            self.assertFalse(result["available"])

    def test_past_gap_is_unknown_not_fresh(self):
        for period in blocklist()["reference"]+[dict(start="2026-12-28T06:00:00Z",end="2026-12-28T06:01:00Z")]:
            result = rehearse(case(**period,frozen="2026-01-01T00:00:00Z"),[])
            self.assertEqual(result["reason"],"preexisting_or_unknown_history")
            self.assertFalse(result["available"])

    def test_no_release_after_failure_or_timeout(self):
        old = status()
        ledger = Rehearsal()
        proposal = case()
        first = ledger.reserve(proposal)
        self.assertTrue(first["synthetic"] and first["available"])
        first["next_prior"].clear()
        proposal.clear()
        for key in ("timeout","withdrawn","renamed","missing_price","different_rule"):
            result = ledger.reserve(case(name=key))
            self.assertEqual(result["reason"],"interval_already_reserved")
            self.assertFalse(result["available"] or result["fresh_trades"] or result["live_authority"])
        self.assertEqual(status(),old)
        with self.assertRaises(TypeError):
            status(first)

    def test_no_backdated_reservation(self):
        prior = [case()]
        backup = deepcopy(prior)
        earlier = case(start="2099-01-04T00:00:00Z",end="2099-01-05T00:00:00Z",
                       frozen="2098-12-31T23:59:59Z",name="later")
        self.assertEqual(rehearse(earlier,prior)["reason"],"backdated_registration")
        self.assertEqual(prior,backup)

    def test_case_is_never_authentication(self):
        replay = case()
        claimed = rehearse(replay, [])
        self.assertTrue(claimed["synthetic"])
        self.assertFalse(rehearse(replay,claimed["next_prior"])["available"])
        self.assertTrue(rehearse(replay,[])["synthetic"])
        self.assertEqual(status()["retained_slots"],0)
        self.assertFalse(status()["eligible"])

    def test_corruption_stops_the_rehearsal(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parent,prefix="trial_") as root:
            folder = Path(root)
            before = begin(folder)
            head = reserve(folder,before,case())["head"]
            record = folder/"00000001.slot"
            original = record.read_bytes()
            record.write_bytes(original[:50])
            with self.assertRaises(ValueError):
                reserve(folder,head,case(name="retry"))
            self.assertEqual(record.read_bytes(),original[:50])

    def test_one_winner_under_simultaneous_reservations(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parent,prefix="trial_") as root:
            folder = Path(root)
            previous = begin(folder)
            def reserve_once(name):
                try:
                    return reserve(folder,previous,case(name=name))
                except (ValueError,OSError):
                    return None
            with ThreadPoolExecutor(2) as pool:
                attempts = list(pool.map(reserve_once,["one","two"]))
            accepted = [row for row in attempts if row and row["available"]]
            self.assertEqual(len(accepted),1)
            self.assertEqual(len(list(folder.iterdir())),2)
            self.assertFalse(reserve(folder,accepted[0]["head"],case(name="third"))["available"])

    def test_out_of_folder_refused(self):
        with self.assertRaises(ValueError):
            begin(Path(__file__).resolve().parent)


if __name__ == "__main__":
    unittest.main()
