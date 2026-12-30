"""Artificial contrast between original sizing and later diagnostics. No observations read."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path


HERE=Path(__file__).resolve().parent
SOURCE=run_path(str(HERE/"audit.py"))
audit,fixture=SOURCE["audit"],SOURCE["fixture"]
CUT=run_path(str(HERE/"cut.py"))
REGISTER=dict(scheduled=["Order"]*12)
PIN=sha256(b"artificial registration, no active study").hexdigest()


def must_fail(call):
    try:
        call()
    except ValueError:
        return True
    raise AssertionError("Unexpected acceptance")


def check():
    obs,detail=fixture()
    valid=audit(obs,detail,REGISTER)
    assert valid["assigned"]==1 and valid["sizing_reconciled"]
    assert not audit(obs,detail)["schedule_checked"]
    before=deepcopy(obs)
    current=before["cycles"][0]["rows"][0]
    current["attempt"]=None
    saved=detail["diagnostics"][0]
    origin=CUT["cut"](1,current,saved,registration_sha256=PIN)
    assert audit(before,detail,REGISTER)["items"][0]["status"]=="assigned_no_attempt"
    after=deepcopy(detail)
    post=after["diagnostics"][0]
    post.update(votes={},yes=0,faults=1,chart_ready=False)
    row=obs["cycles"][0]["rows"][0]
    assert audit(obs,after,REGISTER)==valid
    assert CUT["compare"](origin,1,row,post,registration_sha256=PIN)
    # A coherent edit to both records can pass local arithmetic. Compare the earlier digest.
    challenge={}
    for key in ("same_tier","different_tier","relabelled_coin","other_registration"):
        newobs,newdetail=deepcopy(obs),deepcopy(detail)
        x=newobs["cycles"][0]["rows"][0]
        y=newdetail["diagnostics"][0]
        tag=PIN
        if key=="same_tier":
            y["features"]["liquidity_usd"]=51000
        if key=="different_tier":
            y["features"]["liquidity_usd"]=49999
            y.update(target_8=400000,target_10=500000,reason="amount_hold",method=None,bps=None)
            x.update(amount=400000,preflight=False,attempt=None)
        if key=="relabelled_coin":
            x.update(coin=3,pool=3)
        if key=="other_registration":
            tag=sha256(b"different synthetic registration").hexdigest()
        assert audit(newobs,newdetail,REGISTER)["sizing_reconciled"]
        challenge[key]=must_fail(lambda: CUT["compare"](origin,1,x,y,registration_sha256=tag))
    # A post-vote display that only changes one side cannot replace the original amount.
    x,y=fixture()
    x["cycles"][0]["rows"][0]["amount"]=750000
    challenge["reference_substitution"]=must_fail(lambda:audit(x,y,REGISTER))
    # Missing columns are faults. Explicit nulls are preserved for held rows.
    x,y=fixture()
    y["diagnostics"][1]["features"].pop("sol_change_pct")
    challenge["missing_column"]=must_fail(lambda:audit(x,y,REGISTER))
    unknown=deepcopy(obs)
    unknown["cycles"][1]["rows"]=None
    partial=audit(unknown,detail,REGISTER)
    assert partial["unknown_positions"]==[2] and partial["assigned"]==1 and not partial["sizing_reconciled"]
    unknown=deepcopy(detail)
    del unknown["diagnostics"][0]
    missing=audit(obs,unknown,REGISTER)
    assert missing["assigned"]==1 and missing["unresolved_slots"]==1 and not missing["sizing_reconciled"]
    x,y=fixture()
    x["cycles"][0]["rows"][0].update(preflight=False,attempt=None)
    y["diagnostics"][0].update(reason="safety_refused",method=None,bps=None)
    non_price=audit(x,y,REGISTER)
    assert non_price["assigned"]==0 and non_price["items"][0]["nominal"]=="native_60"
    return dict(synthetic=True, normal=valid, prior_digest=origin,
                no_launch_assigned=1, post_vote_changed_assignment=False,
                matched_size_on_hold=non_price["items"][0],
                missing_position=partial["unknown_positions"],missing_diagnostic_count=missing["unresolved_slots"],
                rejected=challenge, observed_cases=0, market_credit=0)
