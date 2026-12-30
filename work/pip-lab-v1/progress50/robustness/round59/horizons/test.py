from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
check = module_from_spec(spec)
spec.loader.exec_module(check)


def trade(**changes):
    row = dict(decision="2025-11-30T18:00Z", entry="2025-11-30T19:00Z",
               exit="2025-12-01T00:00Z", symbol="X", debit="0.60", credit="0.51",
               net="-0.09", settled="7.91")
    return dict(row, **changes)


def path(rows, retained, b="X", c="", d=""):
    return dict(control=rows, skip=retained, blocked=dict(B=b, C=c, D=d))


class Inherited(unittest.TestCase):
    def test_a_carry_protected_through_midnight_sale(self):
        rows = [trade()]
        out = check.audit(rows, path(rows, rows))
        for record in out.values():
            for block in ("B", "T"):
                x = record[block]
                self.assertEqual((x["carry_in"], x["protected"], x["opening_debit"],
                                  x["inherited_net"]), (1, 1, "0.60", "-0.09"))
            self.assertEqual(record["C"]["inherited_net"], "0")

    def test_already_settled_excluded(self):
        rows = [trade(exit="2025-11-30T23:00Z")]
        t = check.audit(rows, path(rows, rows))["skip"]["T"]
        self.assertEqual((t["carry_in"], t["protected"], t["inherited_net"]), (0, 0, "0"))

    def test_commitment_precedes_debit(self):
        rows = [trade(decision="2025-11-30T23:00Z", entry=check.B, exit="2025-12-02T00:00Z")]
        b = check.audit(rows, path(rows, rows))["skip"]["B"]
        self.assertEqual((b["carry_in"], b["opening_debit"], b["inherited_net"]), (0, "0", "0"))

    def test_skipped_at_order_absent_on_sale(self):
        rows = [trade(decision="2026-03-31T18:00Z", entry="2026-03-31T19:00Z",
                      exit="2026-04-01T19:00Z")]
        out = check.audit(rows, path(rows, []))
        self.assertEqual(out["control"]["B"]["closing_debit"], "0.60")
        self.assertEqual(out["control"]["C"]["inherited_net"], "-0.09")
        self.assertEqual(out["skip"]["B"]["closing_debit"], "0")
        c = out["skip"]["C"]
        self.assertEqual((c["skipped_carry"], c["carry_in"], c["inherited_net"]), (1, 0, "0"))
        self.assertEqual(out["skip"]["T"]["skipped_carry"], 0)
        with self.assertRaises(ValueError):
            check.audit(rows, path(rows, rows))

    def test_new_ban_protects_old_paid_purchase(self):
        rows = [trade(decision="2026-07-31T18:00Z", entry="2026-07-31T19:00Z",
                      exit="2026-08-02T19:00Z")]
        out = check.audit(rows, path(rows, rows, d="X"))["skip"]
        self.assertEqual((out["C"]["carry_out"], out["D"]["protected"]), (1, 1))
        self.assertEqual(out["C"]["closing_debit"], out["D"]["opening_debit"])
        self.assertEqual(out["T"]["inherited_net"], "0")

    def test_overlapping_decision(self):
        rows = [trade(), trade(decision=check.B, entry="2025-12-01T01:00Z", exit="2025-12-02T01:00Z")]
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            check.audit(rows, path(rows, rows[:1]))

    def test_unresolved(self):
        rows = [trade(exit=check.END)]
        with self.assertRaises(ValueError):
            check.audit(rows, path(rows, rows))

    def test_stale_balance_after_skip_is_ignored(self):
        old = trade(decision=check.B, entry="2025-12-01T01:00Z", exit="2025-12-02T01:00Z")
        new = trade(decision="2026-03-31T18:00Z", entry="2026-03-31T19:00Z",
                    exit="2026-04-01T19:00Z", symbol="Y", settled="7.82")
        r = check.audit([old, new], path([old, new], [new], c="Y"))
        self.assertEqual(r["skip"]["C"]["protected"], 1)

    def test_shape(self):
        result = check.analyze({k: [] for k in check.CASES}, {k: path([], []) for k in check.CASES})
        parsed = json.loads(json.dumps(result))
        self.assertEqual(sum(len(b) for p in parsed.values() for b in p.values()), 416)


if __name__ == "__main__":
    unittest.main()
