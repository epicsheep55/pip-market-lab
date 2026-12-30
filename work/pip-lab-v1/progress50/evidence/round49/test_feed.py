"""Blind structural properties and exact fictional example. No observed statuses."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parent
fiction = run_path(str(HERE/"fiction.py"))
feed = run_path(str(HERE/"feed.py"))
reconstruct = run_path(str(HERE/"calculator/audit.py"))["validate"]
contract = run_path(str(HERE/"progress_bars/audit.py"))["check"]
row, build = fiction["row"], feed["build"]


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def groups(seq):
    return [g["indices"] for g in seq]


def scenario(symbols):
    """Construct from a status alphabet independent of the grouping code."""
    inputs, tracks, eligible = [], {}, []
    cycle = 0
    for i, code in enumerate(symbols):
        name = "B" if code == "B" else "A"
        members = tracks.setdefault(name, [])
        eligible.append(code in "ABC" and (not members or symbols[members[-1]] == code))
        members.append(i)
        if code != "B" or symbols[i-1] == "B":
            cycle += 1
        choice = dict(A={}, B=dict(asset=3, pool=4), C=dict(fee=20000),
                      X=dict(status="missing"), Q=dict(status="usable", back=470000),
                      P=dict(status="approved", back=540000))[code]
        inputs.append(row(i,cycle,at=1000 + 2*i,**choice))

    def expected(indices):
        # A group boundary is absent only between two independently eligible letters.
        parts = []
        for j, i in enumerate(indices):
            p = indices[j-1] if j else None
            if (p is not None and eligible[p] and eligible[i] and symbols[p] == symbols[i]
                    and inputs[i]["cycle"] - inputs[p]["cycle"] == 1):
                parts[-1].append(i)
            else:
                parts.append([i])
        return parts
    return inputs, expected(list(range(len(inputs)))), [expected(t) for t in tracks.values()]


class FeedTests(unittest.TestCase):
    def test_enumerated_partitions(self):
        for letters in product("ABCXQP", repeat=4):
            code = "A" + "".join(letters)
            rows, expected, by_key = scenario(code)
            model = build(rows)
            self.assertEqual(groups(model["groups"]), expected, code)
            self.assertEqual([groups(t["groups"]) for t in model["tracks"]], by_key, code)
            self.assertEqual(packed(model["rows"]), packed(rows))

    def test_fictional_global_and_filtered_counts(self):
        x = fiction["example"]()
        self.assertIs(x["fictional"], True)
        m = x["model"]
        self.assertEqual(m["totals"], dict(rows=30,groups=26,joined=4))
        self.assertEqual([len(track["groups"]) for track in m["tracks"]],[13,3,1,4])
        self.assertEqual([g["indices"] for g in m["groups"] if g["count"] > 1],
                         [[10,11],[20,21],[22,23],[28,29]])
        self.assertEqual(groups(m["tracks"][0]["groups"])[:3], [[0,2,4],[6],[8,10,11]])
        self.assertEqual(packed(m), packed(feed["from_bytes"](packed(m["rows"]))))
        self.assertIsNone(reconstruct(m))
        self.assertIsNone(contract(m))

    def test_caption_and_independent_signals(self):
        m = fiction["example"]()["model"]
        cards = {g["first"]:g for g in m["groups"]}
        self.assertEqual(cards[6]["state"], "changed")
        self.assertIn("impact_kind", cards[6]["changed"])
        self.assertEqual(cards[7]["state"], "unknown")
        self.assertEqual(cards[12]["state"], "usable")
        self.assertIn("quote", cards[12]["changed"])
        self.assertEqual(cards[13]["changed"], [])
        self.assertEqual(set(cards[14]["changed"]), {"back","ceiling"})
        self.assertEqual(cards[15]["state"], "approved")
        self.assertTrue(m["rows"][15]["quote"])
        self.assertEqual(cards[16]["changed"], [])
        self.assertIn("quote", cards[17]["changed"])
        self.assertEqual(set(cards[18]["changed"]), {"fee","threshold"})
        self.assertIsNone(cards[19]["prior"])
        self.assertEqual(cards[20]["prior"], 18)
        self.assertEqual(cards[24]["changed"], ["freshness"])
        self.assertEqual(cards[24]["state"], "unknown")
        self.assertEqual(set(cards[27]["changed"]), {"freshness","migration_at"})

    def test_untrusted_columns_rejected_even_on_repeat(self):
        source = [row(0,1), row(1,2)]
        for k in source[1]:
            case = deepcopy(source)
            del case[1][k]
            with self.subTest(missing=k), self.assertRaises(ValueError):
                build(case)
        for k, v in [("extra",None),("fee",True),("at",False),("at",2**53),
                     ("cycle",2**53),("migration_at",float("nan")),("band",{}),
                     ("principal","500000"),("asset",True),("veto",1),("quote_reason","unknown")]:
            case = deepcopy(source)
            case[1][k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                build(case)

    def test_direct_and_byte_paths_keep_order(self):
        example = [row(0,1), row(1,2)]
        raw = packed(example)
        changed = [raw.replace(b'"i":0',b'"i":0,"i":0',1),
                   raw.replace(b"1000.125", b"1000.125000000000000000001"),
                   raw.replace(b"1000.125", b"1000125e-3"),
                   raw.replace(b"1000.125", b'"1000.125"'), packed(example[::-1])]
        for blob in changed:
            self.assertNotEqual(blob,raw)
            with self.assertRaises(ValueError):
                feed["from_bytes"](blob)

    def test_freshness_boundary_and_absent_clocks(self):
        rs = [row(0,1,at=1001),row(1,2,at=1088.125),row(2,3,at=1088.125001),
              row(3,4,at=1090,migration_at=None),row(4,5,at=1091,migration_at=None)]
        m = build(rs)
        self.assertEqual(groups(m["groups"]),[[0,1],[2],[3],[4]])
        self.assertEqual([g["state"] for g in m["groups"]],["veto","unknown","unknown","unknown"])
        self.assertEqual(set(m["groups"][2]["changed"]),{"migration_at","freshness"})
        reconstruct(m)
        contract(m)

    def test_incomplete_price_records_never_group(self):
        reasons = ("no_quote","unverified","invalid","missing","unavailable","malformed","timeout",
                   "expired","deferred","throttled","availability","cooldown","http")
        for label in reasons:
            rs=[row(i,i+1) for i in range(2)]
            for item in rs:
                item.update(quote_reason=label,macro_reason="route_"+label,inferred="route_"+label)
            with self.subTest(label=label):
                self.assertEqual([g["state"] for g in build(rs)["groups"]],["unknown","unknown"])

    def test_interleaving_cannot_cross_a_changed_key(self):
        seq=[row(0,1),row(1,1,3,4,at=1001),row(2,2,status="impact"),
             row(3,2,3,4,at=1005),row(4,3),row(5,3,3,4,at=1009)]
        model = build(seq)
        self.assertEqual(groups(model["tracks"][0]["groups"]), [[0],[2],[4]])
        self.assertEqual(groups(model["tracks"][1]["groups"]), [[1,3,5]])
        self.assertEqual(groups(model["groups"]), [[i] for i in range(6)])

    def test_no_aliases_even_across_views(self):
        raw = [row(0,1),row(1,2),row(2,3,status="impact")]
        m = build(raw)
        m["groups"][0]["indices"].append(42)
        m["groups"][1]["changed"].append("changed")
        m["rows"][0]["cycle"] = 17
        self.assertEqual(raw[0]["cycle"],1)
        self.assertNotIn(42,m["tracks"][0]["groups"][0]["indices"])
        self.assertNotIn("changed",m["tracks"][0]["groups"][1]["changed"])

    def test_monitoring_gap_does_not_restart_evidence(self):
        rs = [row(0,1),row(1,4),row(2,5),row(3,6,at=1170,migration_at=1160)]
        m = build(rs)
        self.assertEqual(groups(m["groups"]),[[0],[1,2],[3]])
        self.assertEqual(m["groups"][-1]["changed"], ["migration_at"])
        self.assertEqual(m["groups"][1]["prior"], 0)
        self.assertEqual(m["groups"][-1]["prior"], 2)


if __name__ == "__main__":
    unittest.main()
