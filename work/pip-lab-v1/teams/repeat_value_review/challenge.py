"""Synthetic checks only. No imports from another study."""
from copy import deepcopy
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify import totals

PIN = "2b0758298faafb69279395e875777d7e44df3cf0f13e8f7a2b952fbcf94ade80"
BANDS = ((900, 1800), (2700, 3300))
STEP = F(1, 10**50)
KEYS = ("pools approvals repeated groups short first_exact first_over eligible new_later "
        "new_short over_later over_short shared_only still_missing").split()


def projected(times, low, statuses, ends):
    # A contiguous set of approvals shares the endpoint exactly at the last one's lower bound.
    return [(F(t), i + 1, F(times[ends[i]] + low), statuses[i]) for i, t in enumerate(times)]


def validate(pools, high):
    result = totals(pools, high)
    assert set(result) == {"all", "interior"}
    for subset, d in result.items():
        assert set(d) == set(KEYS) and all(type(x) is int and x >= 0 for x in d.values())
        assert d["approvals"] == d["groups"] + d["short"]
        assert d["first_over"] <= d["first_exact"] <= d["pools"] <= d["groups"]
        assert d["eligible"] <= min(d["repeated"], d["pools"]-d["first_exact"])
        assert d["eligible"] == sum(d[k] for k in ("new_short", "new_later", "shared_only", "still_missing"))
        assert d["over_later"] <= d["new_later"] <= d["groups"] - d["pools"]
        assert d["over_short"] <= d["new_short"] <= d["short"]
        if subset == "interior":
            assert all(v <= result["all"][k] for k, v in d.items())
    return result


def designs():
    # Four approvals. Eight distinct decision patterns include exact 120s and chain extension.
    # Eight different contiguous endpoint partitions and all 81 sign/unknown combinations.
    for low, high in BANDS:
        for steps in product((60, 120), repeat=3):
            times = [120 + sum(steps[:i]) for i in range(4)]
            starts = [0]
            for i in range(1, 4):
                if times[i] - times[starts[-1]] > 120:
                    starts.append(i)
            for breaks in product((False, True), repeat=3):
                distinct = [0] + [i + 1 for i, new in enumerate(breaks) if new]
                ends = [next((j - 1 for j in distinct if j > i), 3) for i in range(4)]
                for states in product(("unknown", "over", "low"), repeat=4):
                    pool = projected(times, low, states, ends)
                    goal = dict.fromkeys(KEYS, 0)
                    goal.update(pools=1, repeated=1, approvals=4, groups=len(starts), short=4-len(starts),
                                first_exact=int(states[0] != "unknown"), first_over=int(states[0] == "over"))
                    if states[0] == "unknown":
                        goal["eligible"] = 1
                        fresh = [i for i in distinct[1:] if states[i] != "unknown"]
                        if fresh:
                            chosen = fresh[0]
                            role = "later" if chosen in starts else "short"
                            goal["new_"+role] = 1
                            goal["over_"+role] = int(states[chosen] == "over")
                        elif set(states) == {"unknown"}:
                            goal["still_missing"] = 1
                        else:
                            goal["shared_only"] = 1
                    yield [pool], high, goal


