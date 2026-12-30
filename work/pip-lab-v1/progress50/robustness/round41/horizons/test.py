from datetime import datetime, timedelta
from fractions import Fraction as F
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("horizons", Path(__file__).with_name("module.py"))
mod = module_from_spec(spec)
spec.loader.exec_module(mod)
KEY = "full|kucoin|0|18|all"


def sample(day, parity, picked="1/3", peer="1/4", coin="BTC"):
    d = datetime.fromisoformat(day + "T18:00Z")
    stamp = lambda h: (d + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
    other = "ZEC" if coin != "ZEC" else "BTC"
    terms = {s: dict(symbol=s, decision=stamp(0), entry=stamp(1), exit=stamp(25),
                     status="ok", reason="time") for s in (coin, other)}
    return dict(feed="kucoin", micro="0", decision=stamp(0), phase="18", parity=parity,
                restart="1" if day >= "2026-08-01" else "0", category="matched", terms=terms,
                symbol=coin, peer_symbols=other, peers="1", picked=F(picked), peer=F(peer),
                diff=F(picked) - F(peer))


class FixedDays(unittest.TestCase):
    def test_month_rollover_both_samples_and_exact_means(self):
        rows = [sample("2025-09-02", "0", "-1/5", "-1/6"),
                sample("2025-08-31", "0"), sample("2025-09-01", "1", "0", "-1/2")]
        output = json.loads(json.dumps(mod.analyze(rows)))
        self.assertEqual(len(output), 64)
        self.assertTrue(all(set(x) == {"0", "1"} for x in output.values()))
        self.assertEqual(output[KEY]["0"], dict(n=2, picked="1/15", peer="1/24", diff="1/40",
                                                wins=1, cash_wins=1))
        self.assertEqual(output[KEY]["1"], dict(n=1, picked="0", peer="-1/2", diff="1/2",
                                                wins=1, cash_wins=0))

    def test_restart_is_not_day_zero(self):
        rows = [sample("2026-08-01", "1"), sample("2026-08-02", "0", coin="ZEC")]
        r = mod.analyze(rows)["restart|kucoin|0|18|other"]
        self.assertEqual(r["1"]["peer"], "1/4")
        self.assertEqual(r["0"], dict(n=0, picked=None, peer=None, diff=None, wins=0, cash_wins=0))

    def test_reject_day_of_month_parity(self):
        with self.assertRaises(ValueError):
            mod.analyze([sample("2025-09-01", "0")])

    def test_stop_bounds_last_possible_bar(self):
        r = sample("2025-08-31", "0")
        r["terms"]["ZEC"].update(reason="stop", exit="2025-09-01T18:00Z")
        r["terms"]["BTC"].update(reason="stop", exit="2025-08-31T19:00Z")
        a, end = mod.exposure(r, mod.utc(r["decision"]))
        self.assertEqual(end - a, timedelta(hours=24))
        self.assertEqual(mod.analyze([r, sample("2025-09-02", "0")])[KEY]["0"]["n"], 2)

    def test_bad_peer_entry(self):
        row = sample("2025-09-01", "1")
        row["terms"]["ZEC"]["entry"] = "2025-09-01T20:00Z"
        with self.assertRaises(ValueError):
            mod.analyze([row])

    def test_too_late_stop(self):
        row = sample("2025-09-01", "1")
        row["terms"]["BTC"]["reason"] = "stop"
        with self.assertRaises(ValueError):
            mod.analyze([row])

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            mod.analyze([sample("2025-08-01", "0")] * 2)

    def test_exact_tie(self):
        r = mod.analyze([sample("2025-08-01", "0", "1/7", "1/7")])[KEY]["0"]
        self.assertEqual((r["diff"], r["wins"], r["cash_wins"]), ("0", 0, 1))


if __name__ == "__main__":
    unittest.main()
