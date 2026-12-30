"""Static archived-page checks. No active pages or study code."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import unittest
from unittest.mock import patch


here = Path(__file__).resolve().parent
spec = spec_from_file_location("controls_57", here/"audit.py")
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def _archive(name, expected):
    raw = (here.parent/"archive"/(name+".txt")).read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Wrong archived edition")
    return raw.decode()


class FollowUp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.road = _archive("Roadmap", "648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f")
        cls.scan = _archive("ScanReview", "3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28")

    def setUp(self):
        self.before, tail = self.road.split("const model=", 1)
        self.model, end = json.JSONDecoder().raw_decode(tail)
        self.after = tail[end:]

    def reject(self):
        edited = self.before+"const model="+json.dumps(self.model)+self.after
        with self.assertRaises(ValueError):
            audit.proof(edited, self.scan)

    def test_matched_periods(self):
        result = audit.proof(self.road, self.scan)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["wins"]["full"], dict(cash=0, daily=0, weak=0, passive=3))
        self.assertEqual(result["wins"]["restart"], dict(cash=0, daily=4, weak=0, passive=0))
        self.assertEqual((result["added_to_ten"], result["reused_restart_sales"]), (0, 144))

    def test_wrong_comparison_feed(self):
        cell = self.model["peer"]["full"]["200"]
        cell["binance"], cell["kucoin"] = cell["kucoin"], cell["binance"]
        self.reject()

    def test_swapped_dates(self):
        rows = self.model["peer"]
        rows["restart"], rows["full"] = rows["full"], rows["restart"]
        self.reject()

    def test_extra_untested_setting(self):
        self.model["peer"]["full"]["600"] = self.model["reserved"]["full"]["600"]
        self.reject()

    def test_missing_alternative(self):
        del self.model["peer"]["restart"]["0"]
        self.reject()

    def test_old_comparison_cannot_expand(self):
        self.model["history"]["55"] = self.model["history"]["47"]
        self.model["order"].append("55")
        self.reject()

    def test_unsupported_coverage_claim(self):
        changed = self.road.replace("Only the two tested cost levels are available.", "Four levels passed.")
        with self.assertRaises(ValueError):
            audit.proof(changed, self.scan)

    def test_wrong_method_link(self):
        self.model["links"]["laterRule"] = self.model["links"]["hist47"]
        self.reject()

    def test_unsupported_gain_claim(self):
        changed = self.road.replace("All eight simulations lost money.", "All eight made money.")
        with self.assertRaises(ValueError):
            audit.proof(changed, self.scan)

    def test_changed_summary(self):
        with patch.object(Path, "read_bytes", return_value=b"changed"), self.assertRaises(ValueError):
            audit.proof(self.road, self.scan)


if __name__ == "__main__":
    unittest.main()
