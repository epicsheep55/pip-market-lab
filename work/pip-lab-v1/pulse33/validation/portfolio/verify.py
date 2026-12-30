"""Offline baseline and synthetic omission tests. No future files are read."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
import json
import os
import runpy
import sys

HERE=Path(__file__).resolve().parent


def load(name):
    return runpy.run_path(str(HERE/name))


def rejects(function,*args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError("Changed evidence unexpectedly passed")


def placement(model,revalue,matcher):
    """All names, quantities and marks in this check are fictional."""
    base=[]
    for i in range(12):
        base.append(dict(source="twse",country="TW",venue="XTAI",symbol=str(7001+i),
                         name=f"Fictional {i}",kind="common",currency="TWD",price="10.00",
                         price_kind="close",prior=None,prior_asof=None,volume=1200-100*i,
                         asof="2026-12-30"))
    altered=["11"]*3+["9.5"]*2+["10"]*5+["12","9.5"]
    target=[dict(row,price=price,volume=1+i,asof="2026-12-31")
            for i,(row,price) in enumerate(zip(base,altered,strict=True))]
    # The successor's volume order is reversed. It cannot drive today's choices.
    selected=model["select"](base)
    fixed=deepcopy(selected)

    def apply(rows):
        result=revalue(model,selected,base,rows,matcher)
        assert selected==fixed
        assert [x["symbol"] for x in result["picks"]]==[str(7001+n) for n in range(10)]
        assert result["selected_names_replaced"]==0
        counts=result["comparison"]["reference"]
        assert counts["total"]==12 and counts["missing"]==sum(result["reference_missing"].values())
        assert counts["missing"]==len(result["missing_symbols"])
        return result

    complete=apply(target)
    assert complete==apply(list(reversed(target)))
    summary=complete["comparison"]
    assert complete["status"]=="complete_marks" and summary["basket"]["mean_pct"]=="2.00000000"
    assert summary["reference"]["mean_pct"]=="2.91666667" and summary["reference"]["median_pct"]=="0.00000000"
    assert summary["spread_mean_pp"]=="-0.91666667" and summary["spread_median_pp"]=="2.00000000"
    assert complete["spread_cash_pp"]=="2.00000000"
    partial=apply(target[:-1])["comparison"]
    assert partial["basket"]==summary["basket"] and partial["reference"]["mean_pct"] is None
    assert partial["spread_mean_pp"] is None and partial["spread_median_pp"] is None
    assert partial["reference"]["paired_mean_pct"]=="3.63636364"
    hold=apply(target[:9]+target[10:])
    assert hold["missing_symbols"]=={"7010":"missing_security"} and hold["picks"][-1]["target_price"] is None
    changes=[
        ({"name":"Changed class"},"name_changed"),
        ({"kind":"fund"},"class_changed"),
        ({"currency":None},"unsupported_currency"),
        ({"price_kind":"none","price":None},"missing_or_invalid_close"),
        ({"price":"0"},"missing_or_invalid_close"),
        ({"price":"1e8"},"missing_or_invalid_close"),
        ({"price":True},"missing_or_invalid_close"),
        ({"volume":False},"missing_or_zero_volume"),
        ({"volume":0},"missing_or_zero_volume"),
        ({"volume":None},"missing_or_zero_volume"),
        ({"prior":"12"},"unverified_mark"),
    ]
    for change,reason in changes:
        result=apply([target[0]|change]+target[1:])
        assert result["status"]=="partial_marks"
        assert result["missing_symbols"]=={"7001":reason}
        assert result["picks"][0]["mark_change_pct"] is None
        comparison=result["comparison"]
        assert comparison["spread_mean_pp"] is None and comparison["spread_median_pp"] is None
        assert comparison["basket"]["mean_pct"] is None and comparison["basket"]["observed"]==9
        assert comparison["basket"]["paired_mean_pct"] is not None
        assert comparison["basket"]["after_cost"]["10"]["mean_pct"] is None
    for invalid in (base,[],target+target[:1],[dict(target[0],asof="2027-01-04")]+target[1:],
                    [dict(target[0],country="US")]+target[1:]):
        rejects(apply,invalid)
    modified=deepcopy(fixed)
    modified["picks"][0]["symbol"]="7011"
    rejects(revalue,model,modified,base,target,matcher)
    invalid=deepcopy(base)
    invalid[0]["price"]="1"
    rejects(revalue,model,fixed,invalid,target,matcher)
    return dict(synthetic_names=12,member_omissions=len(changes)+2,invalid_batches=7,
                changed_ranking_ignored=True)


def check():
    script=HERE/"price.py"
    assert sha256(script.read_bytes()).hexdigest()=="e393f499b08b9ac3ea78f32e47749650a29d478f02db217b671b43d490b9319c"
    pricing=load("price.py")
    model=pricing["_load"]()
    fixed=(HERE/"Result.json").read_bytes()
    assert sha256(fixed).hexdigest()==pricing["FROZEN"]
    expected=json.loads(fixed)
    assert model["encoded"](model["simulate"]())==fixed
    capture=StringIO()
    with redirect_stdout(capture):
        runpy.run_path(str(HERE/"simulate.py"),run_name="__main__")
    assert capture.getvalue().encode("ascii")==fixed
    assert expected["research_only"] and expected["status"]=="pending"
    assert expected["orders"]==expected["simulated_fills"]==expected["verified_pairs"]==0
    assert expected["investable_return"] is None and not expected["live_authority"]
    assert all(r["target_price"] is None and r["mark_change_pct"] is None for r in expected["picks"])
    assert expected["comparison"]["reference"]["missing"]==expected["eligible"]==1075
    assert expected["comparison"]["basket"]["missing"]==10
    assert expected["comparison"]["spread_mean_pp"] is None and expected["comparison"]["spread_median_pp"] is None
    for k in ("basket","reference"):
        block=expected["comparison"][k]
        assert block["observed"]==0 and block["mean_pct"] is None and block["median_pct"] is None
        assert all(x is None for row in block["after_cost"].values() for x in row.values())
    assessor=load("overlap/verify.py")
    critic=load("critic/verify.py")
    independently_selected=assessor["check"](expected)
    choices=assessor["check_selection"](model["select"])
    arithmetic=critic["check"](model["measure"])
    spreads=critic["check_difference"](model["compare"])
    budgets=critic["check_budgets"](model["budgets"])
    state=model["evidence"]()[0]
    cases=placement(model,pricing["_combine"],state["PAIR"])
    return dict(selection=independently_selected["symbols"],status="pending",baseline=expected["eligible"],
                checks=dict(selection=choices,statistics=arithmetic["cases"],differences=spreads["cases"],
                            budgets=budgets,future_controls=cases),research_only=True,orders=0)


if __name__=="__main__":
    if not (sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Use Python 3.12 -B -I -S")
    def offline(event,args):
        if event.startswith(("socket.","http.client.","urllib.","subprocess.","os.exec","os.spawn")):
            raise RuntimeError("No external operations")
        if event in {"os.system","os.mkdir","os.remove","os.rename","os.rmdir","os.truncate","os.symlink"}:
            raise RuntimeError("No file changes")
        if event=="open":
            _,mode,flags=args
            if (mode and set(mode).intersection("wax+")) or flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_APPEND|os.O_TRUNC):
                raise RuntimeError("No file writes")
    sys.addaudithook(offline)
    print(json.dumps(check(),sort_keys=True,allow_nan=False))
