from decimal import Decimal as D
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def trade(**changes):
    r = dict(decision="2025-11-30T18:00Z", entry="2025-11-30T19:00Z",
             exit="2025-12-01T00:00Z", reason="stop", debit="0.60", credit="0.50",
             net="-0.10", settled="7.90")
    return dict(r, **changes)


class Crossing(unittest.TestCase):
    def test_midnight_sale(self):
        out = audit.blocks(audit.lots("daily", [trade()]))
        a, b = out["A"], out["B"]
        self.assertEqual((a["carry_out"], b["carry_in"]), (1, 1))
        self.assertEqual((a["outstanding_out"], b["outstanding_in"]), ("0.60", "0.60"))
        self.assertEqual((a["inherited_net"], b["inherited_net"]), ("0", "-0.10"))

    def test_delayed_entry_at_boundary_pending_only(self):
        row = trade(entry="2025-11-30T20:00Z")
        records = audit.lots("r51", [row])
        d, buy, sale, *_ = records[0]
        self.assertEqual(audit.boundary(records, d), (0, 0, D(0)))
        self.assertEqual(audit.boundary(records, buy), (1, 0, D(0)))
        self.assertEqual(audit.boundary(records, sale), (0, 1, D("0.60")))

    def test_renewal_one_debit(self):
        r = trade(exit="2025-12-02T19:00Z", reason="time")
        out = audit.blocks(audit.lots("r43", [r]))
        self.assertEqual((out["B"]["outstanding_in"], out["B"]["inherited_net"]),
                         ("0.60", "-0.10"))
        with self.assertRaises(ValueError):
            audit.lots("daily", [r])

    def test_early_exit(self):
        r = trade(exit="2025-12-01T02:00Z", reason="early")
        self.assertEqual(audit.blocks(audit.lots("r35", [r]))["B"]["carry_in"], 1)

    def test_overlapping_decision(self):
        next_row = trade(decision="2025-12-01T00:00Z", entry="2025-12-01T01:00Z",
                         exit="2025-12-01T01:00Z", settled="7.80")
        with self.assertRaisesRegex(ValueError, "open holding"):
            audit.lots("daily", [trade(), next_row])

    def test_disallow_terminal_carry(self):
        row = trade(decision="2026-11-30T18:00Z", entry="2026-11-30T19:00Z", exit="2026-12-01T00:00Z")
        with self.assertRaises(ValueError):
            audit.lots("daily", [row])

    def test_disallow_bad_settlement(self):
        with self.assertRaises(ValueError):
            audit.lots("daily", [trade(settled="8")])

    def test_shape_and_empty_account(self):
        result = json.loads(json.dumps(audit.analyze({k: [] for k in audit.CASES})))
        self.assertEqual(sum(map(len, result.values())), 208)
        self.assertEqual(result["r55|binance|200"]["D"]["carry_out"], 0)


if __name__ == "__main__":
    unittest.main()
