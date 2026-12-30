"""Cross-component tests. All trade and sample examples below are invented."""
from copy import deepcopy
import json
import unittest

from common import digest
import engine
from fees.proof import examples
from fixtures import case
import sample


def rebuild(c):
    c["receipts"] = {}
    for row in c["rows"]:
        c["receipts"].update(examples(row))


def projection(chosen):
    candidates = [0] if chosen else []
    index = 0 if chosen else None
    raw = dict(plan=(engine.ROOT / "steps/sample/Plan.md").read_bytes(), proof=b"synthetic")
    raw["rows"] = b'[{"i":0},{"i":1}]'
    rows = sample.sha(raw["rows"])
    first = dict(observations=2, qualifying=candidates, rejected=2-len(candidates),
                 selected=index, selected_exact50=False, exact50=[], route_verified=False,
                 costs_verified=False, fresh_trades=0, rows=rows, disarmed_before=True,
                 disarmed_after=True, no_rotation_during_read=True, raw_validated=2,
                 unreadable=0, reference_only=True)
    second = dict(rows_sha256=rows, count=2, qualifying=candidates, rejected=first["rejected"],
                  first=index, exact50=[], chosen_exact50=False if chosen else None,
                  coverage={"ok": True}, approval_granted=False, forward_trades=0,
                  outcome="market example" if chosen else "no match")
    control = dict(confirmed=chosen, selected=index, live_authority=False, trades=0)
    return raw, first, second, control


def seal(raw, first, second, control):
    raw["findings"], raw["independent"] = (json.dumps(x).encode() for x in (first, second))
    control.update({k: sample.sha(raw[k]) for k in ("rows", "findings", "independent", "proof")})
    raw["confirmation"] = json.dumps(control).encode()
    return raw, sample.sha(raw["confirmation"])


