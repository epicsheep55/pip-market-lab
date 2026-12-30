"""Reconcile independent results, prices, costs, reported values and local references."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import re
import sys
from urllib.parse import unquote

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import additional as ext
import route_check as a
V=HERE/"verify"


def usd(value):
    prefix="+" if value>0 else "−" if value<0 else ""
    return prefix+"$"+f"{abs(value)//a.MICRO}.{abs(value)%a.MICRO:06d}" if value else "$0"


def report(lead,costs):
    lines=(HERE/"README.md").read_text(encoding="utf-8").splitlines()
    rows=[[s.strip() for s in line.strip("|").split("|")] for line in lines if line.startswith("|")]
    assert len(rows)==31
    for i,symbol in enumerate(a.SYMBOLS):
        sizes=[str(lead["periods"][phase]["assets"][symbol]["starts"]) for phase in a.PHASES]
        assert rows[2+i]==[symbol,*sizes,"$"+costs["sale_minima"][symbol]["sale_usd"]]
    assert rows[9][1:3]==[f"**{lead['periods'][phase]['starts']}**" for phase in a.PHASES]
    for c,phase in enumerate(a.PHASES,1):
        primary=lead["periods"][phase]
        lower=primary["cases"]["lower"]
        standard=primary["cases"]["standard"]
        assert [r[c] for r in rows[12:18]]==list(map(usd,(
            0,primary["before_charges"],lower["net"],lower["trim_net"],lower["sol"],standard["net"])))
    for i,rate in enumerate(a.LAMPORTS):
        fixed="$"+f"{D(lead['network_examples'][str(rate)]['fixed_at_60'])/a.MICRO:.6f}"
        changes=[usd(costs["periods"][p]["scenarios"][str(rate)]["net"]) for p in a.PHASES]
        assert rows[28+i][0].startswith(f"{rate:,} ") and rows[28+i][1:]==[fixed,*changes]
    ticks=[r["spread"] for snapshot in lead["field"] for r in snapshot["items"].values()]
    assert len(ticks)==14 and all(t["display_covers_ticket"] for t in ticks)
    assert max(D(t[k]) for t in ticks for k in ("buy_vs_mid_bp","sell_vs_mid_bp")).quantize(D(".01"))==D("2.78")
    detailed=[r for p in lead["periods"].values() for r in p["assets"].values() if "full_filter_count" in r]
    assert sum(r["full_filter_count"] for r in detailed)==98 and sum(r["below_minimum_quantity"] for r in detailed)==41
    assert sum(r["exact_model_lot_step"] for r in detailed)==0
    assert min(D(r[k][0]) for p in lead["periods"].values() for r in [p["proxy_SOL_price"]] for k in r)==D("62.22")
    assert sum(p["positive_months"] for p in lead["periods"].values())==7
    return dict(pair_table_numbers=23,return_table_numbers=12,variable_fee_table_numbers=12,
                displayed_pair_checks=len(ticks),full_filter_sales=98,too_small_model_quantity=41)


def compare():
    assert ext.seal("check")==a.read(HERE/"Costs.json")["seal"]
    replay=a.read(V/"Comparison.json")
    assert not replay["differences"] and replay["fields_compared"]=={"Evidence.json":366,"Costs.json":105}
    for file,h in replay["sha256"].items():
        assert a.digest((HERE if file in ("Evidence.json","Costs.json") else V)/file)==h
    for record,which,output,key in (("Receipt","Before","Calculation","calculation"),
                                     ("SupplementReceipt","SupplementBefore","Supplement","result")):
        receipt=a.read(V/(record+".json"))
        assert receipt["before"]==a.digest(V/(which+".json")) and receipt[key]==a.digest(V/(output+".json"))
    before=a.read(V/"Before.json")
    for folder,items in ((a.LAB,before["archived"]),(V,before["verification"]),(V,a.read(V/"SupplementBefore.json")["signed"])):
        assert all(a.digest(folder/name)==expected for name,expected in items.items())
    lead=a.read(HERE/"Evidence.json")
    costs=a.read(HERE/"Costs.json")
    assert costs==ext.run()
    ind=a.read(V/"Calculation.json")
    extra=a.read(V/"Supplement.json")
    checks=Counter()
    checks["sales"]=sum(p["starts"] for p in lead["periods"].values())
    checks["independent_fields"]=sum(replay["fields_compared"].values())
    assert checks["sales"]==248
    assert lead["pairs"]==sorted(ind["sales_by_asset"])
    for i,snapshot in enumerate(lead["field"]):
        comparison=ind["observations"][i]
        assert comparison["time"][:19].replace("T"," ")==snapshot["date_utc"]
        assert comparison["levels"]=={k:v["minimum"] for k,v in snapshot["items"].items()}
        assert set(comparison["levels"].values())=={5000000}
        checks["minimum_records"]+=len(comparison["levels"])
    for symbol,r in lead["full_filters"].items():
        assert r["market"] and r["average_minutes"]==5
        assert ind["observations"][2]["levels"][symbol]==r["minimum"]==5000000
        assert ind["observations"][2]["time"][symbol]==r["date_utc"]
        checks["minimum_records"]+=1
    for symbol,values in extra["pooled_scale_only"].items():
        p=costs["sale_minima"][symbol]
        assert values["n"]==p["sales"]==ind["sales_by_asset"][symbol] and p["sale_usd"]==values["minimum"]
        checks["asset_minima"]+=1
    for phase in a.PHASES:
        p=lead["periods"][phase]
        v=ind["windows"][phase]
        assert p["period"]==v["dates_utc_inclusive_exclusive"] and p["unresolved"]==v["missing"]==p["attempted_missing"]==0
        for i,j in (("stops","stop"),("timed","time"),("overlaps_skipped","overlap"),("window_end","window_end")):
            assert p[i]==v["checks"].get(j,0)
        assert p["months"]=={k:x["net"] for k,x in v["lower_by_month"]["groups"].items()}
        assert p["positive_months"]==v["lower_by_month"]["profitable"]
        assert sum(p["months"].values())-max(p["months"].values())==v["lower_by_month"]["remaining_net"]
        checks["months"]+=len(p["months"])
        assert p["before_charges"]==v["series"]["free"]["net"]
        for name,summary in p["cases"].items():
            assert all(v["series"][name][k]==value for k,value in summary.items())
            checks["base_accounts"]+=1
        for symbol,values in p["assets"].items():
            assert dict(n=values["starts"],net=values["lower_net"],wins=values["wins"],
                        stops=values.get("stop",0))==v["lower_by_symbol"]["groups"][symbol]
            checks["period_asset_totals"]+=1
        for i in (0,1):
            market=v["below_references"][f"field/{i}.json"]
            for label,measure in (("entry","entry"),("sale","sale_after_entry_haircut"),("no_fee_sale","gross_sale")):
                assert p["minimum_comparison"][f"start_{i}_{label}_below"]==market[measure]["below"]==market["covered"]==124
            checks["period_snapshot_pairs"]+=1
        known=v["below_references"]["three_places/Reference.json"]
        assert known["covered"]==sum(x.get("under_full_sale",0) for x in p["assets"].values())
        assert known["covered"]==sum(x.get("under_full_entry",0) for x in p["assets"].values())
        for rate,scenario in costs["periods"][phase]["scenarios"].items():
            other=extra["phases"][phase]["lamports_per_leg"][rate]
            for left,right in (("net","arithmetic_net"),("less_best","arithmetic_without_best"),("fixed_total","costs"),
                               ("first_block","funding_failure"),("total_entry","buy_costs"),("total_sale","sale_costs"),
                               ("funded_cash","funded_end"),("positive","wins")):
                assert scenario[left]==other[right]
            assert p["proxy_fee_counts"][rate]["entry_over"]==other["buy_over_310"]==124
            assert p["proxy_fee_counts"][rate]["sale_over"]==other["sale_over_310"]==124
            checks["network_scenarios"]+=1
    for target,source in (("unchanged","lower_caps"),("omit_one_best_per_period","remove_best_caps")):
        assert lead["fixed_room"][target]==min(min(v[source]["joint_cap"],v[source]["budget_cap"]) for v in ind["windows"].values())
    threshold=ind["nominal_thresholds"]
    assert abs((threshold["first_positive_ratio_before_binary_rounding"]-1)*100-float(costs["threshold"]["percent"]))<.000000005
    assert threshold["flat_change"]==costs["threshold"]["flat"]
    assert ind["windows"]["later"]["series"]["stress"]["funding_first_failed_purchase_and_balance"][0]==115
    sources={f:a.digest(HERE/f) for f in ("Evidence.json","Costs.json","compare.py","README.md",
                                         "verify/Receipt.json","verify/SupplementReceipt.json","verify/Comparison.json")}
    return dict(sources=sources,matched=checks,reported=report(lead,costs),differences=0)


def handoff():
    assert (V/"Review.md").is_file()
    files={}
    links=0
    for path in sorted(HERE.rglob("*")):
        assert not path.is_symlink()
        if not path.is_file() or path==HERE/"Handoff.json":
            continue
        files[path.relative_to(HERE).as_posix()]=a.digest(path)
        if path.suffix==".md":
            for addr in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf-8")):
                if addr.startswith(("#","https://")):
                    continue
                assert (path.parent/unquote(addr.split("#")[0])).resolve().exists(),(path.name,addr)
                links+=1
    return dict(files=files,local_links=links,contributors=2,verified_original=True,
                tasks=["PIP-193"],external_calls=0,observed_real_fills=0)


if __name__=="__main__":
    assert sys.argv[1:] in (["compare"],["seal"],["check"])
    sys.addaudithook(ext.restrict)
    if sys.argv[1]=="check":
        assert (HERE/"Comparison.json").is_file() and (HERE/"Handoff.json").is_file()
    print("comparison",ext.save("Comparison.json",compare()))
    if sys.argv[1]!="compare":
        print("inventory",ext.save("Handoff.json",handoff()))
