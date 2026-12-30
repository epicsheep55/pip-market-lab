"""Synthetic-only challenge of the 60-cent local preview. No observation adapter."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
parse=run_path(str(HERE/"safety.py"))
attacks=run_path(str(HERE/"attacks.py"))
need=parse["need"]


def check(data,html):
    page=parse["Page"](html)
    t,d=page.text,page.named
    need(page.links=={"Lab.html":"lab","NativeTest.html":"simulated costs","Roadmap.html":"roadmap"},"ambiguous local references")
    for phrase in ("synthetic preview only","invented examples","no public results","order only","indicative entry price",
                   "full minimum quantity","review on time","partial screens","missing screens","no position is refilled",
                   "$7.40 in cash","0.74% tolerance each way","40¢ and 80¢","earlier $10 comparison","50¢ and 75¢",
                   "actual fees, setup and funded outcomes remain unknown","cannot establish execution or profit",
                   "no market credit or paper sales","no wallet access or trades"):
        need(phrase in t,"missing "+phrase)
    need(not re.search(r"\b(?:0 of 0|0/0|0\.3¢|profitable|trading enabled|guaranteed profit|approved|live results)\b",t),"false inference")
    need(t.index("synthetic preview only")<t.index("verified pairs per assignment"),"late preview warning")
    need(d["record"]=="all 12 original positions","positions mistaken for completed screens")
    need({"preflight":"stopped before the first screen","interrupted":"interrupted example",
          "complete":"completed example"}[data["closure"]] in t,"wrong closure")
    need(html.count('scope="row"')==12 and html.count('scope="col"')==4,"table headings")
    need(re.findall(r'<tr id="screen-(\d+)">',html)==list(map(str,range(1,13))),"chronology")
    counts=Counter()
    matched=[]
    for pos in data["positions"]:
        i=pos["position"]
        state=pos["state"]
        need(d[f"screen-{i}"].startswith(f"{i} {state} "),"state shifted")
        counts["partial"]+=state=="partial"
        counts["unseen"]+=state=="missing"
        for j in range(1,4):
            cell=d[f"slot-{i}-{j}"]
            if j>len(pos["slots"]):
                need(cell==("unknown" if state in ("missing","interrupted") else "no pick"),"unknown or empty conflation")
                continue
            r=pos["slots"][j-1]
            k=r["stage"]
            need(cell.startswith({"screen":"screening","size":"sizing","reverse":"resale"}.get(k,k)+" "),"wrong slot")
            if k in ("timing","missing"):
                need(("assigned" if r["assigned"] else "held") in cell,"ambiguous denominator")
            if k=="repeat":
                counts["repeats"]+=1
            elif r["assigned"]:
                counts["assigned"]+=1
            else:
                counts["held"]+=1
            if k=="verified":
                need(r["assigned"] and r["reason"]=="matched" and r["minimum"]==591153,"unsupported pair")
                matched.append((i,j))
    a=counts["assigned"]
    v=len(matched)
    counts["verified"]=v
    for key in ("verified","assigned","held","partial","repeats","unseen"):
        need(d[key]==str(counts[key]),"count "+key)
    need(d["availability"]==(f"{v} of {a}" if a else "no estimate"),"denominator")
    need(("availability cannot be estimated" in t)==(a==0),"zero assignments")
    need(("model-title" in d)==bool(v) and ("2¢ each way" in t)==bool(v),"unsupported fee illustration")
    shown=re.findall(r"screen (\d+), slot (\d+) · 59\.1153¢ minimum · 55\.1153¢ after fees",t)
    need([(int(i),int(j)) for i,j in shown]==matched,"illustration bound to wrong row")
    return True


def run():
    digest=sha256((BASE.parents[1]/"operator/sixty/Plan.md").read_bytes()).hexdigest()
    need(digest=="700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860","plan changed")
    fixtures=run_path(str(BASE/"precision/fixtures.py"))["cases"]()
    render=run_path(str(BASE/"render.py"))["render"]
    invalid=0
    seen=set()
    for label,data in attacks["attack"](fixtures):
        key=json.dumps(data,sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        try:
            render(data)
        except ValueError as error:
            need(not any(bad in str(error) for bad in attacks["HOSTILE"]),"unsafe error")
            invalid+=1
        else:
            raise ValueError("accepted "+label)
    valid=fixtures|attacks["stress"]()
    for name,data in valid.items():
        copy=deepcopy(data)
        check(data,render(copy))
        need(copy==data,"mutated record "+name)
    base=fixtures["mixed"]
    source=render(base)
    broken=0
    for altered in attacks["html_attacks"](source):
        try:
            check(base,altered)
        except ValueError:
            broken+=1
        else:
            raise ValueError("accepted page alteration")
    print("PASS",len(valid),"synthetic examples,",invalid,"unique invalid records and",broken,"unsafe page variants rejected")
    return True


if __name__=="__main__":
    run()
