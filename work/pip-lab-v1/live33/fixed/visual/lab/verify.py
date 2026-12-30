"""Replay the publication audit and captured browser checks with Python 3.12 only."""
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from struct import unpack
import re

HERE=Path(__file__).resolve().parent
PUB=HERE.parents[5]/"outputs/Pip-Strategies"
checks=run_path(str(HERE/"checks.py"))
p=checks["precision"]
links={"Lab.html":["Roadmap.html","PriceComparison.html","Coverage.html","NativeTest.html","EightDollars.html"],
       "Coverage.html":["PriceComparison.html","Roadmap.html"],
       "NativeTest.html":["Roadmap.html","EightDollars.html","Coverage.html"]}


def verify():
    if not __debug__:
        raise RuntimeError("Enable Python assertions")
    data=json.loads((HERE/"Layout.json").read_bytes(),object_pairs_hook=p["strict"])
    assert data["external_requests"]==data["exceptions"]==0
    assert p["check_page"]()
    assert run_path(str(HERE/"critic/review.py"))["run"]()
    for name,digest in checks["SOURCES"].items():
        assert data["sources"][name]==sha256((PUB/name).read_bytes()).hexdigest()==digest
        assert [r["width"] for r in data["geometry"][name]]==checks["WIDTHS"]
        for r in data["geometry"][name]:
            checks["check_geometry"](r,r["width"],links[name])
            if name=="Lab.html":
                assert r["bars"]==checks["BARS"] and r["labels"]==checks["LABELS"]
    assert list(data["states"])==list(map(str,checks["WIDTHS"]))
    for rows in data["states"].values():
        checks["check_rows"](rows)
    sequence=["Roadmap.html","Order","Build","Order","ceiling","reference","ceiling",
              "no_new_deposit","one","two","unknown","no_new_deposit"]+links["Lab.html"][1:]
    expected_links=[]
    for device in ("Phone","Desktop"):
        checks["check_rows"](data["inputs"][device])
        checks["check_ax"](data["accessibility"][device])
        assert data["keys"][device]==[dict(id=x,visible=True) for x in sequence]
        assert data["fallback"][device]==dict(link="NativeTest.html",caption="Read the full static comparison",
                                             visible=True,noControls=True,fits=True)
        for page,nav in links.items():
            for i,href in enumerate(nav,1):
                expected_links.append(dict(device=device,page=page,href=href,tabs=i+(3 if page=="Lab.html" and i>1 else 0)))
    assert data["links"]==expected_links
    expected_images={name+".png" for d in ("Phone","Desktop") for name in (d,d+"Two",d+"Unknown","NativeTest"+d,"Coverage"+d)}
    assert set(data["images"])==expected_images
    for name,meta in data["images"].items():
        raw=(HERE/name).read_bytes()
        assert sha256(raw).hexdigest()==meta["sha256"] and raw[:8]==b"\x89PNG\r\n\x1a\n"
        assert unpack(">II",raw[16:24])==(meta["width"],meta["height"])
        assert meta["width"]==(390 if "Phone" in name else 1280)
    for page in (HERE/"Review.md",HERE/"critic/Challenge.md"):
        for path in re.findall(r"\]\(([^)]+)\)",page.read_text(encoding="utf8")):
            assert (page.parent/path).is_file(),path
    assert [o["id"] for o in json.loads((HERE/"Owners.json").read_bytes())]==["visual","precision","critic"]
    print("PASS 32 widths, 512 states, 16 touch and 16 mouse choices, 20 keyboard destinations and two no-script routes")
    print("PASS 10 images, zero external requests or exceptions",data["sources"]["Lab.html"])


if __name__=="__main__":
    verify()
