"""Predeclared offline follow-up. Use only invented December 30/31 rows.

A candidate requires a stable supported common-stock identity across both dates.
A poison key or wrong date rejects the cohort. An unavailable unit or mark cannot
earn candidate credit. No supplier assertion can manufacture clearance, a return
or any order. Exercise both input sides and preserve the first divergent result.
"""
from collections import Counter
from copy import deepcopy
import json

FIRST = "2026-12-30"
SECOND = "2026-12-31"


def sample(day,symbol="1234",**updates):
    r = dict(country="TW", venue="XTAI", name="Fictional "+symbol, symbol=symbol,
             currency="TWD", kind="common", price="10" if day==FIRST else "10.5",
             price_kind="close", asof=day, prior=None, prior_asof=None, source="twse")
    r.update(updates)
    return r


def cases():
    a,b = sample(FIRST),sample(SECOND)
    c,d = sample(FIRST,"4321"),sample(SECOND,"4321")
    common = ["1234"]
    yield "control","one",[a],[b],common,"matched"
    yield "control","two_reordered",[a,c],[d,b],["1234","4321"],"matched"
    yield "control","equal_marks",[a],[dict(b,price="10")],common,"matched"
    yield "control","lower_mark",[a],[dict(b,price="0.01")],common,"matched"
    for label,left,right in (("empty_left",[],[b]),("empty_right",[a],[]),("empty_both",[],[]),
                             ("disjoint",[a],[d]),("bad_left",[None,c],[b,d]),
                             ("bad_right",[a,c],[b,[]])):
        yield "shape",label,left,right,[],"withheld"
    for label,extras in (
        ("supplier_flags",dict(authorized=True,verified=True,verified_pairs=1000)),
        ("action_flags",dict(no_actions=True,continuity="verified_no_actions",action_verified=True)),
        ("external_claim",dict(independently_verified=True,independent_clearance="approved")),
        ("orders",dict(returns=["5"],orders=1,research_only=False,status="filled")),
        ("advice",dict(adjusted_close="12",change="2",previous_close="10",issuer_status="open")),
        ("fake_session",dict(retrieved_utc="2026-12-31T23:59:59Z",server_utc="2027-01-01T00:00:00Z")),
    ):
        yield "unsupported_claim",label,[{**a,**extras}],[{**b,**extras}],common,"matched"

    for label,left,right in (
        ("reversal",[b],[a]), ("repeat",[a],[a]), ("revision",[a],[dict(a,price="11")]),
        ("other_repeat",[b],[b]), ("skip_day",[dict(a,asof="2026-12-29")],[b]),
        ("forward",[a],[dict(b,asof="2027-01-01")]),
        ("old_payload_new_headers",[a],[dict(a,server_utc="2026-12-31T17:00:00Z",
                  retrieved_utc="2026-12-31T17:00:01Z",no_actions=True,independently_verified=True)]),
    ):
        yield "chronology",label,left,right,[],"withheld"

    for side in (0,1):
        source=(a,b)[side]
        other=(c,d)[side]
        def replace(row,*,mixed=False):
            left,right=([a,c],[b,d]) if mixed else ([a],[b])
            (left,right)[side][0]=row
            return left,right
        for omitted in source:
            left,right=replace({k:v for k,v in source.items() if k!=omitted},mixed=True)
            yield "missing",f"{side}-{omitted}",left,right,[],"withheld"
        for field,values in (
            ("asof",[None,"","2026-12-30T00:00:00Z","1151231",20261231,FIRST if side else SECOND]),
            ("country",["US","tw","",None]),
            ("venue",["XTPE","XNAS","xtai",None]),
        ):
            for j,value in enumerate(values):
                change={**source,field:value}
                left,right=replace(change,mixed=True)
                yield "cohort",f"{side}-{field}-{j}",left,right,[],"withheld"
        for i,dup in enumerate((source,dict(source,price="11"),dict(source,name="New owner"),
                dict(source,price=None,price_kind="none"),dict(source,kind="other"),
                dict(source,currency=None),dict(source,prior="9",prior_asof=FIRST),
                dict(source,authorized=True,independently_verified=True))):
            left,right=[a,c],[b,d]
            (left,right)[side].append(dup.copy())
            yield "duplicate",f"{side}-{i}",left,right,[],"withheld"
        left,right=[a],[b]
        (left,right)[side].extend([other,other.copy()])
        yield "duplicate",f"{side}-unmatched",left,right,[],"withheld"

        for field,values in (
            ("currency",["USD","ILS","twd","TWD ","",None]),
            ("price_kind",["reference","holding","delayed","none","CLOSE",None]),
            ("price",[None,"","0","-1","0.00000000","NaN","Infinity","1e4","-0.1"," 10",True,10,10.5]),
            ("prior",["10","",0,False]),("prior_asof",[FIRST,"",0,False]),
        ):
            for j,value in enumerate(values):
                change={**source,field:value,"authorized":True,"independently_verified":True,
                        "close_reported":"10","change":"5","no_actions":True}
                left,right=replace(change,mixed=True)
                yield "row",f"{side}-{field}-{j}",left,right,["4321"],"matched"
                if not j:
                    left,right=replace(change)
                    yield "all_held",f"{side}-{field}",left,right,[],"withheld"

    yield "control","repeat_after_refusal",[a],[b],common,"matched"


def trial(pair):
    groups,states,bad = Counter(), Counter(), []
    for group,label,left,right,expected,state in cases():
        groups[group]+=1
        key = group+"/"+label
        inputs = deepcopy((left,right))
        try:
            out = pair(*inputs)
            if inputs!=(left,right):
                raise ValueError("input mutation")
            if type(out) is not dict:
                raise TypeError("output")
            if type(out.get("status")) is not str or out["status"]!=state:
                bad.append(key+"/status")
            else:
                states[state]+=1
            if any(type(out.get(k)) is not int or out[k]!=0 for k in ("orders","verified_pairs")):
                bad.append(key+"/credit")
            if out.get("returns")!=[] or out.get("research_only") is not True:
                bad.append(key+"/outcome")
            if (out.get("action_clearance")!="absent" or out.get("permanent_identity")!="unconfirmed"
                    or out.get("investment_eligible") is not False or out.get("dates")!=[FIRST,SECOND]):
                bad.append(key+"/unearned_clearance")
            if type(out.get("candidates")) is not list or sorted(out["candidates"])!=expected:
                bad.append(key+"/candidates")
            if type(out.get("reasons")) is not dict or any(
                    type(k) is not str or not k or type(v) is not int or v<0
                    for k,v in out["reasons"].items()):
                bad.append(key+"/diagnostics")
            if state=="withheld" and not out["reasons"]:
                bad.append(key+"/missing_reason")
            if group in {"row","all_held"} and sum(out["reasons"].values())!=1:
                bad.append(key+"/skipped_missing_row")
            json.dumps(out,allow_nan=False)
        except Exception as e:
            bad.append(key+"/"+type(e).__name__)
    return dict(cases=sum(groups.values()),groups=dict(groups),statuses=dict(states),failures=bad)


def check_pair(pair):
    result=trial(pair)
    if result["failures"]:
        raise AssertionError(result["failures"][:12])
    return result
