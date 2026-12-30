"""Lead integration checks. All values are invented offline controls."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest

HERE = Path(__file__).resolve().parent
w = run_path(str(HERE/"witness.py"))
example, check, encode = (w[name] for name in ("example", "check", "encode"))
review = run_path(str(HERE/"status/audit.py"))["example"]
summary = run_path(str(HERE/"fees/audit.py"))["summarize"]


def reference():
    """Simple one-field refusals whose expected stages are fixed independently."""
    base = example()
    cases = {"complete synthetic case": ("synthetic_complete", base)}
    mutations = [
        ("claimed authority", "envelope", ("live_authority",), True),
        ("alternate instrument", "identity", ("body","handoff","screen","profile"), "screen75"),
        ("first voter veto erased", "selection", ("body","rows",0,"veto"), False),
        ("skipped match", "selection", ("body","selected"), 0),
        ("fresh at scan only", "clocks", ("body","review_at"), 1001),
        ("market clock one ms stale", "selection", ("body","rows",1,"market_ms"), 909999),
        ("sale expires at review", "clocks", ("body","handoff","screen","sale","expires_at"), 1000),
        ("different lot", "pricing", ("body","handoff","screen","sale","input_raw"), 994),
        ("over impact", "pricing", ("body","handoff","screen","buy","impact_pct"), "0.01001"),
        ("request changed to 75 bps", "pricing", ("body","handoff","receipts","sale","requested_bps"),75),
        ("missing fee review", "costs", ("body","fee_packet"), None),
        ("invented rent release", "costs", ("body","summary","cash_after_pair_before_refund"),7985174),
        ("unreviewed order", "independent", ("independent","rows_ref"),"0"*64),
    ]
    for title, stage, path, value in mutations:
        case = deepcopy(base)
        target = case
        for k in path[:-1]:
            target = target[k]
        target[path[-1]] = value
        cases[title] = (stage, case)
    return cases


def expected(stage):
    return dict(mode="synthetic-only", complete_hypothesis=stage == "synthetic_complete", reason=stage,
                verified_trades=0, official_credit=0, live_authority=False, trusted=False)


def challenge(packet, **values):
    """Prepare a caller-sealed numerical challenge. It proves no issuer identity."""
    body = packet["body"]
    fee = body["fee_packet"]
    fee["terms"].update(values)
    body["summary"] = summary(fee["terms"])
    fee.pop("digest")
    fee["digest"] = sha256(json.dumps(fee, sort_keys=True, separators=(",",":")).encode()).hexdigest()
    packet["independent"] = review(body)
    return check(encode(packet))


class EndToEnd(unittest.TestCase):
    def test_rejections(self):
        for label, (stage, x) in reference().items():
            with self.subTest(example=label):
                result = check(encode(x))
                self.assertEqual(encode(result), encode(expected(stage)))

    def test_reproducible_example(self):
        x, y = example(), example()
        self.assertIsNot(x["body"],y["body"])
        raw = encode(x)
        self.assertEqual(raw, encode(y))
        self.assertEqual(check(raw), check(json.dumps(x,separators=(",",":")).encode()))
        self.assertEqual(x, y)

    def test_cash_loss_at_success(self):
        x = example()
        self.assertEqual(x["body"]["selected"], 1)
        s = x["body"]["summary"]
        self.assertEqual([s[k] for k in ("debit", "net_minimum", "net_recovery",
                                         "cash_after_pair_before_refund", "break_even_sale")],
                         [501600, 485774, 485174, 7984174, 502200])
        self.assertEqual(s["cash_change"], -15826)
        self.assertEqual(s["change_excluding_rent"], -14826)
        self.assertTrue(s["cap_met"] and s["recovery_met"])
        self.assertEqual(sum(x["vote"] == "YES" for x in x["body"]["handoff"]["screen"]["votes"]), 3)
        self.assertEqual(check(encode(x)), expected("synthetic_complete"))

    def test_expired_first_match_blocks_a_later_fresh_row(self):
        x = example()
        b = x["body"]
        b["rows"][0].update(market_ms=900000, migration_ms=900000,
                            votes=deepcopy(b["rows"][1]["votes"]), veto=False)
        x["independent"] = review(b)
        self.assertEqual(check(encode(x)), expected("selection"))
        b["selected"] = 0
        x["independent"] = review(b)
        self.assertEqual(check(encode(x)), expected("clocks"))

    def test_binding_does_not_validate_wrong_cash(self):
        x = example()
        x["body"]["summary"]["net_recovery"] += 1
        x["independent"] = review(x["body"])
        self.assertEqual(check(encode(x)), expected("costs"))

    def test_inclusive_fee_recovery(self):
        # Gross minimum 486374 less sale fees 600 and entry fees 10774 gives 475000.
        for network, stage in ((10674, "synthetic_complete"), (10675, "costs")):
            x = example()
            charges = dict(network=network, priority=100, setup=0, other=0)
            self.assertEqual(challenge(x,entry_fees=charges),expected(stage))

    def test_resealing_cannot_disguise_identity(self):
        x = example()
        s = x["body"]["handoff"]["screen"]
        s["migration_pool"] = s["mint"]
        x["independent"] = review(x["body"])
        self.assertEqual(check(encode(x)), expected("identity"))

    def test_all_required_evidence_present(self):
        base = example()
        for area in ((),("body",),("independent",),("body","handoff"),
                     ("body","handoff","screen"),("body","fee_packet"),("body","summary")):
            obj = base
            for k in area:
                obj = obj[k]
            for name in obj:
                variant = deepcopy(base)
                selected = variant
                for k in area:
                    selected = selected[k]
                del selected[name]
                with self.subTest(missing=(area,name)):
                    result = check(encode(variant))
                    self.assertEqual(result,expected(result["reason"]))
                    self.assertFalse(result["complete_hypothesis"])

    def test_opaque_error_reports(self):
        for raw in (b'{}', None, b'[1]', b'{"mode":"synthetic-only","mode":"other"}',
                    b'{"note":"private-placeholder"}', b'\xff', b'x'*262145):
            self.assertEqual(check(raw), expected("envelope"))

    def test_one_missing_value_at_a_time(self):
        """A newly generated outer review cannot make a broken path complete."""
        def leaves(value, path):
            if type(value) is dict:
                for key, item in value.items():
                    yield from leaves(item, path + [key])
            elif type(value) is list:
                for i, item in enumerate(value):
                    yield from leaves(item, path + [i])
            else:
                yield path, value

        original = example()
        count = 0
        for path, value in leaves(original["body"], []):
            # A rejected observation may legitimately lack a source time.
            if path[:2] == ["rows", 0]:
                continue
            changed = deepcopy(original)
            parent = changed["body"]
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = None if value is not None else "bad"
            try:
                changed["independent"] = review(changed["body"])
            except (ValueError, TypeError):
                pass  # Even a stale original outer review must fail here.
            with self.subTest(path=path):
                result = check(encode(changed))
                self.assertEqual(result, expected(result["reason"]))
                self.assertFalse(result["complete_hypothesis"])
            count += 1
        self.assertEqual(count, 180)


if __name__ == "__main__":
    unittest.main()
