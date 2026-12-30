"""Independent checks for the in-memory warning helper. No application imports."""
import ast
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent


def isolated():
    tree = ast.parse((HERE.parent / "issuer.py").read_bytes())
    fn, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name=="report_warnings"]
    # Execute only the definition with a closed builtin set. Both injected
    # callbacks work on synthetic values in memory.
    allowed = dict(type=type, str=str, dict=dict, int=int, float=float, bool=bool,
                   set=set, any=any, all=all, Exception=Exception)
    for n in ast.walk(fn):
        assert not isinstance(n, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal))
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Name):
                assert n.func.id in {*allowed, "history", "warning"}, n.func.id
            else:
                assert isinstance(n.func, ast.Attribute) and n.func.attr in {"get","strip","values","items"}
    scope = {"__builtins__": allowed}
    exec(compile(ast.Module([fn], type_ignores=[]), "<report warnings>", "exec"), scope)
    return scope["report_warnings"]


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    call = isolated()
    base = runpy.run_path(str(HERE / "verify.py"))
    e = base["load"]()
    seed, raw, _ = base["report_case"](e)
    now = base["NOW"]
    c = e["audit"](seed, raw, now-2)
    ordinary = dict(raw, creatorTokens=[])
    empty = dict(rug=False, sold=False, hold=False)
    prior = dict(rug=True, sold=True, hold=True)
    text = dict(rug=False, sold=False, hold=True)

    def check(token=c, data=ordinary, at=now, *, history=e["_history"], warning=e["warning"]):
        before = deepcopy(data)
        result = call(token, data, at, history=history, warning=warning)
        assert data == before
        if result is not None:
            assert type(result) is dict and result.keys()==empty.keys()
            assert all(type(v) is bool for v in result.values())
        return result

    assert check(data=raw) == prior
    assert check() == check(data={k:v for k,v in ordinary.items() if k!="dumped"}) == empty
    assert check(history=lambda *_:dict(dev_rugs=0,dev_dumps=0)) == empty
    assert check(history=lambda *_:dict(dev_rugs=1)) == check(data=dict(ordinary,rugged=True)) == dict(text,rug=True)
    assert check(history=lambda *_:dict(dev_dumps=2)) == check(data=dict(ordinary,dumped=True)) == dict(text,sold=True)
    assert not e["dev_complete"](c,now)
    alerted = replace(c,dev_status="issuer sale")
    assert check(alerted) == text and check(e["_warning"](alerted,{})) == empty
    for v in (False,0.0,"",1):
        assert check(replace(c,dev_dumps=v)) == text
    bucket = {}
    for report in (raw,ordinary):
        flags = check(data=report)
        kept = e["_warning"](c,bucket,rug=flags["rug"],sold=flags["sold"])
        assert kept.dev_rugs == kept.dev_dumps == 1 and check(kept)==text
        assert not e["dev_complete"](kept,now)
    assert e["_warning"](replace(c,mint="N"*32),bucket).dev_dumps is None

    assert check(at=c.audit_at+600) == empty
    for clock in (True, c.audit_at-1, c.audit_at+600.001, float("nan"),float("inf")):
        assert check(at=clock) is None
    for data in (None,[],{},dict(ordinary,mint="N"*32),dict(ordinary,creator="N"*32)):
        assert check(data=data) is None
    for token in (replace(c,audit_at=True),replace(c,creator=""),replace(c,mint=c.creator)):
        assert check(token) is None
    def broken(*_):
        raise ValueError("synthetic")
    invalid = [None,[],False,dict(dev_rugs=False),dict(dev_dumps=-1),dict(dev_rugs=1.),
               dict(dev_prior_launches=1),dict(dev_dumps=None)]
    for bad in invalid:
        assert check(history=lambda *_: bad) is None
    assert check(history=broken) is check(warning=broken) is check(warning=lambda _:1) is None
    # Ambiguity must withhold the row without inventing an adverse fact or
    # discarding a separately supported one.
    malformed = (1, "true", [], 0, 0.0, None)
    for v in malformed:
        data = dict(ordinary,dumped=v)
        audited = e["audit"](seed,data,now-2)
        assert audited.contract_safe is True
        assert check(audited,data) == text
        assert check(data=dict(ordinary,rugged=v)) == text
        assert check(data=dict(ordinary,rugged=v,dumped=True)) == dict(text,sold=True)
        assert check(data=dict(ordinary,rugged=True,dumped=v)) == dict(text,rug=True)
        assert check(data=dict(raw,rugged=v,dumped=v)) == prior
    assert check(data={k:v for k,v in ordinary.items() if k not in ("dumped","rugged")}) == empty
    public = base["sales"](e)
    assert check(public,dict(ordinary,tokenProgram=public.token_program)) == empty
    return dict(incomplete_prior_flags=prior,unknown_history_complete=False,
                text_hold_before_normalization=True,current_mint_bucket_carried=True,
                rejected_invalid_history=len(invalid)+1,malformed_flag_cases_held=5*len(malformed),
                signer_identity_requires_separate_check=True,helper_io=False)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
