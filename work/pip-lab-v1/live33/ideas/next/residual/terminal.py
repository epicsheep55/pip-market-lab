"""Synthetic end-of-stream integrity probes. Driver and verifier are supplied by the caller."""
from copy import deepcopy
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
PREFIX = HERE/"attack.py"
PREFIX_PIN = "932ae5f1478349fa4d5ffd535b827df8b48528f265265300cfd998555a2f77e5"
DRIVER_PIN = "22fce0433550d555be6c5bbff5e0d6a8659287c896e17dad0249a34c9407796a"
BLOCK = 13*7*24
END = 4*BLOCK
ZERO = D(0)


def synthetic_frames(make):
    """Two isolated BTC signals, one on the first decision of each of the first two blocks."""
    for t in range(-168,END):
        relative = t-BLOCK if t>=BLOCK-25 else t
        yield make(relative,loss=("kucoin",) if t==1 else ())


def timeline(make):
    """Relabel the repeated invented pulse and its receipt timestamps on the absolute test grid."""
    for t,rows in enumerate(synthetic_frames(make),start=-168):
        if t>=BLOCK-25:
            for row in rows:
                row["hour"] += BLOCK
                row["publication"] += BLOCK*3600
                row["receipt"] += BLOCK*3600
        yield rows


def repair_report(data):
    """Make a synthetic forgery arithmetically self-consistent without changing trusted pins."""
    paid = {arm:D(8) for arm in data["retained_cash"]}
    groups = {}
    for leg in data["records"]:
        paid[leg["feed"],leg["micro"]] += leg["net"]
        groups.setdefault(leg["d"],[]).append(leg)
    data["retained_cash"] = paid
    totals, maximum, counts = [ZERO]*4, [ZERO]*4, [0]*4
    for decision,legs in groups.items():
        assert len(legs)==4
        j = decision//BLOCK
        floor = min(r["net"] for r in legs)
        totals[j] += floor
        maximum[j] = max(maximum[j],floor)
        counts[j] += int(all(r["status"]=="sold" for r in legs))
    lower = tuple(v-x for v,x in zip(totals,maximum,strict=True))
    data["result"].update(floors=tuple(totals),counts=tuple(counts),strongest=tuple(maximum),
                          protected=lower,passed=all(x>0 and n>=25 for x,n in zip(lower,counts)))


def mutations(clean):
    def original():
        return deepcopy(clean)

    x = original()
    x["records"].pop(0)
    yield "missing_booking",x
    x = original()
    x["records"][1] = deepcopy(x["records"][0])
    yield "duplicated_arm",x
    x = original()
    x["records"][0],x["records"][1] = x["records"][1],x["records"][0]
    yield "reordered_arms",x
    x = original()
    x["records"][:] = x["records"][4:]+x["records"][:4]
    yield "reordered_decisions",x
    x = original()
    loss = next(r for r in x["records"] if r["reason"]=="stop" and r["net"]<0)
    loss["credit"] += D(".000001")
    loss["net"] += D(".000001")
    repair_report(x)
    yield "edited_sale_repaired_cash",x
    x = original()
    loss = next(r for r in x["records"] if r["reason"]=="stop" and r["net"]<0)
    arm = loss["feed"],loss["micro"]
    old = loss["net"]
    loss.update(status="open_refusal",reason="open",units=ZERO,buy=ZERO,sell=ZERO,
                debit=ZERO,credit=ZERO,net=ZERO,exit=None)
    repair_report(x)
    assert x["retained_cash"][arm]==clean["retained_cash"][arm]-old
    yield "loss_to_refusal_repaired_cash",x
    x = original()
    x["records"][:] = [r for r in x["records"] if r["d"]!=0]
    x["reviews"][0].update(kucoin=("",0),binance=("",0),status="blank")
    x["reviews"][0].pop("prior_ok",None)
    repair_report(x)
    yield "erase_admission_repaired_cash",x
    x = original()
    x["reviews"].pop()
    yield "missing_last_review",x
    x = original()
    x["reviews"][2]["d"] = x["reviews"][1]["d"]
    yield "duplicate_review_time",x
    x = original()
    x["reviews"][4],x["reviews"][5] = x["reviews"][5],x["reviews"][4]
    yield "reordered_blank_reviews",x
    x = original()
    x["reviews"][0]["known_by"] -= 1
    yield "changed_information_time",x


