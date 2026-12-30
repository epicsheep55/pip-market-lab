"""Integrate actual isolated parser and receipt with the proof and public display."""
from __future__ import annotations
import ast
from hashlib import sha256
import inspect
import math
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for name,pin in {
    "next/critic/pair.py":"41b6a92000f2825e003faa4cca108ca6a490f5724dcf1dcf66b5efdfcf6501a8",
    "next/critic/audit.py":"51c17bc331671a63c6e282da6591f0f67bc2d65f0affeb4cc1c17571f54c521d",
    "header_trial.py":"e049b3cad098f7743a72fa7d91f3351ab1975c4e627e432769d94c159bce0fd3",
    "route.py":"7e0452aa0e22a0206d55c1d3ef1d3bb2f66f3bb33b5389fbc8e39fb3e477bc2a",
}.items():
    assert sha256((ROOT/name).read_bytes()).hexdigest()==pin

P = runpy.run_path(str(ROOT/"next/critic/pair.py"))
A = runpy.run_path(str(HERE/"stop_gap/audit.py"))
N,T=P["NS"],P["T"]


def rules():
    env=A["readers"]()
    tree=ast.parse(A["source"]("core/evidence_status"))
    desc,=[n for n in tree.body if getattr(n,"name",None)=="describe"]
    route,=[n for n in desc.body if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="route"]
    assert ast.unparse(route)=="route = quote_problem(c, p, now)"
    out=desc.body[-1].value
    keep=[(k,v) for k,v in zip(out.keys,out.values,strict=True) if k.value in {"quote_coverage","quote_status"}]
    assert len(keep)==2
    desc.body=[route,ast.Return(ast.Dict([k for k,_ in keep],[v for _,v in keep]))]
    exec(compile(ast.fix_missing_locations(ast.Module([desc],[])),"<quote fields only>","exec"),env)
    return env


def response(age,date_age,tail):
    return dict(headers={} if age is None else {"age":str(age)},age_date=date_age,tail=tail,duration=0)


def packet(buy,sale):
    refresh,client=P["experiment"](P["NEW"])
    client.t=.875
    result=refresh(buy,sale)
    c=inspect.getclosurevars(refresh).nonlocals["candidate"]
    assert len(client.starts)==result[1]
    return result,c,client.starts


def check():
    env=rules()
    d=T+.875
    fresh=response(None,-1,125_000_000)
    cases=(
        ("dispatch_earlier",fresh,fresh,0),
        ("Date",response(None,7,125_000_000),fresh,7.875),
        ("Age",response(7,0,125_000_000),fresh,7),
        ("Age_at_limit",response(8,0,0),fresh,8),
        ("sale_older",fresh,response(7,0,125_000_000),4.9))
    reference=None
    rows=[]
    for name,b,s,delta in cases:
        result,c,starts=packet(b,s)
        assert result==P["GOOD"] and starts==[875_000_000,2_975_000_000]
        assert (c.quote_at,c.exit_quote_at)==(d,d+2.1)
        # The body and summary are identical across different HTTP ages.
        if reference is None:
            reference=vars(c).copy()
        assert vars(c)==reference
        origins=[]
        for offset,leg in zip(starts,(b,s),strict=True):
            date=(offset//N-leg["age_date"])*N
            age=offset-int(leg["headers"].get("age",0))*N
            origins.append(min(date,age))
        assert (starts[0]-min(origins))/N==delta
        row=dict(at=d+4,cycle=1,source="live",quote_at=c.quote_at,exit_quote_at=c.exit_quote_at,
                 **env["describe"](c,P["Plan"](),d+4))
        status=A["summary"](env,d+5,row)
        meter=env["validated_monitor"](status)
        assert meter["fresh_until"]==d+60 and meter["complete"]==1
        for delay in (52,55,60):
            assert env["quote_problem"](c,P["Plan"](),d+delay)==""
            assert env["_quote_state"](status,d+delay,True,True,True,False)=="recent"
        later=math.nextafter(d+60,math.inf)
        assert env["quote_problem"](c,P["Plan"](),later)=="Entry quote expired or missing"
        assert env["_quote_state"](status,later,True,True,True,False)=="expired"
        rows.append(dict(case=name,dispatch_deadline=60,proxy_deadline=60-delta,estimated_gap=delta,
                         age_at_deadline=60+delta))
    for side in (0,1):
        both=[fresh,fresh]
        both[side]=response(8,0,1)
        out,c,_=packet(*both)
        assert out==(P["ENTRY"] if side==0 else P["EXIT"]) and not c.quote_full
    return dict(cases=rows,unit="seconds",fields_equal=True,coverage_checked=True,
                next_float_expired=True,over_EOF_ttl_held=2,other_health_inputs_held_current=True,
                market_time_known=False,authority=False)
