"""PIP-177, post-score interpretation check. No archive events or identifiers are emitted."""
import sys
from collections import defaultdict
from pathlib import Path
from datetime import UTC,datetime
sys.path.insert(0,str(Path(__file__).resolve().parent))
import study as core
from study import HERE, LAB, sha, read, put, p
FROZEN = {
    "Supplement.md":"917a4ba72b85a0157516a4a85cb1bcc1f6eaa2b03bd5beb044947597a5600fb9",
    "Seal.json":"931cc48d0f617cef973a1d9a35e37d884f7cbb30f979c65e34c65d23fcbb08d7",
    "opening.json":"5438ab1f7f6e3e6d2afda2f63ff2cb5f31a7ff7c097a280149717a11678ee95d",
    "late.json":"3128480ca1dd0ae5ac2bef091b46b72ad53850eb4d1a0f218f311a3e939a1038",
    "../../rate_cases/dated.py":"6dda57e06aec8313ee0c639b999384240d586154177a53a1d78fa29414cb94d6",
    "../../rate_cases/Dated-2.json":"3e21ac5868dda20a95e7f0ab222c079a829b9735011fcb285a6da9d0d360248c",
    "../../rate_cases/Design-2.json":"19fd515d8868608872bfd130118b78dfa96cde7808eaa76b41c98506acbd1362"
}
def seal(mode):
    assert core.seal("verify")==FROZEN["Seal.json"]
    for fn,expected in FROZEN.items():
        assert sha(HERE/fn)==expected,fn
    manifest = dict(frozen=FROZEN,code=sha(Path(__file__)))
    if mode=="freeze" and not (HERE/"Supplement_seal.json").exists():
        put("Supplement_seal.json",dict(utc=datetime.now(UTC).isoformat(),manifest=manifest))
    assert read(HERE/"Supplement_seal.json")["manifest"]==manifest
    return sha(HERE/"Supplement_seal.json")

