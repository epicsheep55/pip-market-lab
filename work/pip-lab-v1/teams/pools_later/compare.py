"""Check independent ledgers, anonymous repeat counts, funding and both reversal treatments."""
import sys,math
from fractions import Fraction
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parent))
import later as s

def get(file):
    return s.read(s.HERE/file)

def money(text):
    n=Fraction(text)*1000000
    assert n.denominator==1
    return int(n)

def run():
    seal=s.freeze("verify")
    supp=get("Supplement.json")
    assert seal==supp["seal"]
    actual=supp["results"]
    independent=get("verify/Overlap.json")
    critic=get("critic/Funding.json")
    counts=Counter()
    recalls=Counter()
    summaries={}
    for asset in ("pools","assets"):
        ours=actual["overlap"][asset]
        theirs=independent["groups"][asset]
        for a,b in (("all_unique","distinct"),("new_only","new"),("prior_unique","earlier"),("unique","later"),
                    ("prior_repeated_distinct","overlap"),("prior_repeated_starts","repeated_starts"),("common","shared_later")):
            assert ours[a]==theirs[b]
        for name in ("opening","late"):
            assert ours[name+"_vs_same_prior"]==next(x["common"] for x in theirs["pairs"]
                if {x["a"],x["b"]}=={name+"_later",name+"_original"})
        counts["membership_checks"]+=1
    for name in ("opening","late"):
        assert s.sha(s.HERE/(name+".json"))==supp["inputs"][name]
        assert s.sha(s.HERE/"verify"/(name+".json"))==independent["files"][name]
        lead=get(name+".json")
        assert seal==lead["seal"]
        v=get("verify/"+name+".json")["data"]
        assert v["clock"]["break_seconds"]==115 and v["clock"]["unused_seconds"]==55
        assert lead["context"]["archive_events"]==sum(v["full_tags"].values())
        for a,b in (("visible","preselection"),("all_five","eligible"),("chosen","selected"),("old_rank","prior_leader_rank")):
            assert lead["context"][a]==v["counts"][b]
        quality=Counter()
        for grp in v["counts"]["quality"]:
            quality.update(grp)
        quality["usable"]=quality.pop("valid")
        assert quality==lead["context"]["quality"]
        for row,key,field in zip(v["admission"],("minimum_required","profile_required","ticket_required"),
                                 ("required_floor_usd","required_old_floor_usd","required_ticket_usd"),strict=True):
            assert not row["fit"] and lead["admission"][key]==math.ceil(Fraction(row["required_exact"]))
            fractional=Fraction(critic[name][field])*1000000
            assert lead["admission"][key]==math.ceil(fractional)
            counts["admission"]+=1
        assert v["admission"][-1]["reverse"]==lead["admission"]["minimum_immediate_receipt"]
        assert v["passive_per_ticket"]==money(critic[name]["fee_free_passive_change_usd"])
        for group in lead["dated"]:
            profile="october" if group["rate"]==5080 else "new"
            original=next(x for x in v["funding"] if x["setup"]==profile and x["cut"]==group["haircut_bps"])
            assert original["purchases"]==group["bought"]
            for a in group["attempts"]:
                b=next(z for z in original["slots"] if z["rank"]==a["rank"])
                assert (b["target"],b["reserve"],b["bridge_if_new"],b["target_only"])==(
                    a["target"],a["reserve"],a["bridge_if_new"],a["target_only_reserve"])
                assert b["bridge"]==a["bridge_if_new"]*a["bridge_needed"]
                assert (b["status"]=="purchased")==a["bought"]
                counts["dated_checks"]+=1
        for x in lead["immediate"]:
            a=next(y for y in v["reverse"] if y["rank"]==x["rank"] and x["haircut_bps"]==y["cut"])
            assert x["minimum"]==a["required"] and x["rounded_screen"]==a["rounded"]
            for left,right in (("unchanged","unchanged"),("post_buy","post_purchase")):
                assert x[left]["reuse_change"]+620000==a[right]["net_after_network"]
                assert x[left]["meets_floor"]==a[right]["passed"] and x[left]["meets_rounded"]==a[right]["rounded_passed"]
                assert x[left]["meets_floor"]==(x[left]["receipt"]>=money(critic[name]["reverse_minimum_usd"]))
                counts["immediate_checks"]+=1
        for group in actual[name]["cohorts"]:
            ref=next(x for x in independent["impact"][name] if (x["setup"],x["policy"],x["cut"])==
                     (group["setup"],group["rule"],group["cut"]))
            for a,b in (("shared","repeat"),("unique","other")):
                assert all(group[a][k]==ref[b][k] for k in ("starts","closed","net"))
                counts["cohorts"]+=1
        for scenario in lead["conditional"]:
            cut=scenario["haircut_bps"]
            assert next(x["states"] for x in v["liquidation"] if x["cut"]==cut)==scenario["lot_coverage"]
            for case in scenario["cases"]:
                key=lambda x: (x["setup"],x["cut"],x["coverage"])==(scenario["setup"],cut,case["cover"])
                alt=next(x for x in v["pairs"] if key(x))
                d=case["advantage"]
                for a,b in (("matched","priced"),("known_advantage","observed"),("total_advantage","difference"),("without_best","without_best")):
                    assert d[a]==alt[b]
                counts["paired"]+=1
                for role in ("clock","separate"):
                    a=case[role]["ledger"]
                    b=next(x for x in v["portfolios"] if key(x) and x["policy"]==role)
                    aux=next(x for x in v["checks"] if key(x) and x["policy"]==role)
                    for i,j in (("entries","purchases"),("closed","sold"),("unresolved","open"),("cash","cash"),("paid","paid"),
                                ("locked","locked"),("open_debit","open_debits"),("recovered","received"),
                                ("net_closed","closed_change"),("terminal","terminal")):
                        assert a[i]==b[j]
                    assert a["passive_sol"]==a["entries"]*v["passive_per_ticket"]
                    counts["ledgers"]+=1
                    for r,w,check in zip(case[role]["rows"],b["slots"],aux["checks"],strict=True):
                        assert r["rank"]==w["rank"]==check["rank"]
                        assert r["status"]=={"sold":"sold","missing_sale":"unresolved_sale","missing_check":"unresolved_check"}[w["outcome"]]
                        assert r["paid"]==w["basis"] and r["bridge"]+r["target"]==w["locked"]
                        assert r["signal"]==w["request"] and r["due"]==w["deadline"]
                        assert r.get("missing_at")==check.get("missing_at") and r.get("signal_change")==check.get("signal_change")
                        assert r["gaps"]==check["gaps"]
                        assert r["recovered"]==w.get("received") and r["change"]==w.get("after") and r.get("sale_fee")==w.get("exit_fee")
                        if w["trigger"] is not None:
                            assert {"profit":"gain","deadline":"calendar","stop":"stop"}[r["reason"]]==w["trigger"]
                        if r["status"]=="sold":
                            assert r["recovered"]+r["sale_fee"]==w["gross_usd"]
                        counts["ranked"]+=1
                        counts[r["status"]]+=1
        base=lead["conditional"][1]["cases"][0]
        assert lead["conditional"][1]["setup"]=="reuse" and lead["conditional"][1]["haircut_bps"]==75 and base["cover"]=="strict"
        led=base["separate"]["ledger"]
        for row in base["separate"]["rows"]:
            if row["change"] is None:
                recalls["unknown"]+=1
            else:
                recalls["profitable" if row["change"]>0 else "loss" if row["change"]<0 else "flat"]+=1
        summaries[name]=dict(known_cash=led["cash"],terminal=led["terminal"],
                             needed_net_to_tie_cash=8000000-led["cash"] if led["unresolved"] else None,
                             best_model_after_both_fees=max(x["post_buy"]["reuse_change"]+620000 for x in lead["immediate"]),
                             best_unchanged_after_both_fees=max(x["unchanged"]["reuse_change"]+620000 for x in lead["immediate"]))
    assert counts["ranked"]==96 and counts["ledgers"]==32 and sum(recalls.values())==6
    return dict(method=s.sha(Path(__file__)),seal=seal,supplement=s.sha(s.HERE/"Supplement.json"),
                verifier=s.sha(s.HERE/"verify/Overlap.json"),critic=s.sha(s.HERE/"critic/Funding.json"),
                matched=counts,strict_reuse_standard=recalls,all_six_repeated=recalls["profitable"]==6,
                best_possible_wins=recalls["profitable"]+recalls["unknown"],summary=summaries)
if __name__=="__main__":
    output=run()
    print(s.put("Match.json",output))
