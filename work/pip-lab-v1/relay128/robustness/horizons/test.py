from decimal import Decimal as D
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
mod = module_from_spec(spec)
spec.loader.exec_module(mod)
KEY = ("24", "restart", "kucoin", "0")


def trade(d, e, x, why, net, cash):
    return dict(decision=f"2026-08-{d}:00Z", entry=f"2026-08-{e}:00Z", exit=f"2026-08-{x}:00Z",
                reason=why, debit="0.60", credit=str(D("0.60") + D(net)), net=net, settled=cash)


def inputs():
    rows = [trade("01T18", "01T19", "02T00", "stop", "-0.10", "7.90"),
            trade("03T00", "03T01", "04T01", "time", "0.20", "8.10"),
            trade("08T18", "08T19", "09T00", "stop", "-0.05", "8.05")]
    case = dict(sales=rows, cash="8.05", account={})
    best = dict(start="2026-08-02T00:00Z", end="2026-08-09T00:00Z", net="0.10", count=2, ties=1)
    return case, best


class BoundaryTest(unittest.TestCase):
    def test_stop_at_both_edges(self):
        c, b = inputs()
        r = json.loads(json.dumps(mod.analyze({KEY: c}, {KEY: b})))["|".join(KEY)]
        self.assertEqual((r["exit_at_start"], r["exit_at_end"], r["open_at_end"]), (1, 1, 1))
        self.assertEqual((r["inherited"], r["inherited_stops"], r["stop_net"]), (1, 1, "-0.10"))
        self.assertEqual((r["own_net"], r["net"], r["outside_stop_net"]), ("0.20", "0.10", "-0.05"))
        self.assertEqual(r["open_debit"], "0.60")

    def test_entry_hour_stop(self):
        c, b = inputs()
        c["sales"][0]["exit"] = c["sales"][0]["entry"]
        r = mod.audit(KEY, c, dict(b, count=1, net="0.20"))
        self.assertEqual((r["outside_stops"], r["inherited"], r["stops"]), (2, 0, 0))

    def test_time_exit_at_start_and_position_held_past_end(self):
        c, b = inputs()
        c["sales"][0].update(reason="time", exit="2026-08-02T19:00Z")
        c["sales"][2].update(reason="time", exit="2026-08-09T19:00Z")
        r = mod.audit(KEY, c, dict(b, start="2026-08-02T19:00Z", end="2026-08-09T19:00Z"))
        self.assertEqual((r["inherited"], r["inherited_stops"], r["exit_at_end"]), (1, 0, 1))
        r = mod.audit(KEY, c, b)
        self.assertEqual((r["exit_at_end"], r["open_at_end"]), (0, 1))

    def test_stop_at_scheduled_expiry_is_impossible(self):
        c, b = inputs()
        c["sales"][1]["reason"] = "stop"
        with self.assertRaisesRegex(ValueError, "expiry"):
            mod.audit(KEY, c, b)

    def test_purchase_during_prior_exposure_rejected(self):
        c, b = inputs()
        c["sales"][1] = trade("02T00", "02T01", "03T01", "time", "0.20", "8.10")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            mod.audit(KEY, c, b)

    def test_exit_before_entry(self):
        c, b = inputs()
        c["sales"][0]["exit"] = c["sales"][0]["decision"]
        with self.assertRaisesRegex(ValueError, "chronology"):
            mod.audit(KEY, c, b)

    def test_wrong_duration_or_missing_coverage(self):
        c, b = inputs()
        for edit in (dict(end="2026-08-08T23:00Z"), dict(start="2026-07-31T00:00Z", end="2026-08-07T00:00Z")):
            with self.assertRaisesRegex(ValueError, "168-hour"):
                mod.audit(KEY, c, dict(b, **edit))

    def test_changed_window_total(self):
        c, b = inputs()
        with self.assertRaisesRegex(ValueError, "totals"):
            mod.audit(KEY, c, dict(b, net="0.05"))

    def test_flat_empty_interval(self):
        c, b = inputs()
        r = mod.audit(KEY, dict(c, cash="8", sales=[]), dict(b, count=0, net="0"))
        self.assertEqual((r["n"], r["stops"], r["open_at_end"]), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
