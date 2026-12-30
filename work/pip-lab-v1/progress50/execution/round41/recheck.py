"""PIP-369. Replay the exact proposed decoder diff using only synthetic wire bodies."""
from collections import Counter
from contextlib import redirect_stdout
from decimal import Decimal, localcontext, InvalidOperation
from hashlib import sha256
from pathlib import Path
import io, json, runpy, sys

HERE=Path(__file__).resolve().parent
CORPUS=("fee_room","repeat_asset","exact_units","lot_floor","setup_cost","cash_cap")
SUPPORT=("stop_gap","critic","quote_guard")


def same(a,b):
    """Check type, exact decimal tuple, object key order and all nested values."""
    todo=[(a,b)]
    while todo:
        x,y=todo.pop()
        assert type(x) is type(y)
        if type(x) is dict:
            assert tuple(x)==tuple(y)
            todo.extend((x[k],y[k]) for k in x)
        elif type(x) is list:
            assert len(x)==len(y)
            todo.extend(zip(x,y,strict=True))
        elif type(x) is Decimal:
            assert x.as_tuple()==y.as_tuple()
        elif type(x) is float:
            assert x.hex()==y.hex()
        else:
            assert x==y


def nonfinite(data):
    pending=[data]
    while pending:
        x=pending.pop()
        if type(x) is dict:pending.extend(x.values())
        elif type(x) is list:pending.extend(x)
        elif type(x) is Decimal and not x.is_finite():return True
        elif type(x) is float and x.hex() in ("inf","-inf","nan"):return True
    return False


def raw(fn,*args):
    try:return fn(*args)
    except (ValueError,ArithmeticError,RecursionError):return None


def local(fn,error,buf):
    try:return fn(buf)
    except error as exc:
        assert type(exc) is error and exc.args==("invalid quote",)
        assert exc.__context__ is None and exc.__cause__ is None
        return None


def compare():
    standalone=runpy.run_path(str(HERE/"decoder.py"))
    base=runpy.run_path(str(HERE/"stop_gap/baseline.py"))
    source=runpy.run_path(str(HERE/"proposal.py"))
    before,after,patch=source["builds"]()
    assert patch.encode()==(HERE/"Proposed.diff").read_bytes()
    old=source["isolate"](before)
    proposed=source["isolate"](after)
    assert standalone["LIMIT"]==base["LIMIT"]==196608
    total,distinct=Counter(),{}
    owners={}
    for owner in CORPUS:
        cases=runpy.run_path(str(HERE/owner/"cases.py"))["cases"]
        names=set()
        row=Counter()
        for name,body,was,now in cases():
            assert type(name) is str and name not in names and type(body) in (bytes,bytearray)
            assert type(was) is type(now) is bool and (was or not now)
            names.add(name)
            original=bytes(body)
            key=sha256(original).hexdigest()
            previous=raw(base["_parse"],body)
            result=local(standalone["decode"],standalone["InvalidQuote"],body)
            changed=raw(proposed,body,True)
            assert (previous is not None)==was and (result is not None)==now,(owner,name,was,now)
            same(result,changed)
            assert not nonfinite(result)
            if now:same(previous,result)
            if was and not now:assert nonfinite(previous)
            # The ordinary non-order endpoint decoder remains byte-for-byte in behavior.
            same(raw(old,body,False),raw(proposed,body,False))
            assert bytes(body)==original
            label="retained" if now else "new_nonfinite_hold" if was else "old_hold"
            assert distinct.setdefault(key,label)==label
            row[label]+=1
        owners[owner]=dict(cases=row.total(),outcomes=dict(row))
        total.update(row)
    extra=0
    for traps in (False,True):
        for token in ("1e1000000000000000000","0e1000000000000000000","1e-1999999999999999998"):
            doc=('{"unused":[{"field":'+token+'}]}').encode()
            with localcontext() as ctx:
                ctx.traps[InvalidOperation]=traps
                ctx.clear_flags()
                assert local(standalone["decode"],standalone["InvalidQuote"],doc) is None
                assert raw(proposed,doc,True) is None and not any(ctx.flags.values())
                initial=raw(old,doc,True)
                assert initial is None if traps else nonfinite(initial)
            extra+=1
    return dict(source_sha256=source["PIN"],diff_sha256=sha256(patch.encode()).hexdigest(),
                cases=total.total(),outcomes=dict(total),distinct_wire_bodies=len(distinct),
                distinct_outcomes=dict(Counter(distinct.values())),owners=owners,
                retained_values_exact=True,prior_holds_promoted=0,non_order_changes=0,
                arithmetic_context_controls=extra)


def main():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode and sys.get_int_max_str_digits()==4300):
        raise SystemExit("Run Python 3.12 -B -I -S with its standard integer limit")
    data=compare()
    print(data["cases"],data["outcomes"],data["distinct_wire_bodies"],data["distinct_outcomes"])
    if sys.argv[1:]==["--compare-only"]:return
    helpers={}
    for owner in CORPUS+SUPPORT:
        path=HERE/owner/("cases.py" if owner in CORPUS else "test.py")
        out=io.StringIO()
        with redirect_stdout(out):
            runpy.run_path(str(path),run_name="__main__")
        helpers[owner]=dict(file_sha256=sha256(path.read_bytes()).hexdigest(),passed=True)
        print(owner,"passed")
    helpers["execution"]=dict(file_sha256=sha256((HERE/"decoder.py").read_bytes()).hexdigest(),passed=True)
    result=dict(study="PIP-369",contributors=len(helpers),checks=helpers,synthetic=True,
                actual_requests=0,installed_changes=0,**data)
    payload=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    dest=HERE/"Results.json"
    if sys.argv[1:]==["--record"]:
        with dest.open("xb") as f:f.write(payload)
    assert dest.read_bytes()==payload
    print(sha256(payload).hexdigest())


if __name__=="__main__":
    main()
