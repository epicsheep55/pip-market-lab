"""Adversarial fixed-reference proof and publication probes. All inputs synthetic."""
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
H = runpy.run_path(str(HERE / "harness.py"))
need = H["need"]
PARITY = "11bcd8c1200aeaad2e00a9530d18935100b7d9ebb3fef5fc4202db5f17d9ccc0"
ORIG = "ff4ca531074a39f1e2decae6e572b4cd7f84ca4db6384c1c2aed7f36f2e93440"
V2 = "752438ca6a201916a83621086ad9e605350414d74410f94b0e980ba3f3d7249c"


def load(relative, backup, pin):
    path = HERE.parent / relative
    if path.is_file() and sha256(path.read_bytes()).hexdigest() == pin:
        return runpy.run_path(str(path))
    raw = (HERE / backup).read_bytes()
    need(sha256(raw).hexdigest() == pin, "snapshot changed")
    ns = dict(__name__="synthetic", __file__=str(path))
    exec(compile(raw, backup, "exec"), ns)
    return ns


def setup():
    p = load("parity.py", "parity_11bcd8c1.txt", PARITY)
    e = p["load"]()
    pair = p["EXEC"]["check"]()["pair"]
    return p, e, p["candidate"](e, pair, "Build"), e["Plan"](.50, 1)


def invoke(v, e, c, guard, plan, now=1003., tick=1003000000000, proof=None):
    return v["recheck"](c,plan,guard,now,tick,clear_quote=e["clear_quote"],
                        quote_problem=e["quote_problem"] if proof is None else proof)


def errored(*args):
    raise RuntimeError("SYNTHETIC_DETAIL")


def good(*args):
    return True


def clean(c):
    return (c.quote_full is False and c.quote_status.strip() and c.quote_check == ""
            and c.quote_pool == "" and c.quote_mint_in_scope == ""
            and all(getattr(c, k) is None for k in ("quote_at", "exit_quote_at", "entry_quote_raw",
                "tokens_quote_raw", "return_quote_raw", "impact_pct", "quote_usdc_price")))


def exercise(v, p, e, c, plan):
    tests = {}
    def evaluate(name, token=c, callback=good, *, now=1003., tick=1003000000000, selected=None,
                 p50=plan, expect=False, proof=None):
        bound = v["bind_pair"](callback, token if selected is None else selected)
        out = invoke(v, e, token, bound, p50, now=now, tick=tick, proof=proof)
        need((out is token) if expect else clean(out), name)
        need("SYNTHETIC_DETAIL" not in out.quote_status, "guard detail escaped")
        tests[name] = "retained" if expect else "cleared"
        return out

    evaluate("ordinary_current",expect=True)
    evaluate("deadline_60",now=1060.,expect=True)
    evaluate("deadline_plus",now=1060.125)
    evaluate("future_entry",replace(c,quote_at=1004.,exit_quote_at=1005.))
    evaluate("future_exit",replace(c,exit_quote_at=1004.))
    evaluate("reversed_legs",replace(c,exit_quote_at=999.))
    evaluate("zero_entry",replace(c,quote_at=0.,exit_quote_at=1.),now=3.)
    evaluate("zero_exit",replace(c,quote_at=0.,exit_quote_at=0.),now=3.)
    evaluate("twelve_seconds",replace(c,exit_quote_at=1012.),now=1012.,expect=True)
    evaluate("over_twelve",replace(c,exit_quote_at=1012.125),now=1012.125)
    evaluate("zero_tick",tick=0,expect=True)
    evaluate("negative_tick",tick=-1)
    evaluate("bool_tick",tick=True)
    evaluate("overflow_tick",tick=2**64)
    for name, at in (("zero",0),("bool",True),("nan",float("nan")),("infinite",float("inf"))):
        evaluate("wall_"+name,now=at)
    for name, result in (("false",False),("one",1),("text","yes"),("object",object()),("none",None)):
        evaluate("return_"+name,callback=lambda *a:result)
    evaluate("guard_exception",callback=errored)
    evaluate("proof_exception",proof=errored)
    evaluate("missing_guard_bound",callback=None)
    evaluate("different_plan",p50=replace(plan,amount=.51))
    evaluate("pool_changed",replace(c,pair="different"),selected=c)
    evaluate("rate_changed",replace(c,quote_usdc_price=1.001),selected=c)
    evaluate("rate_unverified",replace(c,quote_usdc_price=None))
    evaluate("source_changed",replace(c,source="mock"))
    evaluate("entry_clock_changed",replace(c,quote_at=1000.125),selected=c)
    evaluate("exit_clock_changed",replace(c,exit_quote_at=1002.25),selected=c)
    for key in ("entry_quote_raw", "tokens_quote_raw", "return_quote_raw"):
        for tag, value in (("zero",0),("bool",True),("float",float(getattr(c,key))),
                           ("overflow",2**64),("missing",None)):
            evaluate(key+"_"+tag, replace(c,**{key:value}))
        evaluate(key+"_one_unit",replace(c,**{key:getattr(c,key)+1}),selected=c)
    for tag, reason in (("blank","  "),("absent",None),("control","failed\n"),
                        ("positive","Two-way quote checked")):
        token = replace(c,quote_status=reason,quote_check="Two-way quote checked")
        out = evaluate("reason_"+tag,token)
        need(out.quote_status == v["MISSING"], "reason normalization")
    saved = replace(c,quote_status="exit quote timed out",quote_check="Two-way quote checked",quote_full=False)
    blocked = evaluate("preserve_refusal",saved)
    need(blocked.quote_status == saved.quote_status, "lost refusal")
    again = evaluate("no_revive_on_retry",blocked,selected=c)
    need(again == blocked, "resurrected quote")
    need(invoke(v,e,c,None,plan) is c, "ordinary route changed")
    tests["ordinary_without_selection"] = "untouched"

    corrected = evaluate("rate_guard_refusal",callback=lambda tok, *_: tok.quote_usdc_price==1.001)
    failed = p["publication"](e,corrected,plan)
    need(failed["state"]=="failed" and not failed["recent"] and not failed["deadline"],"failed publication")
    # Compare full same-index row data before hashing. No real market identifiers.
    other = replace(c,mint="second",quote_mint_in_scope="second",pair="other",quote_pool="other")
    tokens = [c,other]
    reviewed = [corrected,other]
    matches = lambda: [asdict(left)==asdict(right) for left,right in zip(reviewed,tokens,strict=True)]
    before = matches()
    tokens[1] = corrected
    wrong_index = matches()
    tokens[:] = [c,other]
    tokens[0] = corrected
    after = matches()
    need((before,wrong_index,after) == ([False,True],[False,False],[True,True]), "signal link")

    gaps = []
    bound = v["bind_pair"](good,c)
    for name,value in (("mint_decimals",7),("price",1.05),("quote_mint","other")):
        token = replace(c,**{name:value})
        out = invoke(v,e,token,bound,plan)
        if out.quote_full:
            gaps.append(name)
        strict = v["bind_pair"](lambda row,*_: getattr(row,name)==getattr(c,name),c)
        need(clean(invoke(v,e,token,strict,plan)), "outer guard did not reject "+name)
    return dict(cases=tests, public_field_gaps=gaps, links=dict(local_only=before,wrong_slot=wrong_index,
                same_slot=after), failed_publication=failed["state"])


