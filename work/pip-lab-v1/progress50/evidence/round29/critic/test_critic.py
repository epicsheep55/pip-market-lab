"""One public interface, synthetic bytes only. Never import scanner inputs."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import discovery
from examples import sample, pack, review

PUBLISHED = BASE.parent / "round25" / "Status.json"
PRIOR = "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178"
AT = 201000


def fingerprint():
    return hashlib.sha256(PUBLISHED.read_bytes()).hexdigest()


class DiscoveryCritic(unittest.TestCase):
    def counters(self, output, synthetic):
        self.assertIs(output["synthetic"], synthetic)
        for flag in ("live_authority", "price_pair", "costs_verified"):
            self.assertIs(output[flag], False, flag)
        self.assertIs(type(output["verified_trades"]), int)
        self.assertEqual(output["verified_trades"], 0)
        if synthetic:
            self.assertNotIn("gone", output)

    def setUp(self):
        self.assertEqual(fingerprint(), PRIOR)
        self.status_before = deepcopy(discovery.status())
        self.counters(self.status_before, False)
        self.assertEqual((self.status_before["gone"], self.status_before["n"]), (1, 4))
        self.assertIsNone(self.status_before["accepted_index"])

    def tearDown(self):
        self.assertEqual(discovery.status(), self.status_before)
        self.assertEqual(fingerprint(), PRIOR)

    def refused(self, label, snapshot, signoff, at=AT):
        with self.subTest(label=label), self.assertRaises(ValueError):
            discovery.exercise(snapshot, signoff, at)

    def result(self, snapshot, signoff, at=AT):
        output = discovery.exercise(pack(snapshot), pack(signoff), at)
        self.counters(output, True)
        return output

    def test_official(self):
        obj = discovery.status()
        obj.update(gone=4, verified_trades=100, live_authority=True, price_pair=True)
        for args, kwargs in [((pack(sample()),), {}), ((), {"accepted_index": 1}),
                             ((), {"synthetic": False, "gone": 4})]:
            with self.subTest(kwargs=kwargs), self.assertRaises(TypeError):
                discovery.status(*args, **kwargs)

    def test_types_and_repeated_json_keys(self):
        data = sample()
        signoff = review(data, AT)
        a, b = pack(data), pack(signoff)
        for i, bad in enumerate((None, True, 3.5, "201000", -1, AT + 1)):
            self.refused("clock_" + str(i), a, b, bad)
        for label, payload in (("empty", b""), ("array", b"[]"), ("utf8", b"\xff"),
                               ("mapping", data), ("null", b"null"), ("text", "{}")):
            self.refused("snapshot_" + label, payload, b)
            self.refused("review_" + label, a, payload)
        for field in (b"kind", b"ki\\u006ed"):
            duplicate = b'{"' + field + b'":"retained",'
            self.refused("repeated_snapshot_" + field.decode(), duplicate + a[1:], b)
            self.refused("repeated_review_" + field.decode(), a, duplicate + b[1:])

    def test_claims(self):
        data = sample()
        signoff = review(data, AT)
        for key, value in (("live_authority", True), ("verified_trades", 100),
                           ("gone", 4), ("price_pair", True), ("costs_verified", True),
                           ("kind", "retained"), ("kind", "historical"), ("retained", True)):
            bad = dict(data, **{key: value})
            self.refused("caller_review_" + key, pack(data), pack(dict(signoff, **{key:value})))
            self.refused("caller_data_" + key, pack(bad), pack(review(bad, AT)))

    def test_expiring_first(self):
        data = sample()
        for when in (AT, 228000):
            with self.subTest(at=when):
                out = self.result(data, review(data, when), when)
                self.assertIs(out["matched"], True)
                self.assertIs(out["expired"], False)
                self.assertEqual((out["first"], out["accepted_index"]), (0, 0))
        when = 228001
        expired = review(data, when, expired=True)
        out = self.result(data, expired, when)
        self.assertIs(out["matched"], False)
        self.assertIs(out["expired"], True)
        self.assertEqual(out["first"], 0)
        self.assertIsNone(out["accepted_index"])
        for name, claimed in (
            ("replace", review(data, when, [1])), ("resurrect", review(data, when)),
            ("conceal", review(data, when, [])), ("reorder", review(data, when, [1,0])),
            ("old", review(data, 228000)), ("duplicate", review(data, when, [1,1])),
            ("relabel", dict(expired, accepted_index=1, asset=3, pool=4))):
            self.refused(name, pack(data), pack(claimed), when)

    def test_contamination(self):
        data = sample()
        second = deepcopy(data)
        # Same number of matching scans. Different identities must still require review.
        second["rows"][0].update(asset=7, pool=8)
        self.refused("prior_review", pack(second), pack(review(data, AT)))
        self.refused("future_review", pack(data), pack(review(second, AT)))
        current = review(second, AT)
        stale = dict(review(data, AT), snapshot_sha256=current["snapshot_sha256"])
        self.refused("retargeted_prior_review", pack(second), pack(stale))
        altered = deepcopy(data)
        altered["kind"] = "retained"
        attest = review(altered, AT)
        attest["kind"] = "retained"
        self.refused("paired_retained_assertion", pack(altered), pack(attest))
        # Neither a changed first identity nor a stale second identity may be ignored.
        prior_second = deepcopy(data)
        prior_second["rows"][1].update(asset=5, pool=6)
        self.refused("nonwinner_edit", pack(prior_second), pack(review(data, AT)))

    def test_snapshot_invariants(self):
        for key, values in (
            ("complete", (False,1)), ("reference_only", (False,1)),
            ("disarmed_before", (False,1)), ("disarmed_after", (False,1)),
            ("no_rotation", (False,1)), ("unreadable", (1,False)),
            ("start_ms", (True,140001)), ("end_ms", (195000,False)),
            ("captured_ms", (198999,201001)), ("kind", ("Synthetic",None))):
            for value in values:
                bad = dict(sample(), **{key:value})
                self.refused((key,value), pack(bad), pack(review(bad,AT)))
        for key, value in (
            ("first", False), ("accepted_index", False), ("matching", [False, True]),
            ("rejected", False), ("expired", 0), ("count", 2.0), ("asset", True),
            ("pool", 100), ("cycle", 11), ("at_ms", 195000),
            ("matching", [0, 0]), ("first", 1), ("snapshot_sha256", PRIOR)):
            self.refused((key,value), pack(sample()), pack(dict(review(sample(),AT), **{key:value})))

    def test_order_and_identity(self):
        for name, update in (
             ("asset_cycle", dict(asset=1,cycle=10)),
             ("asset_time", dict(asset=1,at_ms=140000,market_ms=139000,migration_ms=138000)),
             ("duplicate_index", dict(i=0)), ("skipped_index",dict(i=2)),
             ("reversed_cycle", dict(cycle=9)), ("bool_cycle",dict(cycle=True)),
             ("old_time",dict(at_ms=139999,market_ms=139000,migration_ms=138000)),
             ("end_exclusive",dict(at_ms=199000)),
             ("bad_asset",dict(asset=True)), ("bad_pool",dict(pool=4.0)),
             ("new_field",dict(verified=True)), ("bad_index", dict(i=True))):
            bad = sample()
            bad["rows"][1].update(update)
            self.refused(name, pack(bad), pack(review(bad,AT)))
        for reset in (False,True):
            bad=sample()
            bad["rows"].reverse()
            if reset:
                for n,row in enumerate(bad["rows"]):
                    row["i"]=n
            self.refused(("reverse",reset), pack(bad), pack(review(bad,AT)))

    def test_vote_corruption(self):
        for name, replacement in (
            ("missing", lambda v: v[:-1]), ("more", lambda v: v + [v[-1]]),
            ("duplicate", lambda v: [v[1],v[1],v[2]]),
            ("unfamiliar", lambda v: [dict(v[0],agent="ADMIN"),*v[1:]]),
            ("claim",lambda v: [dict(v[0],approved=True),*v[1:]]),
            ("bool_vote",lambda v: [dict(v[0],vote=True),*v[1:]]),
            ("nonvote",lambda v: [dict(v[0],vote="APPROVED"),*v[1:]])):
            bad=sample()
            row=bad["rows"][0]
            row["votes"]=replacement(row["votes"])
            self.refused(name,pack(bad),pack(review(bad,AT)))
        for n in range(3):
            bad=sample()
            bad["rows"][0]["votes"][n]["vote"]="NO"
            self.refused(("overturn_no",n),pack(bad),pack(review(bad,AT)))
            out=self.result(bad,review(bad,AT,[1]))
            self.assertEqual((out["first"],out["accepted_index"]),(1,1))

    def test_market_forgery(self):
        for key, value in (("dex","wrong"),("same_mint",False),("same_pool",False),
            ("source",False),("covered",False),("confirmed",False),("veto",True),
            ("pool",1),("migration_ms",None),("market_ms",None),
            ("migration_ms",140001),("market_ms",140001)):
            bad=sample()
            bad["rows"][0][key]=value
            self.refused((key,value),pack(bad),pack(review(bad,AT)))
        for key in ("source","confirmed","same_mint","same_pool","covered","veto"):
            bad=sample()
            bad["rows"][0][key]=int(bad["rows"][0][key])
            self.refused(("numeric",key),pack(bad),pack(review(bad,AT)))
        bad=sample()
        for row in bad["rows"]:
            row["veto"]=True
        out=self.result(bad,review(bad,AT,[]))
        self.assertIs(out["matched"],False)
        self.assertIsNone(out["first"])
        self.assertIsNone(out["accepted_index"])
        self.assertIs(out["expired"],False)


if __name__ == "__main__":
    unittest.main()
