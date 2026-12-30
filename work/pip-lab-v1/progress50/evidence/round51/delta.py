"""Read-only reconstruction of the ten-rule roadmap changes and advancement limits."""
import csv
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from posixpath import dirname, join, normpath, relpath


ROOT = Path(__file__).resolve().parents[5]
P = "work/pip-lab-v1/progress50/"
PAGE = "outputs/Pip-Strategies/Roadmap.html"
PROOF = P+"steps/Proof-38504e8bc032.json"
QA = P+"steps/QA-38504e8bc032-installed.json"
DRAFT = P+"steps/Draft-952b974b1d1d.html"
BASE = {
    PAGE: "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109",
    PROOF: "b27fca4a51b8079b7fbceca6bdf2f22d478f528dec1542b0fe9a4a9598cfddc6",
    QA: "dce88d1c67c0f5982c5512b4ae1704427f7ca2c6b82c55629ebdfb0d197e1971",
    DRAFT: "952b974b1d1d50149829cf058ed7f219f043431ad3ececfa3499256bd89db14c",
}
EXTRA = {
    P+"ideas/round49/Review.md":"31dc677d3eb31ac1cd49bd777f6e3c5b27ef0247e83bd5f645b166ee8d772582",
    P+"ideas/round49/Release.json":"8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282",
    P+"ideas/round49/Accounts.csv":"71bb81df0d925ed377781decd35fc272d618076bf87e826ddda0b960afa15cc7",
    P+"costs/round51/Review.md":"2e13d694f66c257c8fe4d2bd264ddb0ccf87c6f36d5c6b32a84468900bb5b3ec",
    P+"costs/round51/Release.json":"1a85be6d56c9410f69603f4da1861591fbdfef46bcc93e06aa5428558b328de6",
    P+"costs/round51/Accounts.csv":"6e622a55b4fde790c944b8ff9fe52447d894fac09975a9a515a3a394f7d7202a",
}
CORE = {
    "steps/OutcomeReview.json","steps/Outcomes.html","steps/Previous-587aa9b08910.txt",
    "steps/QA-952b974b1d1d-draft.json","steps/Next.json","steps/revisit/Agreement.json",
    "ops/Eleventh.json","ops/Tenth.json","ops/Periods.json","evidence/round35/Status.json",
    "evidence/round47/Results.json","ideas/round47/Accounts.csv",
}
SCORE = [[1,4],[0,1],[0,1],[0,100],[0,4],None]


def digest(data):
    return sha256(data).hexdigest()


def read(name, pin):
    path = ROOT/name
    assert path.resolve()==path and path.is_relative_to(ROOT)
    data = path.read_bytes()
    assert digest(data)==pin, name
    return data


def extract(data):
    before, token, code = data.decode("utf8").partition("const model=")
    assert token and "<script>" in before and "const model=" not in code
    return json.JSONDecoder().raw_decode(code)[0]


def inputs():
    data={k:read(k,v) for k,v in (BASE|EXTRA).items()}
    manifest=json.loads(data[PROOF])
    assert manifest["page"]==BASE[PAGE] and manifest["preview"]==BASE[DRAFT]
    pins=manifest["source"]
    assert not (set(pins) & set(EXTRA))
    for path in CORE:
        data[P+path] = read(P+path,pins[P+path])
    tune=json.loads(data[P+"steps/OutcomeReview.json"])
    assert tune["prior"]==manifest["prior"]==pins[P+"steps/Previous-587aa9b08910.txt"]
    assert len(tune["verified"])==161 and all(pins[P+name]==v for name,v in tune["verified"].items())
    assert json.loads(data[QA]) == {**json.loads(data[P+"steps/QA-952b974b1d1d-draft.json"]),"pin":BASE[PAGE]}
    return data, (pins|BASE|EXTRA)


