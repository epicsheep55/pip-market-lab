"""Static tests of the approved HTML and its approved supporting summaries."""
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest

m = run_path(str(Path(__file__).with_name("audit.py")))


class Timeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        payload = (m["ROOT"] / "outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(payload).hexdigest() != m["PAGE"]:
            raise ValueError("Wrong page")
        cls.html = payload.decode("utf-8")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=", 1)[1])[0]
        cls.result = m["proof"](cls.model, cls.html)

    def test_reviewed_sources_only(self):
        base = m["BASE"] + "steps/"
        allowed = json.loads((m["ROOT"] / (base+"Proof-1f6c84e55ab7.json")).read_bytes())["source"]
        for name, pin in m["SOURCES"].items():
            if name != base+"QA-1f6c84e55ab7-installed.json":
                self.assertEqual(pin, allowed[name])
        with self.assertRaises(ValueError):
            m["_source"]("unlisted")

    def test_count_distinct_dates(self):
        table = self.result["calendar"]
        self.assertEqual(table["binance"] + table["kucoin"] - table["full"], table["outcome_dates"])
        self.assertEqual((date(2026, 12, 28) - date(2024, 7, 8)).days, 903)
        self.assertEqual(table["outcome_dates"], 903)
        self.assertEqual(self.result["numerical_issues"], [])

    def test_restart_contains_no_unseen_days(self):
        first = date(2025, 8, 1)
        reset = date(2026, 8, 1)
        end = date(2026, 12, 1)
        table = self.result["calendar"]
        self.assertEqual(first + timedelta(days=table["full"]), end)
        self.assertEqual(reset + timedelta(days=table["restart"]), end)
        self.assertEqual((table["full"], table["restart"], table["additional_days"]), (487, 122, 0))

    def test_snapshot_and_watch_dates(self):
        self.assertEqual(self.result["sample_utc"], "2026-12-29 23:23–23:53, end excluded")
        self.assertIn("30 Dec 2026 UTC", self.model["asof"])
        self.assertTrue(self.result["static_only"])
        self.assertEqual((self.model["steps"][0]["gone"], self.model["steps"][3]["gone"]), (1, 0))

    def test_wording_suggestions(self):
        notes = " ".join(self.result["issues"])
        for text in ("90 seconds", "12 seconds", "60 seconds", "unexpired", "today"):
            self.assertIn(text, notes)
        self.assertEqual(json.loads(json.dumps(self.result, allow_nan=False)), self.result)

    def test_no_unreviewed_page_or_model(self):
        with self.assertRaises(ValueError):
            m["proof"](self.model, self.html.replace("487 days", "488 days"))
        for section, key, value in (("0", "full", 486), ("daily", "restart", 123)):
            changed = deepcopy(self.model)
            changed["history"][section][key]["days"] = value
            with self.assertRaises(ValueError):
                m["proof"](changed, self.html)


if __name__ == "__main__":
    unittest.main()