class Checks(unittest.TestCase):
    checked = 0

    def test_empty_population(self):
        for _, high in BANDS:
            d = validate([], high)
            self.assertEqual(d, {"all": dict.fromkeys(KEYS, 0), "interior": dict.fromkeys(KEYS, 0)})
            d["all"]["pools"] += 1
            self.assertEqual(d["interior"]["pools"], 0)

    def test_first_evidence_exclusions(self):
        pools = [projected([120, 180], 900, (label, "over"), (0, 1)) for label in ("low", "over")]
        pools.extend([[(F(120), 1, None, "unknown")], [(F(120), 1, F(1020), "over")]])
        a = validate(pools, 1800)["all"]
        self.assertEqual((a["pools"], a["repeated"], a["first_exact"], a["first_over"], a["eligible"]),
                         (4, 2, 3, 2, 0))

    def test_anchor_clock_not_extended(self):
        for low, high in BANDS:
            for delta, kind in [(-STEP, "short"), (F(0), "short"), (STEP, "later")]:
                pool = projected([120, 215, F(240)+delta], low, ("unknown", "unknown", "low"), (0, 1, 2))
                d = validate([pool], high)["all"]
                self.assertEqual(d["new_"+kind], 1)
                self.assertEqual(d["groups"], 1 + int(delta > 0))
            pool = projected([120, 241, 361], low, ("unknown", "unknown", "over"), (0, 1, 2))
            d = validate([pool], high)["all"]
            self.assertEqual((d["groups"], d["new_short"], d["over_short"]), (2, 1, 1))

    def test_prior_unknown_makes_shared(self):
        for low, high in BANDS:
            rows = projected([120, 180, 240], low, ("unknown", "unknown", "over"), (0, 2, 2))
            self.assertEqual(validate([rows], high)["all"]["shared_only"], 1)
            self.assertEqual(validate([rows], high)["all"]["new_short"], 0)
            extra = projected([120, 180, 240, 320], low, ("unknown", "low", "over", "low"), (2, 2, 2, 3))
            t = validate([extra], high)["all"]
            self.assertEqual((t["new_later"], t["over_later"], t["shared_only"]), (1, 0, 0))

    def test_sign_never_moves_choice(self):
        for a, b, positive in [("low", "over", 0), ("over", "low", 1)]:
            rows = projected([120, 180, 300], 900, ("unknown", a, b), (0, 1, 2))
            score = validate([rows], 1800)["all"]
            self.assertEqual((score["new_short"], score["over_short"], score["new_later"]), (1, positive, 0))

    def test_interior_whole_pool_and_strict_upper_bound(self):
        for low, high in BANDS:
            limit = 10800-high
            for t0, t1, keep in [(F(120)-STEP, F(300), 0), (F(120), F(limit)-STEP, 1),
                                 (F(120), F(limit), 0), (F(121), F(10800)-STEP, 0)]:
                p = projected([t0, t1], low, ("unknown", "over"), (0, 1))
                q = validate([p], high)
                self.assertEqual(q["all"]["new_later"], 1)
                self.assertEqual(q["interior"]["approvals"], 2 * keep)
                self.assertEqual(q["interior"]["new_later"], keep)

    def test_band_limits(self):
        for low, high in BANDS:
            for lag in (low, high):
                p = [(F(120), 1, F(120+lag), "low")]
                self.assertEqual(validate([p], high)["all"]["first_exact"], 1)
            for lag in (low-STEP, high+STEP):
                for value in ("unknown", "low"):
                    self.assertRaises(ValueError, totals, [[(F(120), 1, 120+lag, value)]], high)

    def test_distinct_pools_and_missing_endpoints(self):
        first = (F(120), 1, None, "unknown")
        pools = [[first, (F(180), 2, F(1080), "over")],
                 [first, (F(180), 2, F(1080), "low")],
                 [first, (F(180), 2, None, "unknown")],
                 [(F(120), 1, F(1080), "unknown"), (F(180), 2, F(1080), "low")]]
        before = deepcopy(pools)
        q = validate(pools, 1800)
        self.assertEqual(before, pools)
        self.assertEqual(q, validate(pools[::-1], 1800))
        self.assertEqual([q["all"][k] for k in ("eligible", "new_short", "over_short", "still_missing", "shared_only")],
                         [4, 2, 1, 1, 1])

    def test_invalid_order_and_shape(self):
        a = (F(120), 3, None, "unknown")
        for t, cycle in [(120, 4), (119, 4), (121, 3), (121, 1), (121, False), (121, 4.0)]:
            self.assertRaises(ValueError, totals, [[a, (F(t), cycle, None, "unknown")]], 1800)
        for item in [(120, 1, None, "unknown"), (F(-1), 1, None, "unknown"), (F(10800), 1, None, "unknown"),
                     (F(120), 0, None, "unknown"), (F(120), 1, None, "low"), (F(120), 1, None, "over"),
                     (F(120), 1, F(1100), "maybe"), (F(120), 1, 1100.0, "unknown"), (1, 2, 3)]:
            self.assertRaises(ValueError, totals, [[item]], 1800)
        self.assertRaises(ValueError, totals, [[]], 1800)
        for high in (True, 1800.0, 899, 2700, 3600):
            self.assertRaises(ValueError, totals, [], high)

    def test_exhaustive_designs(self):
        count = 0
        for pools, high, expected in designs():
            q = validate(pools, high)
            self.assertEqual(q, dict(all=expected, interior=expected))
            count += 1
        self.assertEqual(count, 10368)
        type(self).checked = count


if __name__ == "__main__":
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    assert sys.version_info[:2] == (3, 12)
    assert sha256((HERE / "verify.py").read_bytes()).hexdigest() == PIN
    report = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    if not report.wasSuccessful():
        sys.exit(1)
    print(json.dumps(dict(groups=report.testsRun, synthetic_designs=Checks.checked,
                          scope="Synthetic inputs only", python=sys.version.split()[0], verify=PIN,
                          challenge=sha256(Path(__file__).read_bytes()).hexdigest()), sort_keys=True, indent=2))
