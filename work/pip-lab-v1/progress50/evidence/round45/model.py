"""PIP-385. Reconstruct one specific frozen publication without executing page JavaScript."""
from hashlib import sha256
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[5]
PREFIX = "work/pip-lab-v1/progress50/"
STEPS = PREFIX+"steps/"
PAGE = "outputs/Pip-Strategies/Roadmap.html"
PROOF = STEPS+"Proof-1f6c84e55ab7.json"
QA = STEPS+"QA-1f6c84e55ab7-installed.json"
SOURCES = {
    PAGE:"1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124",
    PROOF:"dfa66693032cb369634fd440a4f8acdd16030d45c297cd8a297fc2584174c47b",
    QA:"644098c5bead9364d7c722cba49e1f47d4f3d98eabf8d80d0031a87a8e339543",
}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(name, pins):
    need(name in pins and (name in SOURCES or name.startswith(PREFIX)), "not in the approved publication")
    path=ROOT/name
    need(path.resolve()==path and path.is_file(), "unavailable reviewed source")
    content=path.read_bytes()
    need(sha256(content).hexdigest()==pins[name],"publication changed "+name)
    return content


def _object(items):
    data=dict(items)
    need(len(items)==len(data),"duplicate field")
    return data


def _constant(_):
    raise ValueError("non-finite value")


def extract(page):
    marker="const model="
    need(page.count(marker)==1 and page.count("<script>")==1,"one local JSON payload required")
    data=page.split(marker,1)[1]
    model,index=json.JSONDecoder(object_pairs_hook=_object,parse_constant=_constant).raw_decode(data)
    need(type(model) is dict and data[index:].startswith(";\n"),"invalid model")
    return model


def rebuild(records):
    """Use previous wording, new reviewed claims and selected fields from the signed-off tables."""
    def doc(name):
        return json.loads(records[PREFIX+name],object_pairs_hook=_object,parse_constant=_constant)
    prior=extract(records[STEPS+"Previous-92bbd33c3b17.txt"].decode())
    config=doc("steps/NineReview.json")
    current=doc("ops/Ninth.json")
    spec=doc("steps/Next.json")
    sizes=doc("steps/size/Conditional.json")
    market=doc("evidence/round43/Progress.json")
    need(market==current["sample"]["funnel"] and not current["live_authority"]
         and current["verified_trades"]==0,"research evidence boundary changed")
    steps=prior["steps"]
    for s,base,note in zip(steps,spec["steps"],config["notes"],strict=True):
        need(all(s.get(k)==base.get(k) for k in ("title","who","measure","gone","n","near")),
             "step register changed")
        s["observation"]=note
    steps[0]["proof"]="See the 30-minute sample"
    layout="capital_cents tier_bps size bridge plan_cents deposit principal recover required possible".split()
    examples=[{key:item[key] for key in layout} for item in sizes["rows"]]
    hist=current["stats"]
    controls=["0","daily"]+sorted((k for k in hist if k not in ("0","daily")),key=int,reverse=True)
    need(len(controls)==10,"incomplete rule menu")
    links={k:prior["links"][k] for k in ("proof","growth","handoff","plan","work","owners")}
    def local(path):
        need(PREFIX+path in records,"missing publication reference")
        return "../../"+PREFIX+path
    links["proof"]=local(config["sample"])
    links["owners"]=local(config["teams"])
    for name in hist:
        if name=="daily":
            continue
        links["hist"+name]=links["owners"] if name=="0" else local("ideas/round"+name+"/Review.md")
    links.update(histdaily=local("evidence/round41/Review.md"),diagnosis=local("execution/round43/Review.md"),
                 charges=local("costs/round43/Review.md"),case=local("steps/size/README.md"))
    lead="One example had both prices. It failed the cost check. No rule has shown repeatable gains after costs."
    need(lead in records[STEPS+"milestones.py"].decode(),"reviewed lead missing")
    return dict(title=spec["title"],lead=lead,steps=steps,sizes=examples,history=hist,funnel=current["sample"]["funnel"],
                reasons=current["sample"]["reason_counts"],order=controls,asof=config["asof"],links=links)


def encode(model):
    return json.dumps(model,ensure_ascii=False,allow_nan=False).replace("<",r"\u003c")


def load_publication():
    proof=json.loads(read(PROOF,SOURCES))
    qa=json.loads(read(QA,SOURCES))
    emitted=read(PAGE,SOURCES)
    pins=proof["source"]
    need(len(pins)==133 and qa["pin"]==proof["page"]==SOURCES[PAGE],"wrong release")
    records={key:read(key,pins) for key in pins}
    src=json.loads(records[STEPS+"NineReview.json"])
    need(proof["prior"]==src["prior"]==pins[STEPS+"Previous-92bbd33c3b17.txt"],"wrong predecessor")
    need(len(src["verified"])==126 and all(pins[PREFIX+k]==v for k,v in src["verified"].items()),
         "review metadata differs")
    need(qa["reader"]==pins[STEPS+"milestones_layout.cjs"],"QA reader mismatch")
    model=rebuild(records)
    template=records[STEPS+"Milestones.html"].decode()
    need(template.count("@@MODEL@@")==1,"unbound model")
    body=encode(model)
    need(template.replace("@@MODEL@@",body).encode()==emitted,"reconstruction mismatch")
    page=emitted.decode()
    need(encode(extract(page))==body,"embedded JSON differs")
    return model,page,dict(SOURCES,**pins)


def proof(model,html):
    need(encode(extract(html))==encode(model),"installed document and data differ")
    return dict(result=dict(page_sha256=sha256(html.encode()).hexdigest(),bytes=len(html.encode()),
                model_sha256=sha256(encode(model).encode()).hexdigest(),same_bytes=True,inputs=133,
                verified_research_pins=126,rule_count=9,live_authority=False,roadmap_credit=0),
                issues=[])
