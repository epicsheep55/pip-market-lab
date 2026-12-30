"""Compare lead and independent files only, and attribute changes without changing any decisions."""
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import sha, HERE, read, put
import supplement

def get(name):
    return read(HERE/name)
def usd(f):
    amount=Decimal(f)*10**6
    assert amount==int(amount)
    return int(amount)

def compare():
    counter=Counter()
    extra=get("Supplement.json")
    assert extra["seal"]==supplement.seal("verify")
    verify=get("verify/After.json")
    for h,value in verify["digests"].items():
        assert sha(HERE/"verify"/h)==value
    overlap=get("verify/Overlap.json")
    assert overlap["source"]==sha(HERE/"verify/identity_check.py")
    assert get("verify/SupplementSeal.json")["check"]["method"]==sha(HERE/"verify/supplement.py")
    for term in ("pools","assets"):
        assert extra["results"]["overlap"][term]["unique"]==overlap["aggregate"]["distinct_"+term]
        assert extra["results"]["overlap"][term]["common"]==overlap["aggregate"]["shared_"+term]
        counter["overlap_measures"]+=1
    summary={}
    for sample in ("opening","late"):
        z=get(sample+".json")
        assert z["seal"]==sha(HERE/"Seal.json")
        alt=get("verify/"+sample+".json")["data"]
        check=get("verify/Extras-"+sample+".json")
        rev=get("verify/Reverse-"+sample+".json")
        assert check["seal"]==rev["seal"]==sha(HERE/"verify/SupplementSeal.json")
        for key,other in (("visible","preselection"),("all_five","eligible"),("chosen","selected"),("old_rank","prior_leader_rank")):
            assert z["context"][key]==alt["counts"][other]
        assert z["context"]["eligible_events"]==sum(alt["counts"]["tags"].values())
        truth=Counter()
        for rank in alt["counts"]["quality"]:
            truth.update(rank)
        truth["usable"]=truth.pop("valid")
        assert dict(truth)==z["context"]["quality"]
        for key,case in zip(("minimum_required","profile_required","ticket_required"),alt["admission"],strict=True):
            assert z["admission"][key]==int(case["required_exact"])
            assert not case["fit"]
            counter["provisional"]+=1
        assert z["admission"]["minimum_immediate_receipt"]==alt["admission"][-1]["reverse"]
        assert z["admission"]["stop_possible"]=={
            a:alt["admission"][-1]["stop_possible"][b] for a,b in (
                ("reuse","reuse"),("target_165","target"),("target_170","extended"),
                ("target_165_and_bridge","both"),("target_170_and_bridge","extended_both"))}
        money=get("critic/October.json")[sample]
        for dated in extra["results"][sample]["dated"]:
            comparison=money["October" if dated["rate"]==5080 else "December"]
            for i,attempt in enumerate(dated["attempts"]):
                assert attempt["target"]==usd(comparison["target_usd"])
                assert attempt["bridge_if_new"]==usd(comparison["bridge_usd"])
                assert attempt["reserve"]==usd(comparison["both_new"]["estimated_reserve_usd"][i])
                assert attempt["target_only_reserve"]==usd(comparison["existing_bridge_new_targets"]["estimated_reserve_usd"][i])
                counter["dated_reserve_pairs"]+=1
            assert dated["hypothetical_fits"]==comparison["both_new"]["purchases"]
        numeric=extra["results"][sample]["immediate"]
        reverse_summary=[]
        for cut in (75,150):
            for state,which in (("unchanged","unchanged"),("post_buy","post_purchase")):
                units=[]
                for item in numeric:
                    if item["haircut_bps"]!=cut:
                        continue
                    original=next(q[which] for q in rev["rows"] if q["cut"]==cut and q["rank"]==item["rank"])
                    row=item[state]
                    assert row["state"]=="priced"
                    assert row["reuse_change"]+620000==original["net_after_network"]
                    assert row["meets_floor"]==original["passed"]
                    assert row["meets_rounded"]==(row["receipt"]>=599600)
                    assert row["meets_floor"]==(row["reuse_change"]>=-31000)
                    assert item["minimum"]-row["receipt"]==-31000-row["reuse_change"]
                    counter["immediate_reversals"]+=1
                    units.append(row["reuse_change"]+620000)
                reverse_summary.append(dict(cut=cut,state=state,matched=len(units),best_net=max(units),
                                            min_shortfall=589000-max(units),passes=sum(x>=589000 for x in units),
                                            reuse_portfolio=8000000+sum(units)-620000*len(units)))
        settings={}
        for scenario in z["conditional"]:
            cut,setup=scenario["haircut_bps"],scenario["setup"]
            expected=next(v["summary"] for v in check["coverage"] if v["cut"]==cut)
            assert expected==scenario["lot_coverage"]
            for case in scenario["cases"]:
                cover=case["cover"]
                def key(a):
                    return (a["cut"],a["setup"],a["coverage"])==(cut,setup,cover)
                comp=next(x for x in alt["pairs"] if key(x))
                assert comp["difference"]==case["advantage"]["total_advantage"]
                assert comp["without_best"]==case["advantage"]["without_best"]
                counter["paired"]+=1
                for rule in ("clock","separate"):
                    account=next(x for x in alt["portfolios"] if key(x) and x["policy"]==rule)
                    ledger=case[rule]["ledger"]
                    for a,b in (("entries","purchases"),("closed","sold"),("unresolved","open"),
                                ("locked","locked"),("open_debit","open_debits"),("paid","paid"),
                                ("cash","cash"),("recovered","received"),("net_closed","closed_change"),
                                ("terminal","terminal")):
                        assert ledger[a]==account[b],(sample,cut,setup,cover,rule,a)
                    assert ledger["passive_sol"]==account["purchases"]*alt["passive_per_ticket"]
                    counter["accounts"]+=1
                    if cover=="strict":
                        settings[cut,setup,rule]=ledger
                    for a,b in zip(case[rule]["rows"],account["slots"],strict=True):
                        assert a["rank"]==b["rank"]
                        assert a["status"]=={"sold":"sold","missing_check":"unresolved_check",
                                             "missing_sale":"unresolved_sale"}[b["outcome"]]
                        assert a["signal"]==b["request"] and a["due"]==b["deadline"]
                        assert a["bridge"]+a["target"]==b["locked"] and a["paid"]==b["basis"]
                        assert a["change"]==b.get("after") and a["recovered"]==b.get("received")
                        assert a.get("sale_fee")==b.get("exit_fee") and sum(a["gaps"].values())==b["gaps"]
                        if a["status"]!="unresolved_check":
                            assert {"deadline":"calendar","profit":"gain","stop":"stop"}[a["reason"]]==b["trigger"]
                        extra_check=next(v for v in check["signals"] if key(v) and v["policy"]==rule and v["rank"]==a["rank"])
                        for attr in ("target","bridge","signal_change","missing_at"):
                            assert extra_check.get(attr)==a.get(attr)
                        counter["slots"]+=1
                        counter[a["status"]]+=1
        attribution=[]
        for cut in (75,150):
            for rule in ("clock","separate"):
                new=settings[cut,"new",rule]
                old=settings[cut,"reuse",rule]
                if new["complete"] and old["complete"]:
                    timing=new["before_deposits"]-old["change"]
                    diff=new["change"]-old["change"]
                    assert diff==timing-new["locked"]
                else:
                    timing=diff=None
                attribution.append(dict(cut=cut,policy=rule,deposit_debit=new["locked"],
                                        timing_effect_before_deposits=timing,new_minus_reuse=diff))
        summary[sample]=dict(reverse=reverse_summary,setup_attribution=attribution)
    assert counter["accounts"]==32 and counter["slots"]==96 and counter["immediate_reversals"]==24
    return dict(method=sha(Path(__file__)),verification=sha(HERE/"verify/After.json"),
                supplement=sha(HERE/"Supplement.json"),checks=dict(counter),derived=summary)

if __name__=="__main__":
    result=compare()
    print(result["checks"])
    print(put("Match.json",result))
