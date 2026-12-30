"""Apply the independent expectations to the proposed diagnostic-only cap."""
from __future__ import annotations
import ast
from dataclasses import dataclass, replace
from fractions import Fraction
from hashlib import sha256
import math
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
C = runpy.run_path(str(HERE/"contract.py"))
S, need = C["S"], C["need"]


def load():
    env = dict(__name__="__main__",dataclass=dataclass,math=math,Fraction=Fraction)
    S["select"](env,"agents/proof","QUOTE_TTL")
    for path, pin, names in [
        ("core/quote_monitor.py","49e5448a3ace25e3c8ded02bce9c59b2c7edf46bf78b7e4271311543e07e1f93",
         "_time summarize_quotes validated_monitor"),
        ("data/reference_deadline.py","b22cc92cf632ece2311764a8704a9796a09314b7d6961c9fc5b97b4d250c9af1",
         "_Bound _wall _tick _spent _identity capture_deadline deadline_at")]:
        raw = (HERE.parent/path).read_bytes()
        need(sha256(raw).hexdigest()==pin, "proposal changed "+path)
        nodes = [n for n in ast.parse(raw).body if isinstance(n,(ast.ClassDef,ast.FunctionDef))
                 and n.name in names.split()]
        need(len(nodes)==len(names.split()),"missing definitions")
        exec(compile(ast.Module(nodes,[]),path,"exec"),env)
    S["select"](env,"core/health","_integer _fresh _quote_state")
    return env


def clocks(env, e):
    row, token, proof = S["fixture"](e,details=True)
    def bind(p=proof):
        return env["capture_deadline"](token,p,now=1000.25,tick_ns=1000250000000)
    bound = bind()
    def cap(wall,tick,previous=None,*,b=bound,c=token):
        return env["deadline_at"](b,c,now=wall,tick_ns=round(1e9*tick),previous=previous)
    review = cap(1003.,1003.)
    prior = (1003.,1003000000000,review)
    deadline = cap(1034.,1034.,prior)
    need(review==deadline==1030., "31-second stall")
    need(cap(1004.,1034.,prior)==1000., "wall stalled")
    need(cap(1034.,1004.,prior)==1030., "tick stalled")
    need(cap(1002.,1004.,prior) is None and cap(1004.,1002.,prior) is None, "reversal")
    need(cap(1004.,1004.,(1003.,True,review)) is None, "boolean tick")
    need(cap(1004.,1004.,(1003.,1003000000000,None)) is None, "missing prior bound")
    need(cap(1004.,1004.,b=None) is None and cap(1004.,1004.,c=replace(token,pair="other")) is None,
         "missing or mismatched binding")
    need(cap(1004.,1004.,c=replace(token,quote_full=False)) is None, "partial")
    for age,date_age,expected in [(3,7.,1023.),(6,2.,1024.),(30,0.,None)]:
        b = bind(replace(proof,mint_clock=replace(proof.mint_clock,age=age,date_age=date_age)))
        need(cap(1003.,1003.,b=b)==expected, "mint response age")
    b = bind(replace(proof,price_clock=replace(proof.price_clock,age=55)))
    need(cap(1003.,1003.,b=b)==1005., "price response age")
    def state(r, at):
        s = S["status"](e,[r],at)
        s["quote_monitor"] = env["summarize_quotes"](s)
        return env["_quote_state"](s,at,True,True,True,False),s
    fixed = row | {"fixed_reference":True,"reference_fresh_until":deadline}
    label,s = state(fixed,1034.)
    need(label=="expired" and s["quote_monitor"]["complete"]==1,"cap at publication")
    need(S["browser"]([(s,1034.)])[0]["label"]=="Expired","browser")
    # Ambiguities at a producer/reader boundary. Each requires a broken producer.
    advanced = cap(1003.,1010.)
    tick = 1010000000000
    kept = cap(1025.,1011.,(1003.,tick,advanced))
    omitted = cap(1025.,1011.)
    forged = cap(1025.,1011.,(1003.,tick,1030.))
    need(advanced==kept==1023. and omitted==forged==1030., "carry through previous")
    need(state(row,1034.)[0]=="recent","both fields omitted")
    need(state(fixed,1030.5)[0]=="expired" and
         state(fixed | {"reference_fresh_until":1031.},1030.5)[0]=="recent","in-range forged cap")
    need(state(fixed | {"reference_fresh_until":1031.125},1030.5)[0]=="invalid","overlong cap")
    return dict(deadline=deadline,at_publication=label,carried=kept,missing_or_forged_prior=omitted,
                missing_both="ordinary fallback",forged_in_range="undetectable after recomputation")


def verify():
    env = load()
    result = C["apply"](env["summarize_quotes"],env["validated_monitor"])
    return result | clocks(env,S["environment"]())


if __name__=="__main__":
    print(verify())
