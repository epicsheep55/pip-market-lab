"""In-memory release fixtures. Never write fake records or call a release reader."""
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from counts import InvalidAggregate, combine, validate
from examples import A, B, POOL, independent, many, method, prices, row
from verify import CLOCK, PIN, digest, encode, verify_design, verify_release
import verify

READY = CLOCK[-1][1] + 3630


def block(i, result):
    start, end = CLOCK[i]
    return dict(pin=PIN, index=i, start=start, end=end, through=end+3600, result=result)


def fake_summary(n, skip=()):
    files = {}
    total, parts = None, []
    for i in range(n+1):
        if i in skip:
            parts.append(None)
            continue
        result = independent(many() if i != 2 else {}, audit={"duplicate": i+1})
        item = encode(block(i, result))
        files[f"Block-{i}.json"] = item
        if i > 0:
            parts.append(digest(item))
            total = method.plus(total, result) if total is not None else deepcopy(result)
    end = dict(pin=PIN, count=n, parts=parts, missing=list(skip), total=total)
    files[f"Summary-{n}.json"] = encode(end)
    return files, end


def synthetic_visits(seed):
    r = random.Random(seed)
    visits = {}
    for p in range(21):
        pool = (str(p), *POOL[1:])
        seq = []
        for j, t in enumerate((0, 80, 901, 1000, 2700, 3350, 4400, 7200, 10500, 12000)):
            t += r.choice((0, 0, 10))
            seq.append(row(A+t, cycle=j+1, pool=pool, approved=r.random() < .56, clean=r.random() > .1,
                           qty=r.choice((98, 100, 100, 100, 104)), mark=r.randrange(930,1150),
                           age=r.choice((2, 80, 3, 91)), rate=r.choice((1, 1, 1, .9995, None)),
                           back=r.randrange(570000, 840000), fee=r.choice((3000, 2000, 3994.5)),
                           principal=r.choice((420000, 620000, 700000, 700000, 820000)),
                           decimals=r.choice((6, 6, 6, 7, None))))
        if p % 5 == 0:
            seq.insert(3, dict(seq[2], cycle=300))
        visits[pool] = seq
    return visits