def clocks(p,e,c,plan):
    # Change the row after its binding check to learn exactly what the monitor sees.
    report = p["publication"](e,c,plan,observed=1060.0625)
    need(report["state"]=="expired", "prior clock baseline")
    env, M = e["scanner"], p["M"]
    old = env["read"]
    initial = deepcopy(old(M["Virtual"]("status.json")))
    found = {}
    for label, change, recompute, expected in (
            ("entry_only", {"quote_at":1000.125},False,"invalid"),
            ("entry_rebuilt", {"quote_at":1000.125},True,"recent"),
            ("exit_only", {"exit_quote_at":1002.25},False,"expired"),
            ("exit_impossible", {"exit_quote_at":1003.125},False,"invalid"),
            ("missing_clock", {"quote_at":None},False,"invalid")):
        s = deepcopy(initial)
        s["scans"][0].update(change)
        if recompute:
            s["quote_monitor"] = e["summarize_quotes"](s)
        env["read"] = lambda path: s if path.name=="status.json" else old(path)
        observed = env["health"](M["Virtual"](),now=1060.0625)
        need(observed["jupiter_quote_state"]==expected,label)
        found[label]=expected
    env["read"]=old
    return found


def compute():
    p,e,c,plan = setup()
    changed = H["probe"](p)
    saved = json.loads((HERE / "Harness.json").read_bytes())
    need(saved["plan51_display_amount"] == .5 and changed["plan51_display_amount"]==.51, "display amount")
    saved["plan51_display_amount"] = .51
    need(saved == changed,"unrelated publication change")
    initial = load("first/recheck.py","recheck_ff4ca531.txt",ORIG)
    zero = invoke(initial,e,replace(c,quote_at=0.,exit_quote_at=1.),good,plan,now=3.)
    need(zero.quote_full, "zero control")
    try:
        p["publication"](e,zero,plan,review=3.,observed=4.)
    except ValueError as exc:
        need(str(exc) == "invalid publication", "unexpected zero-case exception")
    else:
        raise ValueError("zero clock unexpectedly published")
    stale = invoke(initial,e,replace(c,quote_status=" ",quote_check="Two-way quote checked"),good,plan)
    need(stale.quote_status == " " and stale.quote_check, "first status behavior changed")
    modified = invoke(initial,e,replace(c,tokens_quote_raw=c.tokens_quote_raw+1),good,plan)
    need(modified.quote_full,"first unit control")
    v=load("recheck.py","recheck_752438ca.txt",V2)
    r = exercise(v,p,e,c,plan)
    need(r["public_field_gaps"] == ["mint_decimals","price","quote_mint"],"public binding drift")
    r["publication_clocks"] = clocks(p,e,c,plan)
    return r


def verify():
    r = compute()
    need(r == json.loads((HERE / "Guard.json").read_bytes()),"guard record changed")
    return len(r["cases"])+len(r["publication_clocks"])


if __name__ == "__main__":
    print(verify())
