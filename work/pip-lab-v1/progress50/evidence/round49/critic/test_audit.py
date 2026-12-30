"""Black-box feed challenges. No observation file, external clock or real identifiers."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


def encoded(obj):
    # Exact JSON equality, including False versus 0 and integers versus decimals.
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def identity(row):
    return row["asset"], row["pool"], row["principal"]


def partitions(groups):
    return [group["indices"] for group in groups]


def row(i, *, cycle=None, at=None, age="fixed", asset=1, pool=2, principal=500000,
        fee=30000, quote=False, approved=False):
    at = 100 + i*10 if at is None else at
    quote = quote or approved
    amount = principal if quote else None
    back = (principal+20000 if approved else principal-30000) if quote else None
    floor = principal - principal//20
    why = "approved" if approved else "cost" if quote else "route_safety"
    return dict(i=i, cycle=1+i if cycle is None else cycle, at=at, asset=asset, pool=pool,
                principal=principal, fee=fee, threshold=floor+fee*2,
                migration_at=90 if age=="fixed" else None if age is None else at-age,
                dex=True, confirmed=True, source=True,
                same_mint=True, same_pool=True, covered=True, migration=True, rug=quote,
                macro=approved, veto=not approved, quote=quote, amount=amount, back=back,
                ceiling=(back-floor)//2 if quote else None,
                quote_reason="verified" if quote else "safety", macro_reason=why, inferred=why,
                base="SOL", impact_kind="none", band="unknown", side="unknown",
                route_also=False, exit_skipped=False)


class AdversarialFeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT))
        try:
            cls.api = run_path(str(ROOT / "feed.py"))
        finally:
            sys.path.pop(0)

    def inspect(self, entries):
        original = encoded(entries)
        result = self.api["build"](entries)
        self.assertEqual(encoded(entries), original)
        self.assertEqual(encoded(result["rows"]), original)
        self.assertIs(type(result["version"]), int)
        self.assertEqual(result["version"], 1)
        groups = result["groups"]
        self.assertEqual([i for block in partitions(groups) for i in block], [r["i"] for r in entries])
        self.assertEqual(result["totals"]["rows"], len(entries))
        self.assertEqual(result["totals"]["groups"], len(groups))
        self.assertEqual(result["totals"]["joined"], len(entries)-len(groups))
        indexed = {r["i"]:r for r in entries}
        expected = {}
        for row in entries:
            expected.setdefault(identity(row),[]).append(row["i"])
        observed = {}
        for track in result["tracks"]:
            key = identity(track)
            self.assertNotIn(key,observed)
            observed[key] = [i for block in partitions(track["groups"]) for i in block]
        self.assertEqual(observed, expected)
        for collection in (groups, *(t["groups"] for t in result["tracks"])):
            for group in collection:
                indices = group["indices"]
                self.assertEqual((group["first"],group["last"],group["count"]),
                                 (indices[0],indices[-1],len(indices)))
                key = identity(indexed[indices[0]])
                self.assertTrue(all(identity(indexed[i]) == key for i in indices))
                pos = expected[key].index(indices[0])
                self.assertEqual(group["prior"],expected[key][pos-1] if pos else None)
                if len(indices) > 1:
                    self.assertEqual(group["state"],"veto")
                    self.assertFalse(group["changed"])
                    for left,right in zip(indices,indices[1:]):
                        a,b=indexed[left],indexed[right]
                        self.assertEqual(b["cycle"], a["cycle"]+1)
                        self.assertTrue(0 < b["at"]-a["at"] <=120)
        return result

    def reject(self, desc, entries):
        with self.subTest(problem=desc), self.assertRaises(ValueError):
            self.api["build"](entries)

    def test_continuous_and_sparse_time(self):
        for seconds,cycle,expected in ((1,2,[[0,1]]),(80,2,[[0,1]]),(80.001,2,[[0],[1]]),
                                       (120,2,[[0],[1]]),(120.001,2,[[0],[1]]),(10,3,[[0],[1]])):
            with self.subTest(seconds=seconds, cycle=cycle):
                result = self.inspect([row(0),row(1,at=100+seconds,cycle=cycle)])
                self.assertEqual(partitions(result["groups"]),expected)
        # At 120 seconds the original migration is necessarily stale. A fresh
        # replacement timestamp is a change, and must remain visible as well.
        fresh = self.inspect([row(0),row(1,at=220,age=5)])
        self.assertEqual(partitions(fresh["groups"]),[[0],[1]])
        simultaneous = self.inspect([row(0),row(1,at=100,cycle=1,asset=3,pool=4)])
        self.assertEqual(partitions(simultaneous["groups"]),[[0],[1]])
        for desc, records in (("clock reversal",[row(0),row(1,at=99)]),
                              ("duplicate asset/time",[row(0),row(1,at=100)]),
                              ("reversed input",[row(1),row(0)]),
                              ("reversed cycle",[row(0,cycle=3),row(1,cycle=2)]),
                              ("duplicate identity and cycle",[row(0),row(1,cycle=1)]),
                              ("duplicate ordinal",[row(0),row(0,cycle=2,at=101)])):
            self.reject(desc,records)

    def test_unrelated_interleaving(self):
        data = [row(0),row(1,cycle=1,asset=3,pool=4),row(2,cycle=2),
                row(3,cycle=2,asset=3,pool=4)]
        result = self.inspect(data)
        self.assertEqual(partitions(result["groups"]),[[0],[1],[2],[3]])
        self.assertEqual({identity(t):partitions(t["groups"]) for t in result["tracks"]},
                         {(1,2,500000):[[0,2]], (3,4,500000):[[1,3]]})

    def test_same_size_is_not_same_market(self):
        data = [row(0),row(1,asset=3,pool=4),row(2,principal=750000),row(3)]
        result = self.inspect(data)
        self.assertEqual(len(result["tracks"]),3)
        self.assertEqual(partitions(result["groups"]),[[0],[1],[2],[3]])
        self.assertEqual(result["groups"][-1]["prior"],0)
        self.assertIsNone(result["groups"][2]["prior"])

    def test_aba_fee_change(self):
        data = [row(i,fee=fee) for i,fee in enumerate((30000,20000,30000,30000,30000))]
        result = self.inspect(data)
        for groups in (result["groups"],result["tracks"][0]["groups"]):
            self.assertEqual(partitions(groups),[[0],[1],[2],[3,4]])
            self.assertTrue(groups[1]["changed"])
            self.assertTrue(groups[2]["changed"])
            self.assertFalse(groups[-1]["changed"])

    def test_return_to_prior_state_after_interleaving(self):
        data = [row(0),row(1,cycle=1,asset=3,pool=4),row(2,cycle=2,fee=20000),
                row(3,cycle=2,asset=3,pool=4),row(4,cycle=3),row(5,cycle=4),row(6,cycle=5)]
        result = self.inspect(data)
        track = next(t for t in result["tracks"] if t["asset"] == 1)
        self.assertEqual(partitions(track["groups"]),[[0],[2],[4],[5,6]])
        self.assertEqual([g["prior"] for g in track["groups"]],[None,0,2,4])
        self.assertEqual(partitions(result["groups"]),[[0],[1],[2],[3],[4],[5,6]])

    def test_times_are_observations_not_replacements(self):
        # Only at the third visit does the underlying migration time change.
        data=[row(0),row(1),row(2,age=29),row(3,age=39),row(4,age=49)]
        result=self.inspect(data)
        for groups in (result["groups"],result["tracks"][0]["groups"]):
            self.assertEqual(partitions(groups),[[0,1],[2],[3,4]])
            self.assertTrue(groups[1]["changed"])

    def test_usable_and_approved_always_visible(self):
        for kind in ("usable","approved"):
            with self.subTest(kind=kind):
                data=[row(i,quote=True,approved=kind=="approved") for i in range(3)]
                result=self.inspect(data)
                self.assertEqual(partitions(result["groups"]),[[0],[1],[2]])
                self.assertTrue(all(group["state"]==kind for group in result["groups"]))
                self.assertEqual(partitions(result["tracks"][0]["groups"]),[[0],[1],[2]])

    def test_stale_unknown_never_collapses(self):
        for age in (90.001,91,None):
            with self.subTest(age=age):
                data=[row(i,age=age) for i in range(3)]
                result=self.inspect(data)
                self.assertEqual(partitions(result["groups"]),[[0],[1],[2]])
                self.assertTrue(all(g["state"]=="unknown" for g in result["groups"]))
        self.assertEqual(partitions(self.inspect([row(0,age=80),row(1,age=90)])["groups"]),[[0,1]])

    def test_typed_and_alias_inputs(self):
        for field in ("i","asset","pool","cycle","principal","fee","threshold","at","migration_at"):
            self.reject(("boolean",field),[dict(row(0),**{field: True})])
        for field in ("dex","confirmed","source","same_mint","same_pool","covered","migration",
                      "rug","macro","veto","quote","route_also","exit_skipped"):
            self.reject(("flag",field),[dict(row(0),**{field:int(row(0)[field])})])
        for field in ("i","asset","pool","veto","macro","quote","at","migration_at","fee","ceiling"):
            changed=row(0)
            del changed[field]
            self.reject(("missing",field),[changed])
        self.reject("unrecognized field",[dict(row(0),accepted=True)])
        self.reject("prior id reused as pool",[dict(row(0),pool=1)])

    def test_edits_cannot_rewrite_input(self):
        data = [row(0),row(1),row(2)]
        original = deepcopy(data)
        output = self.inspect(data)
        expected = deepcopy(output)
        output["rows"][0]["fee"] = -1
        self.assertEqual(data,original)
        output["groups"][0]["indices"].clear()
        self.assertEqual(output["tracks"],expected["tracks"])
        self.assertEqual(self.inspect(data),expected)
        result=self.inspect(data)
        data[1].clear()
        self.assertEqual(result,expected)


if __name__ == "__main__":
    unittest.main()
