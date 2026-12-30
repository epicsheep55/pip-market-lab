"""Local replay and focused invariant tests for PIP-250. Does not write results."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import pilot
from pilot import canonical, run
from sample import T, pair, build, example


def unit(t=T, previous=None, market=None, price=None):
    row, proof = pair(t=t)
    row.update(market or {})
    proof.update(price or {})
    return run(*build([row], [proof], t), memory=canonical(previous["memory"]) if previous else None)


class Checks(unittest.TestCase):
    def test_pins(self):
        self.assertEqual(sys.version_info[:2], (3, 12))
        for name, digest in json.loads((ROOT / "Freeze.json").read_bytes()).items():
            self.assertEqual(sha256((ROOT / name).read_bytes()).hexdigest(), digest, name)

    def test_history(self):
        raw = pilot.HISTORY.read_bytes()
        one, three = run(raw), run(raw, workers=3)
        self.assertEqual(canonical(one), canonical(three))
        self.assertEqual(canonical(one), (ROOT / "Historical.json").read_bytes())
        self.assertEqual(canonical(pilot.compact(one)), (ROOT / "Summary.json").read_bytes())
        self.assertEqual(canonical(one), (ROOT / "first/Historical.json").read_bytes())
        self.assertEqual(one["counts"]["missing_observations"], 20)
        self.assertEqual(one["upstream"]["unavailable_individually"], 409)
        self.assertEqual(len(one["queue"]), 6)
        self.assertEqual(sum(x["ambiguous_symbol"] for x in one["queue"]), 5)
        self.assertEqual(one["comparisons"], [])
        self.assertEqual(run(raw, memory=canonical(one["memory"]))["holds"], {"replay": 20})
        with self.assertRaises(ValueError):
            run(raw + b"\n")

    def test_archive_even_if_supplied_with_invented_proof(self):
        raw = pilot.HISTORY.read_bytes()
        attachment = []
        for r in json.loads(raw)["shortlist"]:
            _, p = pair(t=1_798_501_783_551)
            p.update({k: r[k] for k in ("mint", "pool", "quote")})
            attachment.append(p)
        invented = canonical(dict(snapshot_sha256=pilot.PIN, proofs=attachment))
        result = run(raw, invented)
        self.assertEqual(result["comparisons"], [])
        self.assertTrue(all(r["margin_micro"] is None and "missing_observation" in r["blockers"]
                            for r in result["audit"]))

    def test_example(self):
        for name, content in example().items():
            self.assertEqual(content, (ROOT / "examples" / name).read_bytes())
        data = json.loads(example()["Decision.json"])
        self.assertEqual(data["counts"]["comparable"], 2)
        self.assertEqual(data["counts"]["requestable"], 6)
        self.assertEqual(data["counts"]["requests"], 5)
        self.assertEqual(data["orders"], 0)
        self.assertIsNone(data["realized_net_micro"])

    def test_probe_boundaries(self):
        cases = [
            ({"observation_ms": T-60_001}, {}, "stale_catalog"),
            ({"observation_ms": None}, {}, "missing_observation"),
            ({"received_ms": T-2_001}, {}, "catalog_order"),
            ({"received_ms": True}, {}, "missing_receipt"),
            ({"received_ms": T+1}, {}, "future_catalog"),
            ({"observation_ms": T-20_000, "received_ms": T-19_999}, {"buy_ms": T-15_001}, "stale_proof"),
            ({}, {"sell_received_ms": T+1}, "future_proof"),
            ({}, {"sell_received_ms": T-501}, "proof_order"),
            ({}, {"buy_ms": T-1_501}, "proof_order"),
            ({}, {"sell_ms": None}, "missing_proof_time"),
            ({}, {"mint": "S2"}, "wrong_route"),
            ({}, {"quote": "WSOL"}, "wrong_route"),
            ({}, {"verified_identity": 1}, "unverified_identity"),
            ({}, {"all_costs": False}, "incomplete_costs"),
            ({}, {"buy_cost_micro": True}, "amounts"),
            ({}, {"locked_micro": -1}, "amounts"),
            ({}, {"sell_cost_micro": None}, "amounts"),
            ({}, {"ticket_micro": 619_999}, "ticket"),
            ({}, {"minimum_micro": 620_001}, "minimum"),
            ({}, {"buy_depth_micro": 619_999}, "depth"),
            ({}, {"sell_depth_units": 99}, "depth"),
            ({}, {"bought_units": 99}, "quantity"),
            ({}, {"locked_micro": 179_001}, "first_outlay"),
            ({}, {"sale_micro": 615_799}, "friction"),
        ]
        for row, proof, expected in cases:
            with self.subTest(row=row, proof=proof):
                result = unit(market=row, price=proof)
                self.assertFalse(result["comparisons"])
                self.assertIn(expected, result["queue"][0]["blockers"])
                if expected not in ("first_outlay", "friction"):
                    self.assertIsNone(result["queue"][0]["margin_micro"])

    def test_equal_limits(self):
        info = unit(market={"observation_ms": T-60_000, "received_ms": T-15_000},
                    price={"buy_ms": T-15_000, "sell_received_ms": T, "locked_micro": 179_000,
                           "sale_micro": 615_800, "buy_depth_micro": 620_000, "minimum_micro": 620_000})
        c = info["comparisons"][0]
        self.assertEqual((c["margin_micro"], c["first_outlay_micro"]), (-6_200, 800_000))
        self.assertEqual(info["approvals"], 0)

    def test_duplicate_and_missing_proof(self):
        row, proof = pair()
        snapshot, attachment = build([row], [proof, proof])
        self.assertEqual(run(snapshot, attachment)["blockers"], {"duplicate_proof": 1})
        self.assertEqual(run(snapshot)["blockers"], {"missing_proof": 1})
        info = run(*build([row], [dict(proof, pool="P2")]))
        self.assertEqual(info["counts"]["orphan_proofs"], 1)
        self.assertEqual(info["blockers"], {"missing_proof": 1})
        self.assertEqual(run(*build([row, row], [proof]))["excluded"], {"duplicate_pool": 2})

    def test_routes(self):
        r, p = pair()
        rival = dict(r, tvl="9999999", pool="P2")
        outcome = run(*build([r, rival], [p]))
        self.assertEqual(outcome["excluded"], {"alternate_pool": 1})
        self.assertEqual(outcome["comparisons"][0]["pool"], r["pool"])
        self.assertEqual(run(*build([r, dict(rival, symbol="Other")], [p]))["excluded"], {"conflict": 2})
        r2 = dict(rival, mint="S2", symbol=r["symbol"].lower())
        self.assertEqual(run(*build([r, r2], []))["counts"]["ambiguous"], 2)

    def test_memory_carries_across_route(self):
        start = unit()
        later = unit(T+299_999, start, {"pool": "P9"}, {"pool": "P9"})
        self.assertEqual(later["holds"], {"cooldown": 1})
        self.assertEqual(later["memory"]["entries"]["S1"]["nominated_ms"], T)
        exact = unit(T+300_000, later)
        self.assertEqual(len(exact["comparisons"]), 1)
        unchanged = unit(T+300_000, exact, price={"sale_micro": 690_000})
        self.assertEqual(unchanged["holds"], {"replay": 1})
        with self.assertRaises(ValueError):
            unit(T, later)

    def test_untimed_repeat_watermark(self):
        first = unit()
        cutoff = T+300_000
        second = unit(cutoff, first, {"observation_ms": None, "received_ms": None})
        self.assertEqual(second["memory"]["entries"]["S1"]["through_ms"], cutoff)
        for gap in (-1, 0, 1):
            third = unit(cutoff+3000, second, {"observation_ms": cutoff+gap})
            self.assertEqual(len(third["comparisons"]), int(gap > 0))

    def test_permutations(self):
        for seed in range(20):
            rng = random.Random(seed)
            rows, proofs = [], []
            for i in range(1, 110):
                r, p = pair(i)
                r["quote"] = p["quote"] = rng.choice(["USDC", "USDC", "WSOL", "USDT"])
                r["tvl"] = str(rng.choice([10000, 20000, 30000]))
                r["volume_24h"] = str(rng.choice([1000, 12345, 12346]))
                rows.append(r)
                if i % 2:
                    proofs.append(p)
            start = run(*build(rows, proofs))
            rng.shuffle(rows)
            rng.shuffle(proofs)
            other = run(*build(rows, proofs), workers=3)
            for key in ("memory", "audit", "queue", "comparisons", "counts", "blockers"):
                self.assertEqual(start[key], other[key])
            self.assertTrue(all(n <= 4 for n in Counter(c["quote"] for c in start["queue"]).values()))

    def test_precision(self):
        # The last decimal place breaks this tie. Floating-point sorting would lose it.
        rows = [dict(pair(i)[0], tvl="10000", volume_24h=f"1000.00000000000000000{i}") for i in range(1, 4)]
        self.assertEqual(run(*build(rows, []))["queue"][0]["mint"], "S3")

    def test_fail_closed(self):
        r, p = pair()
        data, proof = build([r], [p])
        for bad in (b"{}", b'{"mode":"synthetic","mode":"historical"}', b'{"n":NaN}', b'{"n":1.1}'):
            with self.assertRaises(ValueError):
                run(bad)
        for kw in (dict(workers=True), dict(workers=2), dict(memory=b"{}")):
            with self.assertRaises(ValueError):
                run(data, proof, **kw)
        with self.assertRaises(ValueError):
            run(data+b" ", proof)
        with self.assertRaises(ValueError):
            run(*build([dict(r, user="unexpected")], [p]))

    def test_cli(self):
        def invoke(*args):
            return subprocess.run([sys.executable, "-B", "-I", "-S", str(ROOT / "pilot.py"), *args],
                                  capture_output=True, timeout=15)
        for switches, file in [((), "Summary.json"), (("--workers", "3", "--view", "full"), "Historical.json")]:
            cmd = invoke(*switches)
            self.assertEqual(cmd.returncode, 0)
            self.assertEqual(cmd.stdout.strip(), (ROOT / file).read_bytes())
        for path in ("../other.json", "https://example.invalid/no.json", "examples/Decision.json"):
            self.assertEqual(invoke("--synthetic", path).returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
