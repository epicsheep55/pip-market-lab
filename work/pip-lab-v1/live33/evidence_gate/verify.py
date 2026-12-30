"""Read-only first-diagnostic checks. No new observation or live services."""
from hashlib import sha256
from itertools import product
from collections import Counter
from pathlib import Path
from runpy import run_path
from json import dumps

ROOT = Path(__file__).resolve().parent
GATE = run_path(str(ROOT / "gate.py"))
CONSTRAINTS = run_path(str(ROOT / "controls/constraints.py"))
CRITIC = run_path(str(ROOT / "critic/attack.py"))
assess, decode = GATE["assess"], GATE["decode"]


def render(value):
    return (dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()


def checked():
    reports = CONSTRAINTS["proof"]()
    contrasts = CRITIC["proof"](assess)
    review = ROOT.parent / "robustness/Handoffs.md"
    baseline = ("The operator reported an aggregate snapshot from 02:26 with 12 voters, "
                "feed and fault counters at zero, risk outage set and zero of three RugCheck reports.")
    assert baseline in review.read_text(encoding="utf-8")
    assert GATE["BASELINE"] == dict(candidates=3,reports=0,omissions=3,requested=0,
                                     complete=0,workers=12,risk_outage=True,holds=None)
    states = Counter()
    for n in range(4):
        for seen,reader in product(range(n+1),repeat=2):
            for paired in range(reader+1):
                for clock in ((99999,100000,100001) if paired else (0,)):
                    for workers,risk,hold in product((11,12),(False,True),(0,1)):
                        sample = dict(candidates=n,reports=seen,omissions=n-seen,requested=reader,
                            complete=paired,now_ms=100000,fresh_until_ms=clock,workers=workers,
                            risk_outage=risk,holds=hold)
                        answer = assess(sample)
                        valid = seen==n and paired>0 and clock>=100000 and workers==12 and not risk and not hold
                        assert answer["technical_pass"] is valid and (answer["state"]=="pass") is valid
                        assert answer["fresh"] is (clock>=100000)
                        assert answer["patch_effect"]=="unknown" and answer["profit"] is None
                        assert answer["market_approval"] is None and not answer["live_authority"]
                        assert not answer["verified_trades"] and not answer["credit_added"]
                        assert answer["state"]!="invalid"
                        states[answer["state"]] += 1

    minimal = dict(candidates=1,reports=1,omissions=0,requested=1,complete=1,now_ms=100000,
                   fresh_until_ms=100000,workers=12,risk_outage=False,holds=0)
    encoded = render(minimal)
    assert assess(decode(encoded))["technical_pass"]
    invalid = [b'{"holds":1,'+encoded[1:],b'',None,b'[]',b'null',b'\xff',b' '*2049,
               render(minimal|dict(workers=True)), render(minimal|dict(holds=None)),
               render(minimal|dict(extra=0)), render(minimal|dict(fresh_until_ms=160001))]
    for raw in invalid:
        decision=assess(decode(raw))
        assert decision["state"]=="invalid" and not decision["technical_pass"]
        assert decision["comparison"] is None and decision["credit_added"]==0
    assert sum(states.values()) == 1080
    files = ["gate.py","controls/constraints.py","critic/attack.py","verify.py","Review.md"]
    return render(dict(task="PIP-460",synthetic_only=True,post_repair_observed=False,
        baseline=GATE["BASELINE"],minimum_example=minimal,states=dict(states),grid_checks=sum(states.values()),
        controls_checks=reports["checks"],critic_checks=contrasts["checks"],malformed_checks=len(invalid),
        patch_effect="unknown",verified_trades=0,credit_added=0,live_authority=False,
        sources={**CONSTRAINTS["SOURCES"],**CRITIC["SOURCES"]},
        files={key:sha256((ROOT/key).read_bytes()).hexdigest() for key in files}))


if __name__=="__main__":
    result=checked()
    if (ROOT/"Proof.json").read_bytes()!=result:
        raise ValueError("Diagnostic proof changed")
    print("PIP-460 aggregate gate verified. No post-repair observation consumed.")
