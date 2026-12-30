"""Synthetic restart checks. No historical files are opened."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sample():
    rows = []
    for micro in ("0", "200"):
        for feed in ("kucoin", "binance"):
            for i in range(35):
                alt = feed == "binance"
                t = datetime(2026, 8, 1) + timedelta(days=2*i, hours=6 if alt and i > 27 else 0)
                coin = "SOL" if alt and i == 27 else "XRP"
                changed = alt and (i == 27 or i == 0 or (i == 1 and micro == "200"))
                rows.append(dict(
                    window="restart", mode="daily", signal=feed, execution=feed, micro=micro,
                    decision=t.strftime("%Y-%m-%dT%H:%MZ"), symbol=coin,
                    entry=(t + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%MZ"),
                    units="1.1" if changed else ("1.00" if alt else "1"),
                    pair="shared" if i < 27 else "unshared"))
    return rows


class RestartOverlap(unittest.TestCase):
    def test_exact_identity_and_numeric_lots(self):
        result = json.loads(json.dumps(analyze(sample()[::-1])))
        self.assertEqual(len(result), 4)
        for key, stats in result.items():
            self.assertEqual(stats, dict(n=35, shared=27, unshared=8, decision_overlap=28,
                                         entry_overlap=28, same_time_different_coin=1,
                                         different_units=2 if key.endswith("|200") else 1))

    def test_day_only_false_match(self):
        rows = sample()
        rows[28]["pair"] = "shared"
        with self.assertRaisesRegex(ValueError, "assignment"):
            analyze(rows)

    def test_same_time_wrong_coin(self):
        rows = sample()
        rows[27]["pair"] = "shared"
        with self.assertRaisesRegex(ValueError, "assignment"):
            analyze(rows)

    def test_wrong_unshared(self):
        rows = sample()
        rows[2]["pair"] = "unshared"
        with self.assertRaisesRegex(ValueError, "assignment"):
            analyze(rows)

    def test_duplicate_decision_at_unchanged_size(self):
        rows = sample()
        rows[0] = dict(rows[1], symbol="SOL")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            analyze(rows)

    def test_duplicate_entry(self):
        rows = sample()
        rows[1]["entry"] = rows[0]["entry"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            analyze(rows)

    def test_wrong_entry_hour(self):
        rows = sample()
        rows[0]["entry"] = "2026-08-01T02:00Z"
        with self.assertRaisesRegex(ValueError, "hour"):
            analyze(rows)

    def test_missing_singleton(self):
        with self.assertRaisesRegex(ValueError, "coverage"):
            analyze(sample()[:-1])

    def test_crossed_feed(self):
        rows = sample()
        rows[0]["execution"] = "binance"
        with self.assertRaisesRegex(ValueError, "source"):
            analyze(rows)

    def test_invalid_units(self):
        rows = sample()
        rows[0]["units"] = "NaN"
        with self.assertRaisesRegex(ValueError, "units"):
            analyze(rows)


if __name__ == "__main__":
    unittest.main()
