"""Compare the two saved public summaries. Does not access any projected market data."""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent
PAYLOAD={"opening":"48c9daabf3bd7bce7929fac101846cf05c9f78398c49eee1df1d1221e71503fa",
         "late":"1ccb0015ce17f645f2f834960cd362c56f9fecc1b7d04bb0703ee05799477c3d"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    def unique(items):
        result=dict(items)
        if len(result)!=len(items):
            raise ValueError("Duplicate key")
        return result
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def converted_screen(period):
    screen=period["screening"]
    aliases={"thin_sells":"too_few_recent_sell_slots","duplicate_asset":"repeated_asset"}
    exclusions={aliases.get(k,k.replace("reference_","pair_").replace("purchase_","entry_")):v
                for k,v in screen["exclusions"].items()}
    return dict(visible=screen["all_pools"],active=screen["active"],eligible=screen["eligible"],
                excluded=exclusions,positive=screen["positive_scores"],zero=screen["zero_scores"],
                negative=screen["eligible"]-screen["positive_scores"]-screen["zero_scores"],
                shared_top=screen["overlap"]["pools"],old_and_activity=screen["earlier_overlap"]["activity"]["pools"],
                old_and_pressure=screen["earlier_overlap"]["pressure"]["pools"])


def converted_admission(period):
    f=period["funding"]
    minimum=f["tickets"]["400000"]
    ticket=f["tickets"]["620000"]
    reserve=minimum["provisional"]-400_000
    limits={"reuse":f["setup"]["0_165"]["possible_stop"]}
    for size in (165,170):
        check=f["setup"][f"2575_{size}"]
        limits[f"target_{size}"]=check["possible_target_only_stop"]
        limits[f"target_{size}_and_bridge"]=check["possible_stop"]
    return dict(allowance=800000,minimum_fits=minimum["fits"],ticket_fits=ticket["fits"],
                minimum_required=minimum["provisional"],profile_required=f["tickets"]["420000"]["provisional"],
                ticket_required=ticket["provisional"],provisional=reserve,room=800000-reserve,
                principals=1860000,minimum_immediate_receipt=f["immediate_before_network"],stop_possible=limits)


def summary(row):
    record=dict(n=row["starts"],entries=row["priced_buys"],complete=row["complete"],best=row["best"],
                priced_windows=row["priced_comparisons"],scheduled_windows=row["starts"]*13)
    for k,v in (("ten","large"),("double","double")):
        result=row[k]
        record[v]=dict(witnessed=result["witness"],below=result["below"],unknown=result["unknown"],
                       complete_witnesses=row["complete"]-result["below"])
    return record


def ledger(b, passive):
    fees=sum(slot.get("buy_fee",0) for slot in b["slots"])
    return dict(entries=b["purchases"],declined=3-b["purchases"],closed=b["sold"],wins=b["gain_count"],
                unresolved=b["open"],open_debit=b["open_debits"],locked=b["locked"],
                gap_checks=sum(slot.get("gaps",0) for slot in b["slots"]),buy_fees=fees,
                sale_fees=sum(slot.get("exit_fee",0) for slot in b["slots"]),reserve=b["paid"]+fees,
                paid=b["paid"],recovered=b["received"],net_closed=b["closed_change"],cash=b["cash"],
                terminal=b["terminal"],before_deposits=None if b["open"] else b["economic_closed"],
                change=b["vs_cash"],complete=b["sold"]==3,passive_sol=passive*b["purchases"],
                same_three_passive=3*passive)


def position(slot):
    state=slot["outcome"]
    if state=="no_entry":
        return dict(rank=slot["rank"],status=state,reason=slot["reason"])
    mapping={"sold":"sold","missing_check":"unresolved_check","missing_sale":"unresolved_sale"}
    reasons={"stop":"stop","gain":"profit","calendar":"deadline"}
    row=dict(rank=slot["rank"],status=mapping[state],paid=slot["basis"],target=slot["target"],
             bridge=slot["bridge"],buy_fee=slot["buy_fee"],reserved=slot["basis"]+slot["buy_fee"],
             signal=slot["request"],due=slot["deadline"],recovered=slot.get("received"),
             change=slot.get("after"),gap_count=slot["gaps"])
    if state=="missing_check":
        row.update(reason=slot["reason"],missing_at=slot["missing_at"])
    else:
        row.update(reason=reasons[slot["trigger"]],signal_change=slot["signal_change"])
        if state=="missing_sale":
            row.update(failed_sale=slot["reason"],missing_at=slot["missing_at"])
        else:
            row["sale_fee"]=slot["exit_fee"]
    return row


def costs(period,books,ranking,cut,rate):
    # Reconstruct the selected account size from its independently charged December target.
    checks=period["funding"]["setup"]
    fee=period["funding"]["network_leg"]
    entries=books[ranking,cut,"new","strict","separate"]["slots"]
    attempts=[]
    for r in entries:
        size,=[n for n in (165,170) if checks[f"2575_{n}"]["target_only"]==620000+2*fee+r["target"]]
        plan=checks[f"{rate}_{size}"]
        needs=rate==5080 or r["bridge"]>0
        charge=plan["both" if needs else "target_only"]
        attempts.append(dict(rank=r["rank"],target=plan["target_only"]-620000-2*fee,
                             bridge_if_new=plan["both"]-plan["target_only"],bridge_needed=needs,
                             target_only_reserve=plan["target_only"],reserve=charge,estimate_fits=charge<=800000,
                             bought=charge<=800000,entry="priced"))
    fits=sum(r["bought"] for r in attempts)
    return dict(rate=rate,haircut_bps=cut,attempts=attempts,hypothetical_fits=fits,bought=fits,
                provisional_admitted=0)


def reversal(period,books,ref):
    cut=ref["cut"]
    rank=ref["rank"]
    chosen={setup:books[ref["ranking"],cut,setup,"strict","separate"]["slots"][rank-1]
            for setup in ("new","reuse")}
    network=period["funding"]["network_leg"]
    threshold=589000+2*network
    rounded=589000+200*((network+99)//100)
    result=dict(rank=rank,haircut_bps=cut,entry=ref["entry_reason"] or "priced",
                minimum=threshold,rounded_screen=rounded,delayed_december=chosen["new"].get("after"),
                delayed_reuse=chosen["reuse"].get("after"))
    for k,v in (("unchanged","unchanged"),("post_purchase","post_buy")):
        item=ref["checks"][k]
        net=item["net_after_network"]
        if net is None:
            raise ValueError("No priced immediate comparison")
        result[v]=dict(state="priced",receipt=net+2*network,meets_floor=item["passed"],
                       meets_rounded=net+2*network>=rounded,reuse_change=net-620000,
                       december_change=net-620000-chosen["new"]["locked"])
    return result


class Review:
    def __init__(self):
        self.items=Counter()
        self.failures={}
        self.where=""

    def match(self,kind,expected,actual):
        self.items[kind]+=1
        if type(expected)!=type(actual) or expected!=actual:
            key=f"{self.where}.{kind}.{self.items[kind]}"
            self.failures[key]=dict(expected=expected,actual=actual)

    def compare_moves(self,period,lead,extra):
        for cut,mv in period["moves"].items():
            other=lead["moves"][cut]
            groups=other["groups"]
            for k in ("active","eligible","excluded","pressure","activity","outside_pressure",
                      "outside_activity","shared","outside_both"):
                current=groups[k].copy()
                statuses=current.pop("entry_status")
                self.match("coverage",summary(mv[k]),current)
                if extra is not None:
                    self.match("entry_status",extra[cut]["groups"][k]["entry_status"],statuses)
            for choice in ("activity","pressure"):
                for slot,candidate in zip(mv["selected"][choice],other["selected"][choice],strict=True):
                    view=dict(rank=slot["rank"],entry="priced",prices=slot["comparisons"],
                              peak_window=slot["first_peak_minute"],peak_change=slot["observed_peak"],
                              large=slot["ten"].replace("witness","witnessed"),
                              double=slot["double"].replace("witness","witnessed"))
                    self.match("selected_peaks",view,{k:candidate[k] for k in view})
                if extra is not None:
                    self.match("selected_with_firsts",extra[cut]["selected"][choice],other["selected"][choice])
            if extra is not None:
                for k in ("strongest_retained","witnessed"):
                    self.match(k+"_length",len(extra[cut][k]),len(other[k]))
                    for a,b in zip(extra[cut][k],other[k]):
                        self.match(k,a,b)
                preferred=[r for r in other["witnessed"] if min(r["activity_rank"],r["pressure_rank"])>3]
                if preferred:
                    peak=max(r["peak_change"] for r in preferred)
                    self.match("missed_leaders",extra[cut]["strongest_outside_both"],
                               [r for r in preferred if r["peak_change"]==peak])

    def compare_book(self,period,lead,extra):
        books={(row["ranking"],row["cut"],row["setup"],row["coverage"],row["policy"]):row
               for row in period["portfolios"]}
        self.match("portfolio_count",32,len(books))
        visited=set()
        for selection in ("activity","pressure"):
            source=lead["portfolios"][selection]
            counts=Counter()
            for r in period["moves"]["75"]["quality"][selection]:
                counts.update(r)
            counts["usable"]=counts.pop("valid")
            self.match("selected_quality",dict(counts),source["quality"])
            for i,(record,rank) in enumerate(zip(period["screening"]["top_metrics"][selection],
                                                 source["ranks"],strict=True)):
                self.match("ordinal",(i+1,record["activity_rank"],record["pressure_rank"]),
                           (rank["rank"],rank["activity_rank"],rank["pressure_rank"]))
                if extra is not None:
                    self.match("score_sign",extra["75"]["positive"][selection][i],rank["positive_pressure"])
            immediate={(r["cut"],r["rank"]):r for r in period["reversals"] if r["ranking"]==selection}
            for ref in source["immediate"]:
                key=ref["haircut_bps"],ref["rank"]
                self.match("immediate",reversal(period,books,immediate.pop(key)),ref)
            self.match("all_immediate",0,len(immediate))
            for item in source["dated"]:
                current=item.copy()
                current["attempts"]=sorted(item["attempts"],key=lambda r:r["rank"])
                self.match("dated",costs(period,books,selection,item["haircut_bps"],item["rate"]),current)
            for profile in source["conditional"]:
                cut,setup=profile["haircut_bps"],profile["setup"]
                if extra is not None:
                    self.match("lot_coverage",extra[str(cut)]["later_quality"][selection],profile["lot_coverage"])
                for case in profile["cases"]:
                    captured={}
                    for policy in ("clock","separate"):
                        key=selection,cut,setup,case["cover"],policy
                        row=books[key]
                        captured[policy]=row["slots"]
                        visited.add(key)
                        self.match("ledger",ledger(row,period["passive_per_ticket"]),case[policy]["ledger"])
                        for slot,fill in zip(row["slots"],case[policy]["rows"],strict=True):
                            view=fill.copy()
                            view["gap_count"]=sum(view.pop("gaps",{}).values())
                            self.match("position",position(slot),view)
                    paired=[a["after"]-b["after"] for a,b in zip(captured["separate"],captured["clock"])
                            if "after" in a and "after" in b]
                    advantage=dict(matched=len(paired),known_advantage=sum(paired) if paired else None,
                                   total_advantage=sum(paired) if len(paired)==3 else None,
                                   without_best=sum(paired)-max([0,*paired]) if len(paired)==3 else None)
                    self.match("exit_advantage",advantage,case["advantage"])
        self.match("all_ledgers_visited",True,visited==set(books))

    def period(self,own,other,extra):
        self.match("funding",converted_admission(own),other["admission"])
        self.match("kept_cash",(0,8_000_000),(other["admitted"],other["cash"]))
        self.match("prior_controls",(16,True),(own["previous_compared"],other["original_ledger_reproduced"]))
        screening=other["screening"].copy()
        tie=screening.pop("tie_across_third")
        self.match("screening",converted_screen(own),screening)
        if extra is not None:
            self.match("third_tie",extra["75"]["tie_at_boundary"],tie)
        self.compare_moves(own,other,extra)
        self.compare_book(own,other,extra)


def review(detailed):
    proof=Review()
    hashes={"compare.py":sha(Path(__file__))}
    for sample,signature in PAYLOAD.items():
        name=sample+".json"
        hashes["independent/"+name]=sha(HERE/name)
        if signature!=hashes["independent/"+name]:
            raise ValueError("Measurement changed")
        hashes["lead/"+name]=sha(SOURCE/name)
        ours=read(HERE/name)["periods"]
        theirs=read(SOURCE/name)["periods"]
        supplemental=None
        if detailed:
            addition=HERE/("Details-"+name)
            hashes[addition.name]=sha(addition)
            supplemental=read(addition)["periods"]
        for period in ("original","shifted"):
            proof.where=f"{sample}.{period}"
            proof.period(ours[period],theirs[period],supplemental[period] if detailed else None)
    return dict(detailed=detailed,inputs=hashes,matched_groups=sum(proof.items.values())-len(proof.failures),
                counts=proof.items,disagreements=proof.failures)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--detailed",action="store_true")
    parser.add_argument("--record",type=int)
    parser.add_argument("--verify",type=int)
    args=parser.parse_args()
    item=review(args.detailed)
    prefix="Detailed" if args.detailed else "Core"
    saved=json.dumps(item,indent=2,sort_keys=True)+"\n"
    if args.record is not None:
        with (HERE/f"{prefix}-{args.record}.json").open("x",encoding="utf-8",newline="\n") as file:
            file.write(saved)
    if args.verify is not None and (HERE/f"{prefix}-{args.verify}.json").read_text(encoding="utf-8")!=saved:
        raise SystemExit("Comparison receipt changed")
    print(item["matched_groups"],"groups agreed.",len(item["disagreements"]),"differences")
    print(dict(item["counts"]))
    for k,row in list(item["disagreements"].items())[:2]:
        print(k,row)
    raise SystemExit(int(bool(item["disagreements"])))
