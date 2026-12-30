"""Replay the frozen reader and fictional counterexamples. Does not open any operator data."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
PIN="d37b473fd023109d026b9367e06cf1a187029720e147f920bc1a8216aa9f050c"


def digest(name):
    p=HERE/name
    if not p.resolve().is_relative_to(HERE.parent) or p.is_symlink():
        raise ValueError("Untrusted location")
    return sha256(p.read_bytes()).hexdigest()


def load(name):
    return run_path(str(HERE/name))


def check_pins():
    if digest("Reader.json")!=PIN:
        raise ValueError("Changed reader seal")
    for name,expected in json.loads((HERE/"Reader.json").read_bytes())["files"].items():
        if digest(name)!=expected:
            raise ValueError("Changed input "+name)


def bytes_and_gap(m):
    fixture=load("critic/check.py")["fixture"]
    raw=m["canonical"](fixture())
    verified=m["calculate"](raw)
    assert verified["sha256"]==sha256(raw).hexdigest()
    assert verified["assigned"]==1 and not verified["application_evidence"]
    assert not verified["market_reviewed"] and not verified["live_authority"]
    assert verified["market"]==[1,4] and verified["fresh_sales"]==[0,100]
    assert verified["verified_trades"]==verified["credit_added"]==0
    assert verified["rounds"][0]["groups"][1]["availability"]==[1,1]
    for malformed in (raw.replace(b'"bps":75',b'"bps":74,"bps":75'),
                      raw.replace(b'"bps":75',b'"bps":75.0'),
                      raw.replace(b'"bps":75',b'"bps":NaN'),
                      raw.replace(b'"bps":75',b'"bps":true')):
        try:
            m["calculate"](malformed)
        except ValueError:
            continue
        raise AssertionError("Invalid numeric or duplicate key accepted")
    for offset in (2_100_000,2_099_999):
        packet=fixture()
        cycle=packet["cycles"][1]
        other=fixture()["cycles"][1]["rows"][0]
        other.update(coin=2,slot=2,pool=3)
        second=other["attempt"]
        for k in ("begin_us","buy_us","sale_us","finish_us"):
            second[k]+=offset+2_100_000
        cycle["rows"].append(other)
        cycle["review_us"]=second["finish_us"]+1
        answer=m["report"](packet)
        group=answer["rounds"][0]["groups"][1]
        assert group["availability"]==[2 if offset==2_100_000 else 1,2]
        assert bool(answer["breaches"])==(offset==2_099_999)
    return {"duplicate_and_numeric_attacks_rejected":4,"adjacent_dispatch_limits_checked":2}


def proof():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    check_pins()
    m=load("second.py")
    files=["controls/link.py","critic/check.py","critic/revised.py","verify.py"]
    adapter=load("controls/adapter.py")["proof"]()
    link,original,revision=(load(f)["proof"](m["report"]) for f in files[:3])
    assert (adapter["checks"],link["checks"],link["assigned"],link["missing_responses"])==(90,39,6,2)
    assert (original["checks"],original["passed"],original["failed"])==(34,32,2)
    assert [x["name"] for x in original["failures"]]==["pair_elapsed_allowed","pair_elapsed_late"]
    assert (revision["checks"],revision["failed"])==(36,0)
    return dict(reader=PIN,synthetic_only=True,checksums={f:digest(f) for f in files},
                chronology=adapter,counts=link,original=original,corrected=revision,
                strict_inputs=bytes_and_gap(m),market=[1,4],fresh_sales=[0,100],live_authority=False)


def canonical():
    return (json.dumps(proof(),sort_keys=True,ensure_ascii=False,indent=2)+"\n").encode()


if __name__=="__main__":
    data=canonical()
    if data!=(HERE/"Tests.json").read_bytes():
        raise ValueError("Synthetic tests changed")
    print("Reader",PIN)
    print("Tests",sha256(data).hexdigest())
    print("90 assignment, 39 integration, 36 corrected independent cases + 6 input and pacing checks.")
