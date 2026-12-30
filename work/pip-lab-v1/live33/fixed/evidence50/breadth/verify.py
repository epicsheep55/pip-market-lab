"""Independent replay from the registration, its linked blocks and Discovery.json only."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
FIXED=HERE.parents[1]
ROOT=FIXED/"operator/coverage"
PINS={
    "Hypothesis.md":"e1f0b8b51d725f7b5c0f0b674c82d0c6dee04fcc0b72b2d51ebd777eb3527eeb",
    "first/Research.json":"faa74ec29cf518fe2786141c362416a57a4cde67e45962e6a0f28bd7b03d1208",
    "first/Block1.json":"a6cdfd70599d65b163d72c5e457fc80d1a55522e7ceb453ecf2f3ab13a02cdd5",
    "first/Block2.json":"f11d7227817619a7f260d5c5acd94b044c775b4aa6545dabbb030acb68afea46",
    "first/Block3.json":"227dc817f642b7d703e9aa8524e32a6a94712f01c12367d37e8f56534eb8a7df",
    "first/Discovery.json":"2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5"}
LOCAL={
    "../headroom/independent.py":"b2e521b7880c475985d18e69f3bd01cdff8e84617b406b81c7a2dfa67b2dc469",
    "controls/check.py":"5237e52739943c73fa8c186d7d84e35e3f2d5779cf771ae52edeff4074606fa9",
    "critic/check.py":"9ad36ab8fa9de2b957863d6d6f860dd45c14406209c6ee35a7e21f0904afa0f0",
    "critic/Seal.json":"17256fb84d89ed0404e26b755d65a6d3e53242d8c5827fea51810d3906dfb926",
    "Reviewed.json":"49fdfc2f9602b891a4074ee48fb050d4c59f7f06d7a18bb5286591afb30feebe"}


def checked(path,digest):
    if not path.resolve().is_relative_to(FIXED) or path.is_symlink():
        raise ValueError("Unexpected path")
    data=path.read_bytes()
    if sha256(data).hexdigest()!=digest:
        raise ValueError("Source changed "+path.name)
    return data


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def records():
    docs={n:checked(ROOT/n,h) for n,h in PINS.items()}
    reg=json.loads(docs["first/Research.json"])
    packet=json.loads(docs["first/Discovery.json"])
    assert reg["registered"]==PINS["Hypothesis.md"] and reg["cadence"]==30
    assert reg["chooser"]=="d2d62f33e7cf57c0fefaa1fa86dff97ac573dc01d9067a7668674f7bc80562d3"
    assert reg["prior"]=="fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3"
    assert reg["sealed_us"]<reg["start_us"]<reg["until_us"]==reg["start_us"]+600_000_000
    assert reg["maximum_seconds"]==600 and reg["positions"]==12
    prior=PINS["first/Research.json"]
    events=[]
    for i in (1,2,3):
        name="first/Block"+str(i)+".json"
        group=json.loads(docs[name])
        assert group["previous"]==prior and len(group["events"])==4
        prior=PINS[name]
        events.extend(group["events"])
    assert packet["end"]==prior and canonical(packet["events"])==canonical(events)
    assert not packet["issues"] and not packet["rejections"] and packet["halt"] is None
    assert packet["activity"]=={"dex_quotes":36,"gecko_lists":5,"listing":24}
    assert {key+"_200":val for key,val in packet["activity"].items()}==packet["http"]
    assert sum(packet["activity"].values())==sum(x["health"]["reads"] for x in events)==65
    for i,x in enumerate(events,1):
        assert x["position"]==i==x["health"]["position"]
        assert reg["start_us"]<=x["start_us"]<=x["finish_us"]<reg["until_us"]
        assert x["state"]==x["health"]["state"]=="partial" and x["health"]["invalid"]==0
        if i>1:
            assert x["start_us"]>events[i-2]["finish_us"] and x["start_ns"]>events[i-2]["finish_ns"]
    return packet


def verify():
    if not __debug__:
        raise RuntimeError("Use standard Python without -O")
    for name,pin in LOCAL.items():
        checked(HERE/name,pin)
    packet=records()
    events=packet["events"]
    scorer=run_path(str(HERE/"../headroom/independent.py"))["count"]
    # Remove the operator's proposed choice and edge count before replay.
    blinded=[{k:v for k,v in item.items() if k not in ("chosen","edges")} for item in events]
    estimate=scorer(blinded,no_extra_reads=True,check_choice=False)
    assert canonical(estimate)==(HERE/"Reviewed.json").read_bytes()
    assert estimate==scorer(events,no_extra_reads=True)
    assert estimate["positions"]==12 and estimate["verdict"]=="below_two"
    assert estimate["only_earlier"]==estimate["control_lost"]==estimate["replacements"]==0
    assert [t["position"] for t in estimate["traces"] if t["repeat_slots"]]==[7]
    assert sum(t["original_edges"] for t in estimate["traces"])==0
    assert sum(t["repeat_slots"] for t in estimate["traces"])==1
    controls=run_path(str(HERE/"controls/check.py"))["proof"](packet)
    critic=run_path(str(HERE/"critic/check.py"))["proof"](packet)
    assert sha256(canonical(controls)).hexdigest()=="5d16f5a6bad1dfb429b4efcc9660301b42de267191515f5ee7e3c08e224d4582"
    assert critic==json.loads((HERE/"critic/Seal.json").read_bytes())["proof"]
    assert controls["checks"]==183 and critic["full_source_result"] is None
    assert controls["baseline"]==critic["distinct_original"]==estimate["control"]==12
    assert controls["overlay"]==critic["distinct_retained"]==estimate["rotated"]==12
    assert controls["net"]==critic["actual_net"]==estimate["additional"]==0
    assert critic["maximum_net_additions"]==critic["relaxed_bound"]==estimate["upper"]==0
    assert critic["input_rows"]==controls["exposure"]["ranking_rows"]==526
    assert controls["repeats"]==24 and controls["exposure"]["partial_batches"]==24
    assert controls["exposure"]["direct_original"]==0
    assert controls["protection_groups"]==dict(first=12,repeat_leader=11,ready_or_surge=8,
                                               earlier_ready_or_surge=4,remaining_tier_2=1)
    ranking=[r for e in events for r in e["rows"]]
    qualify=lambda r:r["canonical"] and r["valid"] and r["tier"]>=1
    qualified={r["coin"] for r in ranking if qualify(r)}
    original={m for x in events for m in x["baseline"]}
    assert len(qualified)==13 and len(original)==12 and original<qualified
    outsider=qualified-original
    pre=[e["position"] for e in events if any(x["coin"] in outsider and qualify(x) for x in e["rows"])]
    assert pre==critic["qualifying_tier_outside_positions"]==[1,2,3,4]
    assert not set(pre).intersection(critic["nonleader_repeat_positions"])
    assert [x["id"] for x in json.loads((HERE/"Owners.json").read_bytes())]==["evidence50","controls","critic"]
    allowed={ROOT/k for k in PINS}|{HERE/k for k in LOCAL}|{HERE/k for k in ("Owners.json","verify.py","Verification.json")}
    for label in re.findall(r"\]\(([^)]+)\)",(HERE/"Review.md").read_text(encoding="utf-8")):
        assert (HERE/label).resolve() in allowed,label
    local=LOCAL|{n:sha256((HERE/n).read_bytes()).hexdigest() for n in ("verify.py","Owners.json","Review.md")}
    summary=dict(inputs=PINS,local=local,registration_blocks_match=True,
        reported_discovery_reads=65,reported_coverage="All twelve screen inputs partial",
        valid_canonical_tier_one_or_higher_distinct=len(qualified),outsider_screens=pre,
        controls=controls,challenge=critic,observed_scope_only=True,market=[1,4],fresh_sales=[0,100],
        credit_added=0,live_authority=False)
    return (json.dumps(summary,ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2)+"\n").encode()


if __name__=="__main__":
    data=verify()
    if data!=(HERE/"Verification.json").read_bytes():
        raise ValueError("Verification changed")
    print("Reviewed",LOCAL["Reviewed.json"])
    print("Verification",sha256(data).hexdigest())
    print("12 partial screens, 36 slots, 12 unique coins in each list. Actual and maximum additions both 0.")