def observer_check(data,trusted):
    labels = [f"review/{d}" for d in range(0,END,6)]
    if set(trusted)!=set(labels+["decisions","bookings"]):
        raise ValueError("Incomplete observer calendar")
    for name,row in zip(labels,data["reviews"],strict=True):
        normalized = json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False)
        if trusted[name]!=sha256(normalized.encode("ascii")).hexdigest():
            raise ValueError("Observer review mismatch")


def audit(challenge,verify_export):
    if not __debug__ or sha256(PREFIX.read_bytes()).hexdigest()!=PREFIX_PIN:
        raise ValueError("Prefix harness or assertion mode changed")
    harness = run_path(str(PREFIX))
    # Incomplete streams deliberately have no reportable endpoint.
    def partial(frames,*,synthetic):
        return challenge(frames,synthetic=synthetic,observe=lambda name,pin:None)
    prefixes = harness["audit"](partial)
    seen = {}
    def observe(name,pin):
        assert name not in seen and type(pin) is str and len(pin)==64
        seen[name] = deepcopy(pin)
    clean = challenge(timeline(harness["frame"]),synthetic=True,observe=observe)
    assert not clean["withheld"] and clean["at_hour"]==END and clean["result"] is not None
    assert clean["fresh_sales"]==0 and clean["real_authority"] is False
    assert [r["d"] for r in clean["reviews"]]==list(range(0,END,6))
    assert [r["d"] for r in clean["reviews"] if r["status"]=="admitted"]==[0,BLOCK]
    assert len(clean["records"])==8 and all(r["status"]=="sold" for r in clean["records"])
    assert list(seen)==[f"review/{d}" for d in range(0,END,6)]+["decisions","bookings"]
    trusted = deepcopy(seen)
    observer_check(clean,trusted)
    assert verify_export(deepcopy(clean),deepcopy(trusted)) is not False
    rejected = {}
    def reject(label,case,pins):
        try:
            answer = verify_export(case,pins)
        except (ValueError,AssertionError,KeyError) as exc:
            rejected[label] = str(exc)
            return
        assert answer is False, f"Accepted forged export: {label}"
        rejected[label] = "explicit false"
    for label,case in mutations(clean):
        reject(label,case,deepcopy(trusted))
    for field in ("decisions","bookings"):
        altered = deepcopy(trusted)
        altered.pop(field)
        reject("missing_trusted_"+field,deepcopy(clean),altered)
        altered = deepcopy(trusted)
        altered[field] = "0"*64
        reject("altered_trusted_"+field,deepcopy(clean),altered)
    # The aggregate log receipt and the individual as-observed receipts are distinct checks.
    raw_accepted = []
    for label in ("missing_review","altered_review"):
        modified = deepcopy(trusted)
        if label=="missing_review":
            modified.pop("review/0")
        else:
            modified["review/0"]="0"*64
        try:
            accepted = verify_export(deepcopy(clean),deepcopy(modified))
        except (ValueError,AssertionError,KeyError):
            accepted = False
        if accepted is not False:
            raw_accepted.append(label)
        try:
            observer_check(clean,modified)
        except ValueError as exc:
            rejected[label] = str(exc)
        else:
            raise AssertionError("Individual receipt mismatch escaped the guard")
    assert trusted==seen and verify_export(deepcopy(clean),deepcopy(trusted)) is not False
    return dict(prefixes=prefixes["checked_prefixes"],reviews=len(clean["reviews"]),
                legs=len(clean["records"]),trusted_count=len(trusted),
                observer_guard_rejections=2,raw_accepted=raw_accepted,
                aggregate_pins={k:trusted[k] for k in ("decisions","bookings")},
                rejected=rejected,synthetic=True,fresh_sales=0,valid_before_and_after=True)


def report():
    path = HERE.parent/"validated.py"
    if sha256(path.read_bytes()).hexdigest()!=DRIVER_PIN:
        raise ValueError("Unexpected driver")
    driver = run_path(str(path))
    return dict(driver=DRIVER_PIN,harness=PREFIX_PIN,**audit(driver["challenge"],driver["verify_export"]))


def verify():
    if report()!=json.loads((HERE/"Terminal.json").read_bytes()):
        raise ValueError("Terminal synthetic evidence mismatch")
    print("Verified synthetic prefix and terminal export probes.")


if __name__=="__main__":
    verify()
