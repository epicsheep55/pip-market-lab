from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import csv
import hashlib
import json
import sys
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def sample(window="restart", exit_offset=73, reason="time"):
    start = audit.STARTS[window]
    reviews = [dict(decision=audit.stamp(start + i * 6 * audit.H), symbol="", status="blank")
               for i in range((audit.END - start) // (6 * audit.H))]
    reviews[0].update(symbol="A", status="bought")
    if exit_offset >= 6:
        reviews[1].update(symbol="B", status="busy")
    reviews[-1].update(symbol="C", status="late")
    sale = dict(decision=audit.stamp(start), symbol="A", entry=audit.stamp(start + audit.H),
                exit=audit.stamp(start + exit_offset * audit.H), reason=reason, debit="0.6",
                credit="0.5", net="-0.1", settled="7.9")
    return dict(reviews=reviews, sales=[sale], cash="7.9")


class Timing(unittest.TestCase):
    def test_all_16_cases(self):
        cases = {k: sample(k[0]) for k in audit.KEYS}
        # The first fixture changes the nomination at the restart boundary.
        # Retain it as a negative test before aligning the two histories.
        with self.assertRaisesRegex(ValueError, "Signal changed"):
            audit.analyze(cases)
        for (window, signal, execution, fee), case in cases.items():
            if window == "full":
                tail = cases["restart", signal, execution, fee]["reviews"]
                case["reviews"][-len(tail)].update(symbol="A", status="close")
                case["reviews"][-len(tail)+1].update(symbol="B", status="open")
        result = json.loads(json.dumps(audit.analyze(cases)))
        self.assertEqual(len(result), 16)
        for r in result.values():
            self.assertEqual((r["busy"], r["late"], r["stops"], r["time"],
                              r["holding_hours"], r["overlap"]), (1, 1, 0, 1, 72, 0))

    def test_stop_at_either_limit(self):
        for offset in (1, 72):
            r = audit.audit("restart", sample(exit_offset=offset, reason="stop"))
            self.assertEqual((r["holding_hours"], r["entry_stops"], r["last_bar_stops"]),
                             (offset, int(offset == 1), int(offset == 72)))

    def test_expiry_before_low(self):
        for d, why in ((73, "stop"), (72, "time"), (74, "time"), (0, "stop")):
            with self.subTest(offset=d, reason=why), self.assertRaises(ValueError):
                audit.audit("restart", sample(exit_offset=d, reason=why))

    def test_sale_hour_blocked(self):
        c = sample(exit_offset=6, reason="stop")
        c["reviews"][2].update(symbol="B", status="open")
        self.assertEqual(audit.audit("restart", c)["busy"], 1)
        c["reviews"][1]["status"] = "bought"
        with self.assertRaises(ValueError):
            audit.audit("restart", c)

    def test_blank_occupied_late_priority(self):
        d = audit.END - 72 * audit.H
        self.assertEqual(audit.review_status("", d, d), "blank")
        self.assertEqual(audit.review_status("A", d, d), "busy")
        self.assertEqual(audit.review_status("A", d, None), "late")
        self.assertIsNone(audit.review_status("A", d - 6 * audit.H, None))

    def test_unpaid_sale_and_missing_review(self):
        for key in ("reviews", "sales"):
            c = sample()
            c[key].pop()
            with self.assertRaises(ValueError):
                audit.audit("restart", c)

    def test_no_control_substitution(self):
        cases = {k: sample(k[0]) for k in audit.KEYS}
        cases["full", "kucoin", "binance", "200"]["reviews"][1]["symbol"] = "X"
        with self.assertRaisesRegex(ValueError, "Signal changed"):
            audit.analyze(cases)

    def test_terminal_cash(self):
        with self.assertRaises(ValueError):
            audit.audit("restart", dict(sample(), cash="8"))


def controls():
    path = Path(__file__).resolve().parents[3] / "ideas" / "round59"
    receipt = (path / "Agreement.json").read_bytes()
    if hashlib.sha256(receipt).hexdigest() != "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb":
        raise ValueError("Control receipt differs")
    files = json.loads(receipt)["files"]
    cases = {}
    for filename in ("Accounts.csv", "Reviews.csv", "Sales.csv"):
        src = path / filename
        if hashlib.sha256(src.read_bytes()).hexdigest() != files[filename]:
            raise ValueError("Changed control input")
        with src.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                k = r["window"], r["feed"], r["micro"]
                if filename == "Accounts.csv":
                    if r["problem"] or int(r["missing"]) or int(r["unresolved"]):
                        raise ValueError("Incomplete control history")
                    cases[k] = dict(reviews=[], sales=[], cash=r["cash"])
                else:
                    cases[k][filename[:-4].lower()].append(r)
    if len(cases) != 8:
        raise ValueError("Expected eight controls")
    for k, case in cases.items():
        print("|".join(k), audit.audit(k[0], case))


if __name__ == "__main__":
    if sys.argv[1:] == ["--controls"]:
        controls()
    else:
        unittest.main()
