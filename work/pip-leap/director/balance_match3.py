"""Compare the independently locked opening attribution with the public summary."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
from fractions import Fraction as F
import json

HERE=Path(__file__).resolve().parent
SEALS={
    "summary":"9f8c38095d92dbbb547da24c750f205e98a78cbfadbd00b1ff8c3aa5f6912202",
    "reference":"39e015aa4df8f51a823be8964bd53042e115b7d8a5ab4de05d9ba7f271dcfac8",
    "cost":"af905c5088e6979860b8ef6384a88faaa1fc96b1dd448f27f182cb3d2034a6fb"}


def load(which,path):
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==SEALS[which]
    return json.loads(raw.decode("utf-8-sig"))


def first_pair():
    a=HERE.parent/"architecture"
    published=load("summary",a/"attribution"/"stage-3"/"Balances.json")
    evidence=load("cost",a/"affordability"/"run-3"/"Cost.json")
    ref=load("reference",HERE/"attribution-3.json")
    opening,=[v for v in evidence["openings"] if v["index"]==3]
    rows={(x["asset"],x["style"],x["case"]):x for x in evidence["rows"] if x["index"]==3}
    p,q=map(F,(opening["begin"],opening["end"]))
    assert len(rows)==18 and opening["second_time"]-opening["first_time"]==1015
    assert opening["second_slot"]>opening["first_slot"]
    counts=Counter()
    cases={}
    support=set()
    def check(label,a,b):
        assert a==b,(label,a,b)
        counts[label]+=1
    for scope in ("reset","carry"):
        ids=set()
        for tile in published[scope]["paths"]:
            name="/".join(tile[k] for k in ("asset","style","option"))
            assert name not in ids and tile["scope"]==scope
            ids.add(name)
            r,=tile["rows"]
            x=ref["results"][name]
            v,=x["reset"] if scope=="reset" else x["carry"]["periods"]
            check("state",r["state"],v["status"])
            check("start_units",r["start"],dict(cash=7667100,fees=0,free=10000000,rounds=0,tied=0))
            check("marks",tuple(map(F,(r["initial"],r["begin"],r["end"]))),(p,p,q))
            check("plan",(r["case"],F(r["cap"]),r["index"]),(v["account"],F(v["cap"]),v["index"]))
            check("no_final_yet",tile["final"],None)
            src=rows[r["asset"],r["style"],r["case"]]
            check("stake",r["stake"],src["size"])
            if v["status"]=="unknown":
                check("reason",r["why"],v["reason"])
                check("no_credit","balance" in r or "delta" in r,False)
                check("carry_halt",x["carry"]["failed_at"],3)
                continue
            assert v["status"]=="priced" and src["state"]=="complete"
            check("principal",r["stake"],v["principal"])
            check("sale",r["received"],v["received"])
            check("lot",(r["quantity"],r["received"]),(src["leg"]["quantity"],src["leg"]["sale"]))
            support.add((r["asset"],r["style"],r["stake"],r["quantity"],r["received"]))
            u=r["delta"]
            f={"opening":"initial","closing":"terminal","idle":"local_idle","relative":"local_contribution",
               "change":"local_active","idle_end":"idle_terminal","deposit":"withheld_at_end",
               "first_cents":"opening_cents","last_cents":"closing_cents","display_change":"displayed_delta_cents"}
            for key,other in f.items():check(key,F(u[key]),F(v[other]))
            for key,other in (("conversion","recorded"),("offset","adjustment"),("marginal","local_contribution")):
                check(key,F(r[key]),F(v[other]))
            check("sign_difference",u["sign_difference"],v["sign_flip"])
            check("fees",F(u["fees"]),100*q)
            check("credited",F(u["credited"]),F(u["relative"])+F(u["deposit"]))
            check("gross",u["gross"],v["received"]-v["principal"])
            c=x["carry"]["last_resolved"]
            check("balances",r["balance"],dict(cash=c["cash"],fees=100000,free=c["native"],rounds=1,tied=c["held_units"]))
            active=F(v["local_contribution"])
            change=F(v["local_active"])
            payment=v["received"]
            threshold=lambda x: (payment-x)//1+1
            cases[name]=dict(amount=payment,principal_gap=v["principal"]-payment,
                             minimum_to_beat_idle=threshold(active),
                             minimum_to_beat_open=threshold(change),
                             minimum_to_beat_idle_if_deposit_credited=threshold(F(u["credited"])),
                             incremental_micro=str(active),liquid_micro=str(change))
        check("identities",ids,set(ref["results"]))
        check("counts",published[scope]["count"],ref["reset_counts"])
    assert len(support)==3 and len(cases)==6
    return dict(seals=SEALS,checks=dict(counts),verified_comparisons=sum(counts.values()),
                distinct_lots=len(support),idle_drift_micro=str(10000*(q-p)),priced=cases,
                unresolved=sorted(set(ref["results"])-set(cases)))


if __name__=="__main__":
    print(json.dumps(first_pair(),sort_keys=True))