def rebuild(data):
    prior=extract(data[P+"steps/Previous-587aa9b08910.txt"])
    source=json.loads(data[P+"steps/OutcomeReview.json"])
    eleven=json.loads(data[P+"ops/Eleventh.json"])
    fields=json.loads(data[P+"ops/Periods.json"])
    template=data[P+"steps/Outcomes.html"].decode("utf8")
    assert template.count("@@MODEL@@")==1
    order=prior["order"][:1]+["47"]+prior["order"][1:]
    assert len(order)==len(set(order))==11 and order[0]=="0"
    assert set(fields)==set(eleven["stats"])==set(eleven["detail"])==set(order)
    for k in prior["order"][1:]:
        assert eleven["stats"][k]==prior["history"][k]
        assert eleven["detail"][k]==prior["cross"][k]
    current=deepcopy(prior)
    old_links=current.pop("links")
    old_asof=current.pop("asof")
    assert old_asof==source["asof"]
    current.update(order=order,history=eleven["stats"],cross=eleven["detail"],
                   periods=fields,asof=source["asof"])
    current["lead"]="Ten rules tested. The newest gained 2.7–4.3¢ in four recent simulations. Each depended on its best sale."
    current["steps"][1]["todo"][3][2]=("Remove the strongest sale, then separately the strongest coin. "
                                       "Each result must stay above $8. The newest rule failed this check.")
    for stage,note in zip(current["steps"],source["notes"],strict=True):
        stage["observation"]=note

    # Use lexical path arithmetic only. The mutable board and plan are never opened.
    targets={}
    for key,link in old_links.items():
        if key=="audit":
            targets["hist47"]=P+"ideas/round47/Review.md"
        if key=="histdaily":
            targets["revisit"]=P+"steps/revisit/README.md"
        targets[key] = (P+"ops/Eleventh.md" if key in {"owners","hist0","audit"}
                        else normpath(join(dirname(PAGE),link)))
    for path in (DRAFT,PAGE):
        links={k:relpath(dest,dirname(path)) for k,dest in targets.items()}
        model = dict(current,links=links)
        emitted=json.dumps(model,ensure_ascii=False).replace("<",r"\u003c")
        assert template.replace("@@MODEL@@",emitted).encode("utf8")==data[path],path
    return model


def rows(data,path):
    return list(csv.DictReader(data[P+path+"/Accounts.csv"].decode("utf8").splitlines()))


def key(r):
    return r["window"],r["feed"],int(r["micro"])


def scores(model):
    return [[s["gone"],s["n"]] if "gone" in s or "n" in s else None for s in model["steps"]]