def horizon(sample):
    stream,_,parse,old,start,marks,reader = core.inputs(sample)
    end=start+300
    slots=defaultdict(lambda:[set() for _ in range(5)])
    tokens,extension,previous,views={},{},{},{}
    chosen=None
    for t,d in stream:
        if t.ts>=end+65:
            break
        if reader.past.canon(t,d)!="kept":
            continue
        key=t.pool
        if t.ts<end:
            slots[key][(t.ts-start)//60].add(t.slot)
            assert tokens.get(key,t.mint)==t.mint
            tokens[key]=t.mint
            extension[key]=t.token_2022
            previous[key]=parse(t,d)
        else:
            if chosen is None:
                chosen,count=core.leaders(slots,tokens)
                assert len(chosen)==3
            if key not in chosen or key in views:
                continue
            current=parse(t,d)
            if t.ts>=end+5:
                views[key]=(t.ts,reader.observation(previous[key],current))
            previous[key]=current
    stream.close()
    archive=read(HERE/(sample+".json"))
    assert count==archive["context"]["all_five"] and len(slots)==old["summary"]["choices"]
    assert len(views)==3 and all(isinstance(views[k][1],reader.m.Snapshot) for k in chosen)
    return ([dict(rank=i,key=k,token=tokens[k],modern=extension[k],time=views[k][0],view=views[k][1])
            for i,k in enumerate(chosen,1)],marks[0],reader.m,archive)

def dated_test(data,mark,previous,rate):
    sys.path.insert(0,str(LAB/"rate_cases"))
    import dated
    requests=[]
    bridge_needed=True
    for row in sorted(data,key=lambda x:(x["time"],x["rank"])):
        modern=row["modern"]
        target=dated.held("target",modern,mark,rate)
        double=dated.held("target_bridge",modern,mark,rate)
        bridge=double-target
        assert target==p.charge(mark,rate*(128+(170 if modern else 165)))
        assert bridge==p.charge(mark,rate*(128+165))
        fee=p.charge(mark)
        reserve=p.FACE+2*fee+target+bridge*bridge_needed
        fit=reserve<=p.CAP
        if rate==2575:
            old=previous["conditional"][0]["cases"][0]["clock"]["rows"][row["rank"]-1]
            assert reserve==old["reserved"] and old["target"]==target and old["bridge"]==bridge*bridge_needed
        requests.append(dict(rank=row["rank"],target=target,bridge_needed=bridge_needed,
                             bridge_if_new=bridge,target_only_reserve=p.FACE+2*fee+target,
                             reserve=reserve,estimate_fits=fit))
        if fit:
            bridge_needed=False
    return dict(rate=rate,attempts=requests,
                hypothetical_fits=sum(x["estimate_fits"] for x in requests),provisional_admitted=0)

def reverse(row, mark, m, previous,cut):
    view=row["view"]
    status,lot=m.entry(view,p.FACE,mark,cut)
    assert status=="priced" and lot>0
    converted=p.FACE*p.LAMPORTS*(10000-cut)//(mark*10000)
    gross,fees=m.pay(converted,view.rates)
    delta=gross+fees[0]
    after=m.Snapshot(view.x-lot,view.y+delta,view.physical+delta,view.rates)
    fee=p.charge(mark)
    threshold=95*p.FACE//100+2*fee
    screen=95*p.FACE//100+2*(-(-fee//100)*100)
    assert threshold==previous["admission"]["minimum_immediate_receipt"]
    setup={}
    for scenario in previous["conditional"]:
        if scenario["haircut_bps"]!=cut:
            continue
        strict=scenario["cases"][0]
        assert strict["cover"]=="strict"
        rankrow=strict["separate"]["rows"][row["rank"]-1]
        assert rankrow["status"]=="sold" and rankrow["rank"]==row["rank"]
        setup[scenario["setup"]]=rankrow
    dep=setup["new"]["paid"]-setup["reuse"]["paid"]
    out=dict(rank=row["rank"],haircut_bps=cut,minimum=threshold,rounded_screen=screen,
             delayed_december=setup["new"]["change"],delayed_reuse=setup["reuse"]["change"])
    for name,market in [("unchanged",view),("post_buy",after)]:
        tag,receipt=m.liquidation(market,lot,mark,cut)
        case=dict(state=tag)
        if tag=="priced":
            case.update(receipt=receipt,meets_floor=receipt>=threshold,meets_rounded=receipt>=screen,
                        reuse_change=receipt-2*fee-p.FACE,december_change=receipt-2*fee-p.FACE-dep)
        out[name]=case
    return out

def group_changes(previous,ranks):
    out=[]
    for scenario in previous["conditional"]:
        for name in ("clock","separate"):
            rows=scenario["cases"][0][name]["rows"]
            def subgroup(match):
                chosen=[x for x in rows if (x["rank"] in ranks)==match]
                sold=[x for x in chosen if x["status"]=="sold"]
                return dict(starts=len(chosen),closed=len(sold),
                            net=sum(x["change"] for x in sold) if sold and len(sold)==len(chosen) else None)
            out.append(dict(setup=scenario["setup"],cut=scenario["haircut_bps"],rule=name,
                            shared=subgroup(True),unique=subgroup(False)))
    return out

def run():
    # Project the later slice first, so importing the earlier reader cannot mutate its rows.
    leading = {name:horizon(name) for name in ("late","opening")}
    overlaps={}
    for label,field in (("pools","key"),("assets","token")):
        a,b=({i[field] for i in bundle[0]} for bundle in leading.values())
        assert len(a)==len(b)==3
        overlaps[label] = dict(unique=len(a|b),common=len(a&b))
    payload={"overlap":overlaps}
    for sample,(rows,mark,m,previous) in leading.items():
        others=leading["late" if sample=="opening" else "opening"][0]
        shared={r["rank"] for r in rows if r["key"] in {s["key"] for s in others}}
        payload[sample]=dict(
            dated=[dated_test(rows,mark,previous,rate) for rate in (5080,2575)],
            cohorts=group_changes(previous,shared),
            immediate=[reverse(r,mark,m,previous,cut) for cut in (75,150) for r in rows])
    return payload

if __name__=="__main__":
    mode,=sys.argv[1:]
    assert mode in ("freeze","score")
    digest=seal(mode)
    if mode=="freeze":
        print(digest)
    else:
        results=run()
        assert seal("verify")==digest
        print(put("Supplement.json",dict(seal=digest,results=results)))
