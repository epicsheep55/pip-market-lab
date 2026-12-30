"""Read only the four specified operator receipts, predeclared readers and this audit."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
STUDY=ROOT.parent/"operator/study"
PINS={
    "Registered.md":"5bcb148fc0e7284ae4335fabe14f2c92fae6b748d6702473c566b28a19bf1c7d",
    "Preflight.json":"826872afd5d7d7b2af500f7d08e845b324de418d244751e3a686150c0528128e",
    "one/Research.json":"b3d42a179cbcfc0a405af8da6d061b0c1b8bafde73db5a1c835e2e8682c3314c",
    "one/Observations.json":"fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3",
}
REVIEWED="b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062"
READER="d37b473fd023109d026b9367e06cf1a187029720e147f920bc1a8216aa9f050c"
OWN=("verify.py","Review.md","Owners.json","controls/check.py","critic/check.py","critic/strict_spacing.py","critic/Seal.json")


def hash_of(path):
    if not path.resolve().is_relative_to(ROOT.parent) or path.is_symlink():
        raise ValueError("Unexpected source")
    return sha256(path.read_bytes()).hexdigest()


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    raw={}
    for n,pin in PINS.items():
        data=(STUDY/n).read_bytes()
        assert sha256(data).hexdigest()==pin,n
        raw[n]=data
    pre=json.loads(raw["Preflight.json"])
    reg=json.loads(raw["one/Research.json"])
    assert pre["offline_pass"] is True and pre["network"] is False
    assert reg==pre["release"] | {k:reg[k] for k in ("sealed_us","start_us","until_us")}
    assert set(reg)-set(pre["release"])=={"sealed_us","start_us","until_us"}
    assert reg["plan"]==PINS["Registered.md"] and reg["prior_last_scan"]==17769
    assert reg["sealed_us"]+5_000_000==reg["start_us"]==reg["until_us"]-1_800_000_000
    assert reg["network_retries"]==0 and reg["first"]==1 and reg["scheduled"]==list("ABBABAABABBA")
    profile=reg["profile"]
    assert profile["cash"]==profile["equity"]==10.0 and profile["reference_only"] is True
    assert all(profile[k] is False for k in ("armed","funded","connected","authorized","pending"))
    assert reg["readers"]["field/Reader.json"]==READER and len(reg["readers"])==7
    for n,pin in reg["readers"].items():
        assert hash_of(ROOT/n)==pin,n
    manifest=json.loads((ROOT/"field/Reader.json").read_bytes())
    for n,pin in manifest["files"].items():
        assert hash_of(ROOT/"field"/n)==pin,n
    reader=run_path(str(ROOT/"field/second.py"))
    projection=raw["one/Observations.json"]
    data=reader["decode"](projection)
    assert all(data[name]==reg[name] for name in ("start_us","until_us"))
    answer=reader["calculate"](projection)
    exact=reader["canonical"](answer)
    assert exact==(HERE/"Reviewed.json").read_bytes() and sha256(exact).hexdigest()==REVIEWED
    assert len(exact)==3805 and exact.endswith(b"}")
    assert not answer["breaches"] and not answer["unresolved_positions"]
    assert answer["market"]==[1,4] and answer["fresh_sales"]==[0,100]
    assert not any(answer[k] for k in ("application_evidence","live_authority","market_reviewed",
                                       "verified_trades","credit_added"))
    control=run_path(str(HERE/"controls/check.py"))["proof"](data)
    challenger=run_path(str(HERE/"critic/check.py"))["proof"](data)
    assert sha256(reader["canonical"](control)).hexdigest()=="dc0869ea186a026fb1cfa27c20f6b30d889e65af67491fab17a27f3f2c9f5221"
    assert hash_of(HERE/"critic/Seal.json")=="d468b73c4014bbd3f5727fa6f58c41f2ce268261c719106c1c01352155ec15cb"
    assert json.loads((HERE/"critic/Seal.json").read_bytes())["result"]==challenger
    assert b"approximately 30 seconds apart with no overlap" in raw["Registered.md"]
    try:
        run_path(str(HERE/"critic/strict_spacing.py"))["proof"](data)
    except ValueError as reason:
        assert str(reason)=="early cycle"
    else:
        raise AssertionError("Original strict timing challenge changed")
    assert control["spacing_us"]==challenger["timing_us"]["start_gap_range"]==[29995859,30016101]
    assert challenger["timing_us"]["below_30s_positions"]==[5,11]
    assert challenger["timing_us"]["overlapping_screens"]==0
    assert control["selected"]==challenger["slots"]==36 and control["held"]==len(challenger["held"])==3
    assert control["screened"]==challenger["original"]==8 and control["repeats"]==challenger["repeats"]==28
    assert control["assigned"]==challenger["assigned"]==answer["assigned"]==5
    assert control["changed_size_repeats"]==challenger["repeats_at_another_size"]==15
    assert challenger["comparable_round_size_cells"]==0
    counts=Counter()
    by_arm={"A":Counter(),"B":Counter()}
    slots=[]
    failures=[]
    seen={}
    for block in answer["rounds"]:
        r=block["round"]
        assert [x["position"] for x in block["positions"]]==list(range(4*r-3,4*r+1))
        for pos in block["positions"]:
            assert not pos["empty"] and not pos["missing"]
            by_arm[pos["arm"]].update(pos["rows"])
        for group in block["groups"]:
            arm=group["arm"]
            label="order" if arm=="A" else "build"
            key=(r,group["amount"],arm)
            assert key not in seen
            seen[key]=group["availability"]
            counts.update(group["counts"])
            assert group["still_fresh"]==0 and group["assigned"]==len(group["decisions"])
            for x in group["decisions"]:
                assert x["status"]=="failure" and x["gross_ratio"] is None and x["reason"]=="entry_refused"
                slots.append([x["position"],x["slot"],label,group["amount"]])
                failures.append([x["position"],x["slot"],arm,group["amount"],x["first_code"]])
    assert sorted(slots)==control["position_slot_method_units"]
    assert sorted(failures)==challenger["refusals"]
    assert dict(counts)==challenger["outcomes"]==dict(success=0,failure=5,late=0,missing=0)
    assert by_arm=={"A":dict(repeat=13,preflight_blocked=1,assigned=4),
                    "B":dict(repeat=15,preflight_blocked=2,assigned=1)}
    for cell in challenger["by_round_and_size"]:
        for arm,name in (("A","order"),("B","build")):
            # The frozen reader omits unused non-target rows. These have no rate.
            assert seen.get((cell["round"],cell["amount"],arm))==cell[name+"_availability"]
    assert [r["id"] for r in json.loads((HERE/"Owners.json").read_bytes())]==["evidence50","controls","critic"]
    linked={HERE/n for n in OWN}|{HERE/"Reviewed.json",HERE/"Verification.json",ROOT/"field/second.py"}|{STUDY/n for n in PINS}
    for link in re.findall(r"\]\(([^)]+)\)",(HERE/"Review.md").read_text(encoding="utf-8")):
        assert (HERE/link).resolve() in linked,link
    receipt=dict(inputs=PINS,reader=READER,reviewed=REVIEWED,reviewed_bytes=len(exact),
                 local={n:hash_of(HERE/n) for n in OWN},control=control,challenge=challenger,
                 registration_matches=True,by_arm=by_arm,market=[1,4],fresh_sales=[0,100],
                 scope="Anonymous reference only. No comparison winner.",verified_trades=0,live_authority=False)
    return (json.dumps(receipt,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()


if __name__=="__main__":
    receipt=verify()
    if receipt!=(HERE/"Verification.json").read_bytes():
        raise ValueError("Closed audit changed")
    print("Reviewed",REVIEWED)
    print("Verification",sha256(receipt).hexdigest())
    print("12 positions. 36 rows. 28 repeats. 3 held. 5 entry refusals. No paired comparison.")
