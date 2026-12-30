"""Verify only local dated inputs, published text and offline browser evidence."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from struct import unpack
import re

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "operator/coverage"
PAGE = "Coverage.html"
PAGE_HASH = "c2b7f65f0f0521f17285ad36e5d8e45a5882d15e4f348f16eb36565a96b75865"
LINKS = ["PriceComparison.html", "Roadmap.html"]
WIDTHS = [320,360,380,381,390,420,540,541,600,700,701,768,900,901,1024,1280,1440]


def need(ok, label):
    if not ok:
        raise ValueError(label)


def pinned(path, expected):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == expected, path.name)
    return raw


def replay():
    out = json.loads(pinned(STUDY/"Outcome.json", "35e0c6fc5f375fd75ec667467fdf4a4a5387dfea50f820feb2568dce769a2c6a"))
    records = {k:json.loads(pinned(STUDY/"first"/k, v)) for k,v in out["hashes"].items()}
    reg, stream = records["Research.json"], records["Discovery.json"]
    pinned(STUDY/"Hypothesis.md", reg["registered"])
    pinned(STUDY/"allocation.py", reg["chooser"])
    events = stream["events"]
    original = run_path(str(STUDY/"allocation.py"))["evaluate"](events)
    need(all(out[k] == v for k,v in original.items()), "frozen allocation replay")
    need(out["positions"] == out["partial"] == out["control"] == out["rotated"] == 12
         and out["slots"] == 36 and out["full_source"] == 0, "coverage")
    need(out["no_extra_screen_reads"] and out["complete_paired_stream"] and not out["unique_pass"]
         and out["profit_estimate"] is None, "conditions")
    for k in ("additional", "control_lost", "replacements", "upper", "screens_with_option", "only_earlier", "market_credit"):
        need(out[k] == 0, k)
    prior = json.loads(pinned(STUDY.parent/"study/one/Observations.json", reg["prior"]))
    need(max(c["review_us"] for c in prior["cycles"]) < reg["sealed_us"] < events[0]["start_us"], "separate windows")
    need(len({r["coin"] for c in prior["cycles"] for r in c["rows"]}) == 8, "prior distinct")


def receipts():
    log = json.loads((HERE/"Layout.json").read_bytes())
    need(log["sources"][PAGE] == PAGE_HASH and set(log["sources"]) == {PAGE,*LINKS}, "browser source")
    need(log["exceptions"] == log["external_requests"] == 0, "offline")
    need([x["width"] for x in log["layouts"]] == WIDTHS, "layout widths")
    for row in log["layouts"]:
        w = row["width"]
        need(row["page"] == w and not row["bad"] and row["links"] == LINKS, f"geometry {w}")
        need(row["labels"] == ["45","13","12","0","36","24"] and 1.998 < row["ratio"] < 2.002, "visible totals")
        need(row["timeline"] == list(map(str,range(1,13))) and row["rows"] == (2 if w <= 540 else 1), "timeline")
        hint, idle, slot = ("rgb(138, 241, 213)", "rgb(36, 49, 63)", "rgb(255, 208, 142)")
        need(row["colors"] == [hint]*4 + [idle]*2 + [slot] + [idle]*5, "markers")
    need(log["navigation"] == [dict(width=w, tabs=i, target=k)
         for w in (390,1280) for i,k in enumerate(LINKS,1)], "Tab and Enter")
    for k,w in (("Phone.png",390),("Desktop.png",1280)):
        raw = pinned(HERE/k, log["images"][k])
        h = next(row["height"] for row in log["layouts"] if row["width"] == w)
        need(raw[:8] == b"\x89PNG\r\n\x1a\n" and unpack(">II",raw[16:24]) == (w,h), k)


def run():
    replay()
    html = pinned(HERE/PAGE, PAGE_HASH).decode("utf-8")
    for file, probe, total in (("precision/verify.py","challenge",18),("critic/review.py","negatives",26)):
        scope = run_path(str(HERE/file))
        need(scope["check"](html) and scope[probe](html) == total, file)
    receipts()
    owners = json.loads((HERE/"Owners.json").read_bytes())
    need({o["id"] for o in owners} == {"visual","precision","critic"} and len(owners)==3, "owners")
    for o in owners:
        need((HERE/o["file"]).is_file(), o["id"])
    for doc in (HERE/"Review.md", HERE/"critic/Challenge.md"):
        for path in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf-8")):
            need((doc.parent/path).is_file(),path)
    print("PASS 45 ranked, 13 hinted, 12 selected, 36 picks, 24 repeats, 0 additions")
    print("PASS 44 altered cases rejected, 17 widths, 4 keyboard routes, 2 images", PAGE_HASH)


if __name__ == "__main__":
    run()
