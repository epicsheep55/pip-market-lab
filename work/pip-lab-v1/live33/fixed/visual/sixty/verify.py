"""Synthetic-only checks. Reads no market outcome or service."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from struct import unpack
import re

HERE=Path(__file__).resolve().parent
LINKS=["Lab.html","NativeTest.html","Roadmap.html"]
WIDTHS=[320,360,375,390,400,401,428,480,481,520,521,600,700,701,768,870,871,1024,1280,1440]
digest=lambda b:sha256(b).hexdigest()


def verify():
    if not __debug__:
        raise ValueError("Enable assertions")
    fixtures=run_path(str(HERE/"precision/fixtures.py"))
    checks=run_path(str(HERE/"precision/render_check.py"))["run"]()
    assert checks==dict(valid=7,malformed=11,altered=126,screens=84,slots=252)
    assert run_path(str(HERE/"critic/review.py"))["run"]()
    render=run_path(str(HERE/"render.py"))["render"]
    data=json.loads((HERE/"Layout.json").read_bytes())
    assert data["external_requests"]==data["exceptions"]==0
    records=fixtures["cases"]()
    assert set(data["layouts"])==set(records)
    for name,rec in records.items():
        assert rec==json.loads((HERE/"precision/synthetic/inputs"/(name+".json")).read_bytes())
        html=render(rec)
        assert digest(html.encode())==data["sources"][name+".html"]
        if name=="mixed":
            assert html.encode()==(HERE/"Sixty.html").read_bytes()
        rows=data["layouts"][name]
        assert [r["width"] for r in rows]==WIDTHS
        for row in rows:
            assert not row["bad"] and row["width"]==row["page"] and row["links"]==LINKS
            assert row["banner"] and row["labels"]==fixtures["counts"](rec)
            assert row["cells"]==36 and row["rows"]==[f"screen-{i}" for i in range(1,13)]
    assert data["navigation"]==[dict(width=w,tabs=i,name=x) for w in (390,1280) for i,x in enumerate(LINKS,1)]
    assert {(r["case"],r["width"]) for r in data["semantics"]}=={(c,w) for c in ("mixed","zero","interrupted") for w in (390,1280)}
    assert all(r["roles"]==dict(table=1,columnheader=4,rowheader=12,cell=36,link=3) for r in data["semantics"])
    assert set(data["images"])=={p+n+".png" for p in ("","Zero","Interrupted") for n in ("Phone","Desktop")}
    for name,meta in data["images"].items():
        raw=(HERE/name).read_bytes()
        assert raw[:8]==b"\x89PNG\r\n\x1a\n" and digest(raw)==meta["sha256"]
        assert unpack(">II",raw[16:24])==(meta["width"],meta["height"])
        assert meta["width"]==(390 if "Phone" in name else 1280)
    assert [o["id"] for o in json.loads((HERE/"Owners.json").read_bytes())]==["visual","precision","critic"]
    for doc in (HERE/"Review.md",HERE/"critic/Challenge.md"):
        for filename in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf8")):
            assert (doc.parent/filename).is_file(),filename
    print("PASS 7 previews at 20 widths, 6 keyboard paths, 6 images, 84 positions and 252 slot labels")
    print("Synthetic only",data["sources"]["mixed.html"])


if __name__=="__main__":
    verify()
