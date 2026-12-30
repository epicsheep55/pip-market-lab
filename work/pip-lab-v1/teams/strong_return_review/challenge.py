"""Independent synthetic comparison by exhaustive interval packing. No saved observations."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
from math import inf, nextafter
from pathlib import Path
from random import Random
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import compare

T, END = 5000, 12200
P, Q, R = ("same", "pool", "one"), ("same", "pool", "two"), ("other", "pool", "one")
SEEDS = 512
PIN = "602fc5b4c187f25b5a25d6553151b3f36c2c6c7a987999099ccca4a1017ad584"
STAT = ("starts pools wait wait3 returning first strict any history other veto pattern "
        "approval any_approval other_approval").split()


def row(t, *, pool=P, observed=None, cycle=None, strong=False, approved=False,
        history=False, veto=False, pattern=False, waits=0):
    return dict(at=T+t, observed=T+t if observed is None else observed,
                cycle=cycle if cycle is not None else 10000+t, pool=pool,
                strong=strong or approved or pattern, approved=approved, history=history,
                veto=veto, pattern=pattern or approved or (strong and history), waits=waits)


def best_schedule(ids, reviews):
    """Enumerate all admissible schedules, longest first, using earliest order to break ties."""
    for count in reversed(range(len(ids) + 1)):
        for sequence in combinations(ids, count):
            if all(reviews[j]["at"] - reviews[i]["at"] >= 1200 for i, j in zip(sequence, sequence[1:])):
                return set(sequence)


def exhaustive(rows):
    reviews = sorted([x for x in rows if T <= x["at"] < END], key=lambda r: (r["at"], r["cycle"]))
    def potential(i):
        r = reviews[i]
        return r["at"] < END - 1200 and r["strong"] and not r["approved"]

    possible = {i for i in range(len(reviews)) if potential(i)}
    old, new = set(), set()
    for pool in {r["pool"] for r in reviews}:
        indexes = [i for i, r in enumerate(reviews) if r["pool"] == pool and r["at"] < END - 1200]
        old |= best_schedule(indexes, reviews) & possible
        new |= best_schedule([i for i in indexes if i in possible], reviews)
    assert len(new) >= len(old)
    out = dict(eligible=len(reviews), potential=len(possible), shared=len(old & new), displaced=len(old - new))

    def later(x, y):
        return x["pool"] == y["pool"] and x["at"] < y["at"] and x["cycle"] < y["cycle"]

    def step(x, y):
        return later(x, y) and 300 <= y["observed"] - x["observed"] <= 600

    for name, chosen in (("original", old), ("strong", new), ("added", new - old)):
        counts = dict.fromkeys(STAT, 0)
        counts["starts"] = len(chosen)
        counts["pools"] = len({reviews[i]["pool"] for i in chosen})
        used = set()
        for i in chosen:
            a = reviews[i]
            candidates = [j for j, z in enumerate(reviews) if later(a, z) and z["at"] - a["at"] <= 1200]
            assert used.isdisjoint(candidates)
            used.update(candidates)
            first = [j for j in candidates if step(a, reviews[j])]
            edges = {(j, k) for j, k in combinations(candidates, 2)
                     if j in first and step(reviews[j], reviews[k])}
            valid = sorted(k for j, k in edges if j == min(first))
            counts["wait"] += a["waits"] in {1, 2, 3}
            counts["wait3"] += a["waits"] == 3
            counts["returning"] += len(candidates) > 0
            counts["first"] += len(first) > 0
            counts["any"] += len(edges) > 0
            counts["strict"] += len(valid) > 0
            counts["any_approval"] += any(reviews[j]["approved"] for j in candidates)
            if valid:
                final = reviews[valid[0]]
                counts["approval"] += final["approved"]
                counts["other"] += final["strong"]
                for name2 in ("veto", "history", "pattern"):
                    counts[name2] += final[name2]
        counts["other_approval"] = counts["any_approval"] - counts["approval"]
        out[name] = counts
    return out


def verify(rows):
    original = deepcopy(rows)
    value = compare(rows, T, END)
    assert rows == original
    assert value == exhaustive(rows)
    for group in ("original", "strong", "added"):
        m = value[group]
        assert all(type(a) is int and a >= 0 for a in m.values())
        assert m["approval"] <= m["pattern"] <= m["other"] <= m["strict"]
        assert m["strict"] <= m["any"] <= m["first"] <= m["returning"] <= m["starts"]
        assert m["approval"] + m["other_approval"] == m["any_approval"] <= m["returning"]
    assert value["added"]["starts"] >= value["displaced"]
    assert value["strong"]["starts"] == value["shared"] + value["added"]["starts"]
    assert value["original"]["starts"] == value["shared"] + value["displaced"]
    return value


def shift():
    return [row(0), row(100, strong=True, waits=3), row(1200, strong=True),
            row(1500), row(1800, approved=True, history=True)]


def alternative():
    return [row(0, strong=True), row(300), row(500), row(1000, approved=True, history=True)]


def random_rows(seed):
    rng = Random(seed)
    result = []
    for number, pool in enumerate((P, Q, R)):
        base = rng.choice([0, 100, 2000, 4800, 5600, 5999])
        offsets = [0, 299, 300, 301, 450, 599, 600, 601, 899, 900, 1199, 1200, 1201, 1500, 2400]
        decisions = sorted(base + t for t in rng.sample(offsets, rng.randint(2, 10)))
        cycles = list(range(1, len(decisions) + 1))
        if seed % 4 == 0:
            rng.shuffle(cycles)
        for cycle, delta in zip(cycles, decisions):
            if delta >= END-T:
                continue
            state = rng.randrange(6)
            strong, approval, pattern = state >= 2, state == 5, state >= 4
            history = rng.choice([False, True])
            waits = 0 if history or pattern else rng.randrange(4)
            stamp = T + delta - rng.choice((0, 0, 1, 0.001, 0.5, 20, 59))
            result.append(row(delta, pool=pool, cycle=cycle + number * 100, observed=stamp, strong=strong, approved=approval,
                              history=history, veto=state == 0, pattern=pattern, waits=waits))
    rng.shuffle(result)
    return result


class Challenges(unittest.TestCase):
    def test_displacement_changes_later_approval(self):
        x = verify(shift())
        self.assertEqual((x["potential"], x["shared"], x["displaced"]), (2, 0, 1))
        self.assertEqual(x["original"]["approval"], 1)
        self.assertEqual(x["strong"]["approval"], 0)
        self.assertEqual(x["added"]["wait3"], 1)
        self.assertEqual(x["strong"]["starts"], x["original"]["starts"])

    def test_approval_blocks_original_only(self):
        x = verify([row(0, approved=True), row(10, strong=True, pattern=True), row(30, approved=True)])
        self.assertEqual((x["original"]["starts"], x["strong"]["starts"], x["potential"]), (0, 1, 1))
        self.assertEqual(x["strong"]["other_approval"], 1)
        self.assertEqual(x["strong"]["wait"], 0)

    def test_earliest_first_cannot_be_replaced(self):
        q = verify(alternative())["strong"]
        self.assertEqual((q["first"], q["strict"], q["any"]), (1, 0, 1))
        self.assertEqual((q["other"], q["history"], q["approval"], q["other_approval"]), (0, 0, 0, 1))

    def test_earliest_second_owns_terminal_votes(self):
        q = verify([row(0, strong=True), row(300), row(600, veto=True, history=True), row(620, approved=True)])["strong"]
        self.assertEqual((q["veto"], q["history"], q["pattern"], q["approval"], q["other_approval"]), (1, 1, 0, 0, 1))
        q = verify([row(0, strong=True), row(300, approved=True), row(600, approved=True), row(700, approved=True)])["strong"]
        self.assertEqual((q["approval"], q["any_approval"], q["other_approval"]), (1, 1, 0))

    def test_decision_clock_and_cycle(self):
        for t, cycle, expected in [(0, 11, 0), (1, 9, 0), (1, 10, 0), (1, 11, 1), (1200, 11, 1), (1201, 11, 0)]:
            g = verify([row(0, strong=True, cycle=10), row(t, approved=True, cycle=cycle)])["strong"]
            self.assertEqual((g["returning"], g["any_approval"], g["first"]), (expected, expected, 0))
        q = verify([row(0, strong=True, cycle=1), row(300, cycle=3), row(600, approved=True, cycle=2)])["strong"]
        self.assertEqual((q["strict"], q["any_approval"]), (0, 1))

    def test_observation_ends(self):
        for bound in (300, 600):
            for toward in (-inf, None, inf):
                stamp = T + bound
                if toward is not None:
                    stamp = nextafter(stamp, toward)
                q = verify([row(0, strong=True), row(bound+1, observed=stamp)])["strong"]
                self.assertEqual(q["first"], int(300 <= stamp-T <= 600))
                q = verify([row(0, strong=True), row(300), row(301+bound, observed=stamp+300)])["strong"]
                self.assertEqual(q["strict"], int(300 <= (stamp+300)-(T+300) <= 600))

    def test_start_cutoff_and_endpoint(self):
        q = verify([row(-1), row(5999, strong=True), row(6000, pool=Q, strong=True),
                    row(6599), row(7199, approved=True), row(7200, approved=True)])
        self.assertEqual((q["eligible"], q["potential"], q["shared"]), (4, 1, 1))
        self.assertEqual(q["original"]["approval"], 1)
        self.assertEqual(verify([row(6000, strong=True)])["strong"]["starts"], 0)

    def test_shared_endpoint_is_a_new_start(self):
        q = verify([row(0, strong=True), row(600), row(1199, strong=True, waits=3),
                    row(1200, strong=True), row(2400, strong=True)])["strong"]
        self.assertEqual((q["starts"], q["returning"], q["wait3"]), (3, 2, 0))
        q = verify([row(0, strong=True), row(600), row(1200, strong=True)])["strong"]
        self.assertEqual((q["starts"], q["returning"], q["other"]), (2, 1, 1))

    def test_mixed_pools_and_order(self):
        rows = [row(0, pool=P), row(0, pool=Q, cycle=10001, strong=True), row(300, pool=P, strong=True),
                row(600, pool=Q, approved=True), row(900, pool=R, approved=True)]
        q = verify(rows)
        self.assertEqual((q["original"]["pools"], q["strong"]["pools"], q["added"]["pools"]), (1, 2, 1))
        self.assertEqual(q["strong"]["strict"], 0)
        self.assertEqual(q, verify(list(reversed(rows))))
        self.assertEqual(verify([])["strong"]["starts"], 0)

    def test_same_approval_across_selections(self):
        q = verify([row(0), row(400, strong=True), row(1200, strong=True), row(1400, approved=True)])
        self.assertEqual((q["shared"], q["displaced"]), (0, 1))
        self.assertEqual([q[k]["any_approval"] for k in ("original", "strong", "added")], [1, 1, 1])

    def test_tied_seconds_are_not_followups(self):
        # Deliberately adversarial prevalidated inputs, including ties that a history filter might remove.
        q = verify([row(0, cycle=3, approved=True), row(0, cycle=4, strong=True),
                    row(300, cycle=5), row(600, cycle=7, approved=True), row(600, cycle=6, veto=True)])
        self.assertEqual((q["original"]["starts"], q["strong"]["starts"]), (0, 1))
        self.assertEqual((q["strong"]["veto"], q["strong"]["approval"], q["strong"]["any_approval"]), (1, 0, 1))

    def test_randomized(self):
        for seed in range(SEEDS):
            with self.subTest(seed=seed):
                verify(random_rows(seed))


if __name__ == "__main__":
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    assert sys.version_info[:2] == (3, 12)
    assert sha256((HERE / "compare.py").read_bytes()).hexdigest() == PIN
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Challenges))
    if not result.wasSuccessful():
        sys.exit(1)
    report = dict(scope="Synthetic only", interpreter=sys.version.split()[0], compare_sha256=PIN,
                  challenge_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  groups=result.testsRun, random_fixtures=SEEDS, displacement=verify(shift()),
                  alternate_only=verify(alternative()))
    print(json.dumps(report, sort_keys=True, indent=2))