class Releases(unittest.TestCase):
    def refuse(self, files, name, value, now=READY):
        payload = value if isinstance(value, bytes) else encode(value)
        fake = {**files, name: payload}
        with self.assertRaises(InvalidAggregate):
            verify_release(name, digest(payload), fake.get, now)

    def test_design_clock_and_canonical_bytes(self):
        verify_design()
        for i in range(7):
            b = block(i, independent({}))
            f, t = f"Block-{i}.json", CLOCK[i][1]+3630
            data = encode(b)
            proof = verify_release(f, digest(data), {f: data}.get, t)
            self.assertEqual(proof["parts"], [digest(data)])
            self.refuse({}, f, data, t-0.001)
            self.refuse({}, f, dict(b, through=b["through"]+1))
            self.refuse({}, f, dict(b, index=bool(i)))
            self.refuse({}, f, dict(b, pin="a"*64))
            self.refuse({}, f, data[:-1])
            self.refuse({}, f, b'{"index":0,'+data[1:])
            with self.assertRaises(InvalidAggregate):
                verify_release(f, "0"*64, {f:data}.get, READY)

    def test_refused_paths_and_premature_read(self):
        def trap(_):
            raise AssertionError("should refuse before attempting any read")
        for name in ("Block-7.json", "Summary-1.json", "Block-01.json", "../Block-1.json", "notes"):
            with self.assertRaises(InvalidAggregate):
                verify_release(name, "1"*64, trap, READY)
        for name in ("Block-0.json", "Summary-3.json", "Summary-6.json"):
            with self.assertRaises(InvalidAggregate):
                verify_release(name, "1"*64, trap, 0)

    def test_in_memory_proof_write(self):
        # All release and proof bytes stay in memory. The sealed files are checked in the design test.
        f = "Block-0.json"
        release = encode(block(0, independent({})))
        saved = {}
        target = verify.HERE / ("Checked-"+f)

        class ProofFile(io.BytesIO):
            def __exit__(inner, *args):
                saved[target] = inner.getvalue()
                super().__exit__(*args)

        def exclusive_write(path, mode):
            self.assertEqual((path, mode), (target, "xb"))
            self.assertNotIn(path, saved)
            return ProofFile()

        fake = lambda p: saved.get(p) if p == target else b"synthetic verifier"
        with patch.object(verify, "verify_design"), patch.object(verify, "load", {f:release}.get), \
             patch.object(verify, "read_file", fake), patch.object(verify.time, "time", return_value=READY), \
             patch.object(Path, "open", exclusive_write), redirect_stdout(io.StringIO()):
            verify.run([f, digest(release)])
            self.assertFalse(saved)
            verify.run([f, digest(release), "--save"])
            verify.run([f, digest(release), "--save"])
            self.assertEqual(json.loads(saved[target])["sha256"], digest(release))
            saved[target] = b"mismatch"
            with self.assertRaises(InvalidAggregate):
                verify.run([f, digest(release), "--save"])
            self.assertEqual(saved[target], b"mismatch")

    def test_setup_monotonicity_and_anchor_guards(self):
        result = independent({POOL: [row(), row(A+1000, back=630000, mark=1007)]})
        # Every affected histogram reconciles independently, but a higher cost cannot create cash.
        k = result["quarter"]
        for mode in ("first", "all"):
            d = k[mode]
            d["none"], d["target"] = d["target"], d["none"]
        with self.assertRaisesRegex(InvalidAggregate, "monotonicity"):
            validate(result)
        result = independent({POOL: [row(clean=False)]})
        for mode in ("first", "all"):
            result["later"][mode]["match"] = dict(absent=1)
        with self.assertRaisesRegex(InvalidAggregate, "anchor guard"):
            validate(result)

    def test_actual_counts_recomputed_on_synthetic_populations(self):
        cases = []
        combined = None
        for seed in range(8):
            visits = synthetic_visits(seed)
            result = method.summary(prices, visits, A, B, Counter())
            self.assertEqual(result, independent(visits))
            validate(result)
            cases.append(result)
            combined = result if combined is None else method.plus(combined, result)
        self.assertEqual(combine(cases), combined)
        validate(combined)

    def test_forged_marginals(self):
        original = independent(many())
        # Reissue each corrupt block with its own digest so integrity alone cannot reject it.
        for key, value in (("pools", 1), ("entries", 3), ("approvals", True), ("retained", -1),
                           ("audit", {"not_a_public_label": 1}), ("extra", 1)):
            self.refuse({}, "Block-0.json", block(0, dict(original, **{key: value})))
        for key, value in (("largest", 3), ("distinct", 0), ("endpoints", 3)):
            obj = deepcopy(original)
            obj["quarter"][key] = value
            self.refuse({}, "Block-0.json", block(0, obj))
        for key, value in (("chart", {"p10": 2}), ("quantity", {"same": 2}),
                           ("decimals", {"both": 2}), ("sale_time", {"inside": 2}),
                           ("match", {"paired": 2}), ("chart", {"unknown": 2})):
            obj = deepcopy(original)
            obj["quarter"]["first"][key] = value
            self.refuse({}, "Block-0.json", block(0, obj))
        for field, counts in (("cash", {"over": 2}), ("eligible", {"over": 2}),
                              ("gain", {"over": 2}), ("exact", {"over": 2}),
                              ("matched_lots", {"same_over": 2}), ("lots", {"more_over": 2}),
                              ("input", {"screen": True, "different": 1})):
            obj = deepcopy(original)
            d = obj["quarter"]
            d["first"]["none"][field] = counts
            # Do not send a deliberately invalid bool through the producer's numeric reducer.
            if field != "input":
                d["all"] = method.plus(d["first"], d["repeat"])
            self.refuse({}, "Block-0.json", block(0, obj))

    def test_combined_and_missing(self):
        for n in (3, 6):
            for missing in ((), (2,), tuple(range(1, n+1))):
                files, end = fake_summary(n, missing)
                f = f"Summary-{n}.json"
                self.assertEqual(verify_release(f, digest(files[f]), files.get, READY)["missing"], list(missing))
                self.refuse(files, f, dict(end, missing=[0, *missing]))
                self.refuse(files, f, dict(end, count=n+1))
                self.refuse(files, f, dict(end, total=independent({})))
                swaps = [digest(files["Block-0.json"]), *end["parts"][1:]]
                self.refuse(files, f, dict(end, parts=swaps))
                if missing:
                    files["Block-2.json"] = encode(block(2, independent({})))
                    self.refuse(files, f, end)
                else:
                    for failure in ("summed_maximum", "include_discovery", "swap_parts", "omit_part"):
                        obj = deepcopy(end)
                        if failure == "summed_maximum":
                            obj["total"]["quarter"]["largest"] *= 2
                        elif failure == "include_discovery":
                            obj["total"] = method.plus(obj["total"], independent(many()))
                        elif failure == "swap_parts":
                            obj["parts"].reverse()
                        else:
                            del obj["parts"][-1]
                        self.refuse(files, f, obj)


if __name__ == "__main__":
    unittest.main(verbosity=2)
