"""Sealed artificial execution fixture. Exercise the original and edited reader."""
import ast
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parents[1]
S = run_path(str(HERE/"stage.py"))
need = S["need"]
FIXTURE = S["LAB"]/"fixed/execution/fixture.py"
DETAIL = S["LAB"]/"field/routing/split_detail.py"


def instrument():
    need(sha256(FIXTURE.read_bytes()).hexdigest()=="e31c5b4a952da0fee20538d9a52b2341720a4a564aa652a38c8f230416ec4e10")
    old = run_path(str(FIXTURE))["run"]
    new = run_path(str(FIXTURE))["run"]
    ns = new.__globals__
    helper = S["scope"]()
    module = ast.parse(S["revised"](S["source"]()))
    route, = [n for n in module.body if getattr(n,"name",None) == "_route"]
    observed = compile("from __future__ import annotations\n"+ast.unparse(route),"<local observation>","exec")
    def install(code, env):
        exec(code,env)
        if code is ns["PARTS"][-1]:
            env["_note_split"] = helper["_note_split"]
            exec(observed,env)
    ns["exec"] = install
    return old,new,helper


def check():
    original, altered, helper = instrument()
    need(sha256(DETAIL.read_bytes()).hexdigest()=="d1c380a1ffc7434573cc3232632973e1076b2a9244eeda525badf262757863ca")
    prior=run_path(str(DETAIL))["split_detail"]
    cases=[
        ({},"outside_branch",None),
        (dict(bps=0),"bps_nonpositive","bad_bps"),
        (dict(bps=10001),"bps_over_max","bad_bps"),
        (dict(bps=None),"bps_null","malformed"),
        (dict(bps=True),"bps_type","malformed"),
        (dict(candidateSwaps=False),"candidates_type","malformed"),
        (dict(candidateSwaps=[{}, {}, {}]),"candidates_present","alternatives3"),
        (dict(candidateSwaps=[{}]),"candidates_present","alternatives_other"),
        (dict(candidateSwaps=[{}, {}, {}],bps=-1),"bps_nonpositive","both3"),
        (dict(candidateSwaps=[{}],bps=10001),"bps_over_max","both_other"),
        (dict(candidateSwaps=[]),"outside_branch",None),
        (dict(candidateSwaps=None),"outside_branch",None),
        (dict(bps=9999),"outside_branch",None),
        (dict(percent=-5),"outside_branch",None),
    ]
    emitted=unchanged=ignored=0
    for which in ("entry","exit"):
        for change,old_kind,new_kind in cases:
            def edit(side,data):
                if side == which:
                    step = data["routePlan"][0]
                    step.update(change)
                    need(prior(step)==old_kind)
            before=original(edit=edit)
            without=altered(edit=edit)
            with helper["capture_split"]() as codes:
                after=altered(edit=edit)
            need(before==without==after)
            unchanged+=1
            if new_kind is not None:
                need(codes==[which+"_candidate_"+new_kind])
                need(not after["full"] and after["reason"]==which+" unsupported route split")
                need(len(after["sent"])==(1 if which=="entry" else 2))
                emitted+=1
            else:
                need(not codes)
                ignored+=1
    # No retained state between sequential attempts. No post-hoc route scan.
    with helper["capture_split"]() as codes:
        fresh = altered()
    need(fresh==original() and fresh["full"] and not codes)
    return dict(frozen_reader_comparisons=unchanged, internal_codes=emitted, quiet=ignored,
                unchanged_fresh_control=True,external_requests=0,original_decoder_substituted=True)
