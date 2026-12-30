"""Offline controls for two source-derived vote functions and the observer."""
import copy
import itertools
import json
import unittest
from diagnostic import canonical, compare, result, roles, scenario, sidecar, SCENARIOS
from fixture import NOW, aggregate, calculate, events, read_offline


class DiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = read_offline()
        cls.cases = {k: scenario(cls.lib, k) for k in SCENARIOS}

    def pair(self):
        return copy.deepcopy(self.cases["ten_signers"]["ballots"])

    def test_shared_sample_has_distinct_functions(self):
        base = self.cases["ten_signers"]
        self.assertEqual(base["votes"], ["YES", "YES"])
        overlap = base["comparison"]
        self.assertEqual(overlap["relation"], "shared_primitives")
        self.assertIs(overlap["independent_evidence"],False)
        self.assertTrue(overlap["affirmative_pair"])
        self.assertEqual(overlap["shared_fields"], ["flow_at", "flow_wallets"])
        self.assertEqual(len(overlap["shared_samples"]), 1)
        self.assertEqual(overlap["shared_samples"][0]["shared_primitives"],
                         ["event_time", "side", "signer_group", "usd"])

    def test_one_label_change_moves_both(self):
        a,b = events(),events(merged=True)
        self.assertEqual(len(a),10)
        self.assertEqual([i for i,(x,y) in enumerate(zip(a,b)) if x!=y],[2])
        b[2][1]["tx_from_address"] = a[2][1]["tx_from_address"]
        self.assertEqual(a,b)
        one,two = [self.cases[k]["metrics"] for k in ("ten_signers","nine_signers")]
        for k in ("whale_net_usd","buy_share_pct","wash_pct","volume_5m","volume_median_5m",
                  "volume_windows","buys_5m","sells_5m","observed_at","flow_at"):
            self.assertEqual(one[k],two[k])
        self.assertEqual([one["whale_wallets"],two["whale_wallets"]], [3,2])
        self.assertEqual([one["flow_wallets"],two["flow_wallets"]], [10,9])
        self.assertAlmostEqual(one["whale_dominance_pct"],100/3)
        self.assertAlmostEqual(two["whale_dominance_pct"],200/3)
        self.assertAlmostEqual(one["buy_share_pct"],90000/1300)
        self.assertEqual(one["whale_net_usd"],750)
        self.assertEqual(two["wash_pct"],0)
        self.assertEqual(self.cases["nine_signers"]["votes"], ["NO","NO"])
        self.assertFalse(self.cases["nine_signers"]["comparison"]["affirmative_pair"])

    def test_small_buyer_merge_holds_large_buyer_fields_fixed(self):
        small=self.cases["nine_small_merge"]
        base=self.cases["ten_signers"]
        self.assertEqual(small["votes"],["YES","NO"])
        changed=[k for k,v in small["metrics"].items() if v!=base["metrics"][k]]
        self.assertEqual(changed,["flow_wallets"])

    def test_each_vote_separately_falsifiable(self):
        for name in ("issuer_excluded","one_under_floor"):
            self.assertEqual(self.cases[name]["votes"],["NO","YES"])
        for name in ("dex_below_1_5x","low_dex_buy_share"):
            self.assertEqual(self.cases[name]["votes"],["YES","NO"])
            self.assertEqual(self.cases[name]["confidence"],[68,70])

    def test_missing_distinguished_from_failed_threshold(self):
        for k in ("no_events","four_events","old_sample"):
            self.assertEqual(self.cases[k]["votes"],["NO","NO"])
            self.assertEqual(self.cases[k]["confidence"],[0,0])
            self.assertFalse(self.cases[k]["comparison"]["affirmative_pair"])
            self.assertIsNone(self.cases[k]["metrics"]["flow_at"])
        for k in ("stale_dex","future_dex","two_prior_windows"):
            self.assertEqual(self.cases[k]["confidence"],[68,0])
        self.assertEqual(self.cases["age_120"]["votes"],["YES","YES"])

    def test_early_returns_and_selected_windows_only(self):
        fields,reported,samples=calculate(self.lib,dex_time=NOW-121,windows=2)
        ballot,reads=reported[1]
        self.assertNotIn("flow_wallets",reads)
        self.assertNotIn("volume_5m",reads)
        self.assertNotIn("volume_windows",reads)
        row=sidecar(self.lib,self.lib.MARKET,"short",ballot,reads,fields,samples)
        self.assertEqual([x["family"] for x in row["inputs"]],["dex_current","dex_prior"])
        self.assertEqual([x["status"] for x in row["inputs"]],["stale","insufficient_windows"])
        twelve=self.cases["twelve_prior_windows_supplied"]
        self.assertEqual(twelve["metrics"]["volume_windows"],11)
        selected=twelve["ballots"][1]["inputs"][2]["event_times"]
        self.assertEqual(selected,list(range(NOW-3300,NOW,300)))
        self.assertTrue(twelve["comparison"]["affirmative_pair"])

    def test_repeated_event_ids_rejected_at_fixture_boundary(self):
        rows=events()
        with self.assertRaises(ValueError):
            aggregate(self.lib,rows+[rows[0]])

    def test_permuting_synthetic_row_order_preserves_aggregates(self):
        rows=events()
        expected=aggregate(self.lib,rows)
        for tail in itertools.permutations(rows[-4:]):
            self.assertEqual(aggregate(self.lib,rows[:-4]+list(tail)),expected)

    def test_stable_ids_have_roster_specific_labels(self):
        lib=self.lib
        for roster in (lib.ORIGINAL,lib.MARKET):
            self.assertEqual(len(roles(lib,roster)),12)
            self.assertNotIn("SCOUT",roles(lib,roster))
            self.assertEqual(canonical(lib,roster,"Smart Money"),"WHALE_TRACKER")
            self.assertEqual(canonical(lib,roster,"Volume Flow"),"VOLUME_ANALYST")
        self.assertEqual(canonical(lib,lib.MARKET,"Price strength"),"X_SENTIMENT")
        self.assertEqual(canonical(lib,lib.MARKET,"Pool stability"),"TG_SCANNER")
        self.assertEqual(canonical(lib,lib.MARKET,"Holder stability"),"DEV_WATCHER")
        for roster, label in (("?", "Smart Money"),(lib.ORIGINAL,"Price strength"),
                              (lib.MARKET,"X Sentiment"),(lib.MARKET,"SMART_MONEY")):
            with self.assertRaises(ValueError):
                canonical(lib,roster,label)

    def test_same_agent_alias_cannot_become_second_support(self):
        fields,votes,samples=calculate(self.lib)
        vote,reads=votes[0]
        untouched=copy.deepcopy(vote)
        a=sidecar(self.lib,self.lib.MARKET,"single",vote,reads,fields,samples)
        b=sidecar(self.lib,self.lib.MARKET,"single",dict(vote,agent="Smart Money"),reads,fields,samples)
        report=compare(a,b,self.lib)
        self.assertEqual(report["relation"],"same_agent_or_display_alias")
        self.assertFalse(report["affirmative_pair"])
        self.assertEqual(vote,untouched)
        self.assertEqual(set(vote),{"agent","vote","reason","confidence"})
        self.assertFalse(compare(a,dict(a,canonical="Smart Money"),self.lib)["affirmative_pair"])

    def test_different_campaigns_or_faults_cannot_share_support(self):
        for k,v in (("scope","another pool"),("roster",self.lib.ORIGINAL),
                    ("instance","another cycle"),("at",NOW-1),("worker_fault",True),
                    ("vote","NO"),("inputs",[]),("inputs",[None]),("label","Smart Money"),
                    ("confidence",True),("confidence",-1)):
            a,b=self.pair()
            b[k]=v
            self.assertFalse(compare(a,b,self.lib)["affirmative_pair"])

    def test_different_samples_do_not_prove_independence(self):
        a,_=self.pair()
        fields,votes,samples=calculate(self.lib,tiny=True)
        vote,reads=votes[1]
        b=sidecar(self.lib,self.lib.MARKET,"ten_signers",vote,reads,fields,samples)
        self.assertEqual(a["inputs"][0]["event_times"],b["inputs"][0]["event_times"])
        self.assertNotEqual(a["inputs"][0]["sample_ref"],b["inputs"][0]["sample_ref"])
        report=compare(a,b,self.lib)
        self.assertEqual(report["relation"],"same_family_link_unknown")
        self.assertIsNone(report["independent_evidence"])

    def test_mismatched_source_for_same_sample_fails_closed(self):
        a,b=self.pair()
        b["inputs"][0]["source"]="conflicting provider label"
        self.assertEqual(compare(a,b,self.lib)["relation"],"conflicting_provenance")
        self.assertFalse(compare(a,b,self.lib)["affirmative_pair"])

    def test_untrusted_present_label_and_stale_clock(self):
        for t in (NOW+1,NOW-121,True,float("nan"),float("inf"),"yesterday"):
            a,b=self.pair()
            for item in (a,b):
                item["inputs"][0]["event_times"]=[t]*10
            self.assertFalse(compare(a,b,self.lib)["affirmative_pair"])

    def test_invalid_baseline_and_missing_fields(self):
        for stamps in ([NOW-600,NOW-300],[NOW-901,NOW-602,NOW-300],
                       [NOW-3301,NOW-600,NOW-300],[NOW-900,NOW-600,NOW-299]):
            a,b=self.pair()
            b["inputs"][2]["event_times"]=stamps
            self.assertFalse(compare(a,b,self.lib)["affirmative_pair"])
        for k,v in (("missing_fields",["flow_at"]),("status","missing"),
                    ("sample_ref",None),("primitives",["unrecognized"])):
            a,b=self.pair()
            b["inputs"][0][k]=v
            self.assertFalse(compare(a,b,self.lib)["affirmative_pair"])

    def test_strict_json_and_no_source_identifiers(self):
        blob=json.dumps(result(self.lib),allow_nan=False)
        for key in ("tx_from_address","tx_hash","issuer-fixture","actor-","event-0"):
            self.assertNotIn(key,blob)

    def test_no_signer_data_even_with_large_dex_numbers(self):
        fields,observations,_=calculate(self.lib,omit=True,dex=1_000_000,buys=600,sells=400)
        self.assertEqual(fields["volume_windows"],3)
        self.assertIsNone(fields["flow_wallets"])
        self.assertEqual([(v["vote"],v["confidence"]) for v,_ in observations],[("NO",0),("NO",0)])

    def test_disguised_field_omission_cannot_claim_independent_support(self):
        a,b=self.pair()
        b["inputs"][0]["fields"].remove("flow_wallets")
        self.assertEqual(compare(a,b,self.lib)["relation"],"unknown")


if __name__ == "__main__":
    unittest.main(verbosity=2)
