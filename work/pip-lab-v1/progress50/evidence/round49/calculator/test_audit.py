"""Synthetic reconstruction and corruption checks. No recorded market data."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


audit = run_path(str(Path(__file__).with_name("audit.py")))
validate = audit["validate"]


def row(i, cycle, at, **changes):
    return dict(i=i, asset=1, pool=2, principal=500000, cycle=cycle, at=at, migration_at=90,
                dex=True, confirmed=True, source=True, same_mint=True, same_pool=True, covered=True,
                migration=False, rug=True, macro=False, veto=True, quote=False, quote_reason="impact",
                macro_reason="market", inferred="market", base="USDC", impact_kind="above", band="1to2",
                side="sale", route_also=False, exit_skipped=False, fee=1000, amount=None, back=None,
                threshold=477000, ceiling=None) | changes


def group(indices, prior=None, changed=(), state="veto"):
    return dict(first=indices[0], last=indices[-1], indices=indices, count=len(indices), prior=prior,
                changed=list(changed), state=state)


def interleaved():
    rows = [row(0, 1, 100), row(1, 1, 105, principal=750000, threshold=714500), row(2, 2, 110),
            row(3, 3, 125, side="buy", band="2to5"), row(4, 4, 130), row(5, 5, 140), row(6, 6, 160)]
    groups = [group([0]), group([1]), group([2], 0), group([3], 2, ("side","band"), "changed"),
              group([4], 3, ("band","side"), "changed"), group([5,6], 4)]
    tracks = [dict(asset=1, pool=2, principal=500000, groups=[group([0,2]), *deepcopy(groups[3:])]),
              dict(asset=1, pool=2, principal=750000, groups=[group([1])])]
    return dict(version=1, rows=rows, groups=groups, tracks=tracks, totals=dict(rows=7, groups=6, joined=1))


def pair():
    return dict(version=1, rows=[row(0, 1, 100), row(1, 2, 110)], groups=[group([0,1])],
                tracks=[dict(asset=1, pool=2, principal=500000, groups=[group([0,1])])],
                totals=dict(rows=2, groups=1, joined=1))


class DisplayTests(TestCase):
    def check(self, model, valid=False):
        saved = deepcopy(model)
        if valid:
            self.assertIsNone(validate(model))
        else:
            with self.assertRaises(ValueError):
                validate(model)
        self.assertEqual(saved, model)

    def test_interleaved_order_and_prior_key(self):
        self.check(interleaved(), True)
        self.check(pair(), True)
        x = interleaved()
        x["groups"][2]["prior"] = 1
        self.check(x)
        x = interleaved()
        x["tracks"][0]["groups"][1]["prior"] = 0
        self.check(x)

    def test_both_partitions_must_be_exact(self):
        for target in ("global", "track"):
            for bad in ([5], [5,5], [6,5], [5,7], [5,6,6]):
                x = interleaved()
                groups = x["groups"] if target == "global" else x["tracks"][0]["groups"]
                groups[-1] = group(bad, 4)
                with self.subTest(target=target, bad=bad):
                    self.check(x)
        x = interleaved()
        x["groups"][:3] = [group([0,2]), group([1])]
        x["totals"].update(groups=5, joined=2)
        self.check(x)

    def test_do_not_skip_an_intervening_change(self):
        x = interleaved()
        x["tracks"][0]["groups"] = [group([0,2,4,5,6])]
        self.check(x)
        x = interleaved()
        x["tracks"][0]["groups"][1:3] = [group([3,4], 2)]
        self.check(x)

    def test_invalid_labels_and_metadata(self):
        for name, bad in (("state","approved"), ("state","usable"), ("state","other"), ("count",True),
                          ("last",True), ("first",False), ("prior",0), ("indices",[0,True])):
            x = pair()
            x["groups"][0][name] = bad
            self.check(x)
        for field in ("rows", "groups", "joined"):
            x = pair()
            x["totals"][field] = True
            self.check(x)

    def test_track_identity_order_and_multiplicity(self):
        for name, value in (("asset",True), ("asset",7), ("pool",8), ("principal",750000)):
            x = interleaved()
            x["tracks"][0][name] = value
            self.check(x)
        for bad in ([0], [1,0], [0,0], [0,1,1]):
            x = interleaved()
            x["tracks"] = [x["tracks"][i] for i in bad]
            self.check(x)

    def test_approval_usable_and_unverified_cannot_hide_in_veto(self):
        for changes in (dict(veto=False, migration=True, macro=True), dict(quote=True), dict(veto=1),
                        dict(veto=False), dict(migration_at=None), dict(migration_at=111), dict(migration_at=1),
                        *(dict.fromkeys([f], False) for f in audit["FLAGS"])):
            x = pair()
            for r in x["rows"]:
                r.update(changes)
            with self.subTest(changes=changes):
                self.check(x)

    def test_clock_and_cycle_edges(self):
        for changes in (dict(at=100), dict(at=99), dict(at=220.000001), dict(cycle=1), dict(cycle=3),
                        dict(migration_at=91), dict(fee=1000.0), dict(fee=True), dict(at=True)):
            x = pair()
            x["rows"][1].update(changes)
            self.check(x)
        x = pair()
        x["rows"][1]["at"] = 180
        self.check(x, True)
        x["rows"][1]["at"] = 180.000001
        self.check(x)

    def test_unique_change_labels(self):
        x = interleaved()
        x["tracks"][0]["groups"][1]["changed"].reverse()
        self.check(x, True)
        for bad in ([], ["band"], ["side","band","band"], ["side","band","cycle"]):
            x = interleaved()
            x["groups"][3]["changed"] = bad
            self.check(x)

    def test_unknown_fresh_stale_transitions(self):
        x = pair()
        x["rows"][0]["migration_at"] = None
        x["rows"][1].update(at=200, migration_at=90)
        x["groups"] = [group([0], state="unknown"), group([1], 0, ("migration_at","freshness"), "unknown")]
        x["tracks"][0]["groups"] = deepcopy(x["groups"])
        x["totals"].update(groups=2, joined=0)
        self.check(x, True)
        x["groups"][1]["changed"].remove("freshness")
        self.check(x)
        x["rows"][0]["migration_at"] = 90
        x["groups"] = [group([0]), group([1], 0, ("freshness",), "unknown")]
        x["tracks"][0]["groups"] = deepcopy(x["groups"])
        self.check(x, True)

    def test_join_gap_exact_limit_separately(self):
        # A 120-second pair sharing a fixed migration time would also fail freshness.
        # Check the independent spacing comparison without claiming a usable group.
        rows = [row(0, 1, 100), row(1, 2, 220)]
        rows[0]["migration_at"] = rows[1]["migration_at"] = None
        self.assertIsNone(audit["_check_join"](rows, 0, 1))
        rows[1]["at"] = 220.000001
        with self.assertRaisesRegex(ValueError, "gap"):
            audit["_check_join"](rows, 0, 1)


if __name__ == "__main__":
    main()
