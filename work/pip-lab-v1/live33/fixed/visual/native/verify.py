"""Read-only, offline recheck of separate component tests and local layout receipts."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
from struct import unpack

HERE = Path(__file__).resolve().parent
COST = HERE.parents[1]/"costs/eight/public"
PAGE = "NativeTest.html"
SHA = "ec9a451b366ff2afbc6e3639b8f853f51f7ea6345c6a5d0ec1941c977c58ccc1"
LINKS = ["Roadmap.html","EightDollars.html","Coverage.html"]
WIDTHS = [320,360,370,371,375,390,412,428,429,540,570,571,768,880,881,900,1000,1001,1024,1280,1440]


def need(ok, why):
    if not ok:
        raise ValueError(why)


def pinned(path, expected):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == expected, path.name)
    return raw


def costs():
    """Replay the eight saved cost examples unchanged. No reader or planner calls."""
    pinned(COST/"project.py","3dafb55cb041e4d7252948503a7f4b1211d9d330197cac2c3110cbe3817e3adc")
    examples = json.loads(pinned(COST/"Examples.json","e7c7d318400dd1a63c8a14a1ee96db3259e9b3d5b375173b58c7412e1123e69c"))
    saved = json.loads(pinned(COST/"Result.json","b856bdcc99db7234ed4894279c0e9f31d5894a7c2f33347b91a5d5f9289672f0"))
    project = run_path(str(COST/"project.py"))["project"]
    need(len(examples)==8 and {k:project(v) for k,v in examples.items()}==saved["projections"], "cost examples")
    for result in saved["projections"].values():
        need(result["verified_trades"]==0 and result["live_authority"] is False and
             all(result[k] is None for k in ("actual_fee","actual_profit","actual_rent","eligibility")),"actual claim")


def bad_amounts(page, all_values, check):
    """Test for omitted, repeated and altered labels, swapped columns and changed units."""
    bad=[]
    for key,value in all_values.items():
        start=f'id="{key}">'
        need(page.count(start+value+"<")==1,key)
        bad.extend((page.replace(start+value,start),
                    page.replace("</main>",f'<b {start}{value}</b></main>'),
                    page.replace(start+value,start+"999")))
    for old,new in [("Order<small>","Build<small>"), ("Reference</th>","Ceiling</th>"),
                    ("$1 per USDC","$2 per USDC"), ("$60 per SOL","$6 per SOL"),
                    ("50,000 lamports per leg","500 lamports per leg"),
                    ("754,475 lamports","754,474 lamports"),("round up","round down")]:
        bad.append(page.replace(old,new,1))
    for i,altered in enumerate(bad):
        need(altered!=page, f"missing control {i}")
        try:
            check(altered)
        except AssertionError:
            continue
        raise ValueError(f"alteration {i} accepted")
    return len(bad)


def layout(values):
    log = json.loads((HERE/"Layout.json").read_bytes())
    need(log["sources"][PAGE] == SHA and set(log["sources"]) == {PAGE,*LINKS}, "tested sources")
    need(log["sources"]["Coverage.html"] == "c2b7f65f0f0521f17285ad36e5d8e45a5882d15e4f348f16eb36565a96b75865", "coverage source")
    need(log["exceptions"]==log["external_requests"]==0, "offline")
    need([r["width"] for r in log["layouts"]]==WIDTHS, "widths")
    for r in log["layouts"]:
        w = r["width"]
        need(r["page"]==w and not r["bad"] and r["links"]==LINKS, f"geometry {w}")
        need(r["labels"]==values and r["rows"]==[7,4] and r["sideBySide"]==(w>880), f"display {w}")
    need(log["navigation"]==[dict(width=w,tabs=i,target=k)
        for w in (390,1280) for i,k in enumerate(LINKS,1)], "Tab and Enter")
    for k,w in (("Phone.png",390),("Desktop.png",1280)):
        raw=pinned(HERE/k,log["images"][k])
        h=next(r["height"] for r in log["layouts"] if r["width"]==w)
        need(raw[:8]==b"\x89PNG\r\n\x1a\n" and unpack(">II",raw[16:24])==(w,h),k)


def run():
    need(__debug__, "Use normal Python with assertions enabled")
    page=pinned(HERE/PAGE,SHA).decode("utf8")
    costs()
    precision=run_path(str(HERE/"precision/verify.py"))
    critic=run_path(str(HERE/"critic/review.py"))
    need(precision["check"](page) and critic["check"](page),"independent checks")
    values=precision["amounts"]()
    need(bad_amounts(page,values,precision["check"])==67 and critic["negatives"](page)==30,"negative controls")
    layout(values)
    owners=json.loads((HERE/"Owners.json").read_bytes())
    need([o["id"] for o in owners]==["visual","precision","critic"],"owners")
    for doc in (HERE/"Review.md",HERE/"critic/Challenge.md"):
        for path in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf-8")):
            need((doc.parent/path.split("#")[0]).is_file(),path)
    print("PASS 8 separate cost examples, 20 amounts, 67 label and 30 independent negative checks")
    print("PASS 21 widths, 6 keyboard checks, 2 local images", SHA)


if __name__=="__main__":
    run()