class IndependentTests(unittest.TestCase):
    def test_reviewed_no_match_receipt(self):
        doc = engine.status()
        self.assertEqual(doc["reviewed"]["steps/sample/Confirmation.json"],
                         "3f26960b16f05b206706efa8187b31f6302e431ec78170aadc154b261c05ab08")
        self.assertEqual(doc["reviewed"]["execution/round24/Result.json"],
                         "27906923a4f7919ee37b8b1a90022519e81f5511830dfbefb09a06f6e066dd01")
        self.assertEqual(doc["sample"], {"observations":41, "qualifying":0, "confirmed":False,
                         "selected":None, "selected_exact50":None, "route_verified":False,
                         "costs_verified":False, "trades":0, "state":"No qualifying example"})
        self.assertEqual([doc["record"][k] for k in ("completed","open","missed")], [0,0,0])

    def test_status_is_paper_only(self):
        doc = engine.status()
        self.assertFalse(doc["live_authority"] or doc["synthetic"])
        self.assertEqual(doc["verified_trades"], 0)
        self.assertEqual([r["gone"] for r in doc["steps"]], [1+int(doc["sample"]["confirmed"]), 0, 0, 0, 0, None])
        self.assertEqual([r["n"] for r in doc["steps"]], [4, 1, 1, 100, 4, None])
        self.assertIsNone(doc["record"]["calendar"])

    def test_first_loss_only_once(self):
        c = case()
        out = engine.exercise(c)
        self.assertEqual([x["gone"] for x in out["steps"]], [4, 1, 1, 1, 0, None])
        self.assertEqual(out["record"]["cash"], 7995000)
        self.assertEqual(out["verified_trades"], 0)
        self.assertEqual(out["record"]["calendar"]["closed"], 1)
        c["rows"].append(dict(c["rows"][0], id="second-name"))
        with self.assertRaises(ValueError):
            engine.exercise(c)

    def test_mark_boundaries_and_review(self):
        for n in (0, 1, 9, 10, 24, 25, 49, 50, 99, 100, 101):
            out = engine.exercise(case(n))
            self.assertEqual(out["record"]["completed"], n)
            self.assertEqual(out["steps"][3]["gone"], min(100, n))
            self.assertEqual([m["reviewed"] for m in out["record"]["marks"]], [n >= x for x in (10,25,50,100)])
        c = case(100)
        c["reviews"][1]["digest"] = digest("wrong")
        out = engine.exercise(c)
        self.assertEqual(out["steps"][3]["state"], "blocked")
        self.assertEqual(out["steps"][4]["state"], "waiting")
        self.assertEqual(out["verified_trades"], 0)

    def test_fail_preserves_loss(self):
        c = case(100)
        original = deepcopy(c)
        out = engine.rollback(c, 2)
        self.assertEqual(out["steps"][1]["state"], "current")
        self.assertEqual(out["steps"][3]["gone"], 0)
        self.assertEqual(out["withdrawn"]["original_record"], digest(original))
        self.assertEqual(out["record"]["cash"], 7500000)
        self.assertEqual(c, original)
        c["challenges"] = [True]*4
        with self.assertRaises(ValueError):
            engine.exercise(c)

    def test_hypothetical_owner_stage_still_no_authority(self):
        c = case(100)
        balance = 8000000
        for row in c["rows"]:
            row.update(before=balance, after_entry=balance-500000, after=balance+5000)
            balance = row["after"]
        rebuild(c)
        for checkpoint in c["reviews"]:
            checkpoint["digest"] = digest(c["rows"][:checkpoint["mark"]])
        c["challenges"] = [True]*4
        out = engine.exercise(c)
        self.assertEqual(out["steps"][5]["state"], "owner")
        self.assertIsNone(out["steps"][5]["gone"])
        self.assertFalse(out["live_authority"])
        self.assertTrue(out["synthetic"])
        self.assertEqual(out["verified_trades"], 0)

    def test_overdue_debit_and_miss_remain(self):
        c = case(2)
        a,b = c["rows"]
        a.update(status="open", exit=None, exit_ref=None, after=a["after_entry"], reason="Missing sale")
        b.update(status="missed", entry=None, exit=None, entry_ref=None, exit_ref=None,
                 before=a["after"], after_entry=None, after=a["after"], reason="Open purchase")
        rebuild(c)
        out = engine.exercise(c)["record"]
        self.assertEqual((out["completed"], out["open"], out["missed"]), (0, 1, 1))
        self.assertEqual((out["cash"], out["outstanding"]), (7500000, 500000))
        b.update(entry_ref=digest("replacement"))
        with self.assertRaises(ValueError):
            engine.exercise(c)

    def test_prerequisite_revocation_preserves_record(self):
        c = case(25)
        c["market"][1] = False
        out = engine.exercise(c)
        self.assertEqual(out["record"]["completed"], 25)
        self.assertEqual([s["gone"] for s in out["steps"]], [1, 0, 0, 0, 0, None])

    def test_changed_rule_needs_new_series(self):
        earlier = case(1)
        c = case(0)
        old = {k: earlier[k] for k in ("rule","rows")}
        c["history"] = [dict(old, digest=digest(old))]
        rule = c["rule"]
        rule.update(start="2026-03-01T00:00:00Z", frozen="2026-02-20T00:00:00Z", size="changed")
        rule["hash"] = digest({k:v for k,v in rule.items() if k != "hash"})
        c["as_of"] = rule["start"]
        out = engine.exercise(c)
        self.assertEqual(out["record"]["completed"], 0)
        self.assertEqual(out["archived"], [digest(old)])
        c["history"][0]["rows"][0]["after"] += 1
        with self.assertRaises(ValueError):
            engine.exercise(c)

    def test_sample_index_zero_and_no_match(self):
        for chosen in (True,False):
            raw, pin = seal(*projection(chosen))
            out = sample.check(raw, pin)
            self.assertIs(out["confirmed"], chosen)
            self.assertFalse(out["route_verified"] or out["costs_verified"] or out["trades"])
            for field in raw:
                with self.assertRaises(ValueError):
                    sample.check(dict(raw, **{field: raw[field]+b" "}), pin)

    def test_qualification_disagreements(self):
        for idx, field, changed in ((1, "disarmed_after", False), (1, "reference_only", False),
                                    (1, "selected", 1), (1, "raw_validated", 1), (1, "route_verified", True),
                                    (2, "coverage", {"ok":False}), (2, "first", False), (2, "exact50", [0]),
                                    (2, "qualifying", []), (2, "forward_trades", 1), (3, "confirmed", False),
                                    (3, "live_authority", True), (3, "selected", None)):
            parts = projection(True)
            parts[idx][field] = changed
            with self.assertRaises(ValueError):
                sample.check(*seal(*parts))
