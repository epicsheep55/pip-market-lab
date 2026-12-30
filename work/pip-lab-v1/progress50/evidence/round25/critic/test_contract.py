"""Synthetic black-box tests using only public inputs and fixture builders."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from runpy import run_path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import engine
from fees.proof import examples
from fixtures import case
from probes import pin


def restarted():
    old, new = case(), case(2)
    archive = dict(rule=old["rule"], rows=old["rows"])
    archive["digest"] = pin(archive)
    new["history"] = [archive]
    rule = new["rule"]
    rule.update(frozen="2026-01-02T02:00:00Z", start="2026-01-03T00:00:00Z", entry="new signal")
    rule["hash"] = pin({k:v for k,v in rule.items() if k != "hash"})
    row = new["rows"][1]
    row.update(rule=rule["hash"], before=8000000, after_entry=7500000, after=7995000)
    new["rows"] = [row]
    new["receipts"] = examples(row)
    return new


def single_gain(winner, other_gain):
    data = case(100)
    balance = 8000000
    data["receipts"] = {}
    for index, row in enumerate(data["rows"]):
        row["before"] = balance
        row["after_entry"] = balance - 500000
        balance += 10000 - 99 * other_gain if index == winner else other_gain
        row["after"] = balance
        data["receipts"].update(examples(row))
    for review in data["reviews"]:
        review["digest"] = pin(data["rows"][:review["mark"]])
    assert balance == 8010000
    return data


class ContractTests(unittest.TestCase):
    def test_contract(self):
        output = StringIO()
        with redirect_stdout(output):
            tested = run_path(str(HERE / "check.py"))
        self.assertEqual(sum(tested["results"].values()), 85, output.getvalue())
        self.assertFalse(tested["failures"], output.getvalue())

    def test_restarted(self):
        sample = restarted()
        result = engine.exercise(sample)
        self.assertTrue(result["synthetic"])
        self.assertFalse(result["live_authority"])
        self.assertEqual(result["verified_trades"], 0)
        self.assertEqual(result["record"]["completed"], 1)
        self.assertEqual(result["steps"][3]["gone"], 1)
        self.assertEqual(result["record"]["cash"], 7995000)
        self.assertEqual(len(result["archived"]), 1)
        for field in ("id", "signal_ref", "entry_ref", "exit_ref"):
            changed = deepcopy(sample)
            row = changed["rows"][0]
            row[field] = changed["history"][0]["rows"][0][field]
            changed["receipts"] = examples(row)
            with self.subTest(field=field), self.assertRaises(ValueError):
                engine.exercise(changed)

    def test_missing_prefix(self):
        for i in range(4):
            data = case(100)
            data["reviews"][i]["digest"] = pin("unrelated evidence")
            out = engine.exercise(data)
            with self.subTest(checkpoint=data["reviews"][i]["mark"]):
                self.assertFalse(out["record"]["marks"][i]["reviewed"])
                self.assertEqual(out["steps"][3]["state"], "blocked")
                self.assertEqual(out["steps"][4]["state"], "waiting")
                self.assertFalse(out["live_authority"])
                self.assertEqual(out["verified_trades"], 0)

    def test_unsupported_failure_reports(self):
        for data, index in ((case(100), 0), (case(100), 5), (case(100, False), 1), (case(1), 1)):
            with self.subTest(index=index, count=len(data["rows"])), self.assertRaises(ValueError):
                engine.rollback(data, index)

    def test_one_gain_is_insufficient(self):
        for winner, other in ((99, -5000), (0, -5000), (49, 0)):
            data = single_gain(winner, other)
            control = engine.exercise(data)
            self.assertEqual(control["record"]["cash"], 8010000)
            self.assertEqual(control["steps"][4]["gone"], 0)
            self.assertTrue(control["synthetic"])
            self.assertEqual(control["verified_trades"], 0)
            self.assertFalse(control["live_authority"])
            best = max(r["after"] - r["before"] for r in data["rows"])
            self.assertLessEqual(control["record"]["cash"] - best, 8000000)
            # One profitable sale means only its asset can be a positive contributor.
            self.assertEqual(sum(r["after"] > r["before"] for r in data["rows"]), 1)
            for flags in ([False, False, True, False], [False, False, False, True], [True] * 4):
                data["challenges"] = flags
                with self.subTest(winner=winner, other=other, flags=flags), self.assertRaises(ValueError):
                    engine.exercise(data)


if __name__ == "__main__":
    unittest.main()