def gate(model,data):
    source=json.loads(data[P+"steps/Next.json"])
    review=json.loads(data[P+"evidence/round35/Status.json"])
    later=json.loads(data[P+"steps/revisit/Agreement.json"])
    synthetic=json.loads(data[P+"evidence/round47/Results.json"])["result"]
    primary=json.loads(data[P+"ops/Eleventh.json"])
    strict=json.loads(data[P+"ideas/round49/Release.json"])
    costs=json.loads(data[P+"costs/round51/Release.json"])
    assert scores(source)==scores(model)==SCORE
    assert [review["gone"],review["n"]]==SCORE[0] and review["accepted_pairs"]==0
    assert not any(review[k] for k in ("funded_trial_ready","live_authority","verified_trades"))
    assert not any(later[k] for k in ("reviewed_market","price_credit","cost_credit","verified_trades",
                                      "applied","live_authority")) and later["first"] is None
    assert later["scenario"]["reject"]
    assert synthetic["mode"]=="synthetic-only" and synthetic["complete_hypothesis"] is True
    assert not any(synthetic[k] for k in ("trusted","live_authority","verified_trades","official_credit"))
    assert not any(primary[k] for k in ("step_credit","verified_trades","live_authority"))
    assert strict["historical"] and strict["post_hoc_exploratory"] and strict["overlapping"]
    assert not any(strict[k] for k in ("passed","accepted_for_live_use","new_quote_pairs",
                                      "new_market_evidence","qualifying_cases","cleared_full_sales_minimum"))
    assert costs["historical_only"] and not costs["fresh_trades"] and not costs["live_authority"]
    assert model["history"]==primary["stats"] and model["cross"]==primary["detail"]
    assert model["periods"]==json.loads(data[P+"ops/Periods.json"])
    assert set(model["order"])==set(model["history"])==set(model["cross"])==set(model["periods"])
    assert model["order"]==["0","47","daily","43","41","37","35","31","29","27","25"]
    core=model["history"]["0"]
    assert [core[w]["cases"] for w in ("full","restart")]==[40,40]
    assert all(model["history"][k]["restart"]["counts"]["no_best"]==0 for k in model["order"])
    assert core["full"]["counts"]["no_asset"]==2 and core["restart"]["counts"]["cash"]==5
    assert model["periods"]["0"]["full"]["always"]==0
    assert model["history"]["47"]["full"]["counts"]["control"]==0
    assert model["history"]["47"]["restart"]["counts"]["cash"]==4
    assert [core[w]["days"] for w in ("full","restart")]==[487,122]
    assert core["full"]["counts"]["cash"]==30
    previous=json.loads(data[P+"ops/Tenth.json"])
    no_charge={}
    for window in ("full","restart"):
        values=[Decimal(a["drop_free"]) for a in previous["detail"]["0"][window]["items"]]
        values+=[Decimal(a["free_cash"]) for k,a in primary["new_rule"].items()
                 if k.startswith(window+"|")]
        assert len(values)==40 and all(a!=8 for a in values)
        assert sum(a>8 for a in values)==model["cross"]["0"][window]["free"]
        no_charge[window]=dict(above=sum(a>8 for a in values),equal=0,below=sum(a<8 for a in values))

    tenth={key(row):row for row in rows(data,"ideas/round47")}
    rejected={key(row):row for row in rows(data,"ideas/round49")}
    charges={key(row):row for row in rows(data,"costs/round51")}
    assert len(tenth)==len(rejected)==8 and tenth.keys()==rejected.keys()
    assert all(Decimal(rejected[k]["cash"]) < Decimal(tenth[k]["cash"]) for k in tenth)
    for k in tenth:
        assert all(Decimal(charges[k][field])==Decimal(tenth[k][field])
                   for field in ("sales","cash","no_best","no_asset"))
    def over(variants,field):
        return sum(Decimal(r[field])>8 for r in variants)
    assert len(charges)==16 and all(not int(r["unresolved"]) for r in [*charges.values(),*rejected.values()])
    original=[r for k,r in rejected.items() if k[0]=="full"]
    by_feed={feed:sorted({int(r["sales"]) for r in original if r["feed"]==feed})
             for feed in ("binance","kucoin")}
    assert by_feed=={"binance":[27],"kucoin":[28]}
    assert over(rejected.values(),"cash")==2 and over(rejected.values(),"no_best")==0
    stresses={}
    for fee in (600,30000):
        variants=[r for k,r in charges.items() if k[-1]==fee]
        assert len(variants)==4 and over(variants,"no_asset")==0
        assert over(variants,"cash")== (4 if fee==600 else 0)
        stresses[str(fee)]=dict(cases=4,above_cash=over(variants,"cash"),without_top_asset=0)
    assert sum(int(row["sales"]) for (w,_,_),row in tenth.items() if w=="restart")==96
    totals=later["scenario"]["totals"]["all"]
    assert [totals[k] for k in ("rows","market","preliminary","usable","approved")]==[90,76,6,0,0]
    return dict(version=1,task="PIP-405",published=BASE[PAGE],steps=SCORE,
                fresh_trades=0,official_credit=0,live_authority=False,
                next_condition="First original qualifying market with both risk approvals and independent review.",
                PIP387=dict(reviews=90,verified_market_reviews=76,preliminary=6,usable=0,approved=0,delay_rejected=True),
                primary=dict(rules=10,feeds=2,fees=2,full_days=487,restart_days=122,
                             overlapping=True,cases_per_start=40,full_above_cash=30,restart_above_cash=5,
                             full_without_top_asset=2,restart_without_best_sale=0,
                             tenth_restart_sales_repeated=96,qualified=0,
                             after_excluding_top_asset_and_modeled_costs=no_charge),
                excluded_from_primary={
                  "PIP-395":dict(cases=8,ahead_of_tenth=0,full_sales_per_case={k:v[0] for k,v in by_feed.items()},
                                 above_cash=2,without_best_sale=0,qualifying=0),
                  "PIP-400":dict(unit="microdollars_per_side",reused_controls=8,
                                 stresses=stresses,qualifying=0)})
