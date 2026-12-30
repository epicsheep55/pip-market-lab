"""Check the actual page, offline evidence and screenshot receipts without a browser."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from struct import unpack
import re

HERE=Path(__file__).resolve().parent
HASHES={
    "ThreeDays.html":"f885a0af6d0aace0c5f7ec5668863e3f6be84d47467467d7fff8edf8b8a9b6e9",
    "Desktop.png":"c686b1b32afdb9e1bf1758e3e7cf5194b9d4636dd2748308f9f4d3cb3ac1978b",
    "Phone.png":"fd54c7d7817370e689935c60176471e464168e7950c390b87dd368ec106d17a2",
    "../../ideas/three_days/Result.json":"5d825913153f4741a8ba3774d6f939d2880871575a89698a6a02040475f4cff4",
    "../../robustness/three_days/Result.json":"7992e4a39a9cbd845c78692217765fda4b7de8e3904a352f2a5dfea2255dfb57",
    "../../../../progress50/ideas/round59/Review.md":"ca9c95bf69378026644524e36dc5c383c8f01d86d72d68040bfb77cc11520fd3",
    "../../../../progress50/ideas/round59/Plan.md":"7bc43ebe0ec380c7698dbd65c1b893549b036ebce1e3bb77609fa4819e6a8a89"
}
WIDTHS=[320,340,360,365,366,375,390,412,428,530,531,600,740,768,790,791,820,930,931,1024,1152,1280,1440,1920]


def verify():
    if not __debug__:
        raise ValueError("Enable assertions")
    for filename,pin in HASHES.items():
        assert sha256((HERE/filename).read_bytes()).hexdigest()==pin,filename
    page=(HERE/"ThreeDays.html").read_text(encoding="utf8")
    exact=run_path(str(HERE/"precision/verify.py"))
    assert exact["check"](page)
    expected=exact["expected"]()
    assert len(expected)==35
    assert run_path(str(HERE/"critic/review.py"))["run"]()
    for label in ("42¢ minimum","lower of 62¢ and 10% of free cash","15% price drop","worsened each price by 0.1%",
                  "Peak realized balance","Best closing cash","Amounts rounded"):
        assert label in page,label
    log=json.loads((HERE/"Layout.json").read_bytes())
    assert log["sha256"]==HASHES["ThreeDays.html"] and log["other_requests"]==log["exceptions"]==0
    assert [r["width"] for r in log["layouts"]]==WIDTHS
    for row in log["layouts"]:
        w=row["width"]
        assert row["page"]==w and not row["bad"] and row["labels"]==expected and row["offline"]
        assert row["kpi"]==(2 if w<=790 else 1) and row["cols"]==(1 if w<=790 else 2)
        assert not row["focusable"] and row["status"]=="Rule rejected"
        assert abs(row["ratio"]-.6180862688/1.2395727864)<.0001
    assert [r["width"] for r in log["accessibility"]]==[390,1280]
    for row in log["accessibility"]:
        assert row["roles"]==dict(table=2,columnheader=8,rowheader=8,cell=24,link=0,button=0)
        assert row["titles"]==["487 days · Full history","122 days · Fresh $8 restart"]
    for name,width in (("Phone.png",390),("Desktop.png",1280)):
        raw=(HERE/name).read_bytes()
        height=next(r["height"] for r in log["layouts"] if r["width"]==width)
        assert raw[:8]==b"\x89PNG\r\n\x1a\n" and unpack(">II",raw[16:24])==(width,height)
        assert log["images"][name]==dict(width=width,height=height,sha256=HASHES[name])
    for doc in (HERE/"Review.md",HERE/"critic/Challenge.md"):
        for path in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf8")):
            assert (doc.parent/path).is_file(),path
    assert [x["id"] for x in json.loads((HERE/"Owners.json").read_bytes())]==["visual","precision","critic"]
    print("PASS 420 sale rows, 35 labels, 24 widths, 2 captures, 0 dependencies")
    print(HASHES["ThreeDays.html"])


if __name__=="__main__":
    verify()
