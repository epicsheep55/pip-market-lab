"""PIP-461. Preserve the first attempt and constrain it by body-end freshness."""
import ast
from difflib import unified_diff
from functools import lru_cache
from pathlib import Path
import runpy
from types import SimpleNamespace, FunctionType

HERE = Path(__file__).resolve().parent
H = runpy.run_path(str(HERE / "header_trial.py"))


def source():
    before, v1 = H["source"]()
    # Public /order only. Leave the original header checks, stream size and timeout in place.
    # A whole-second HTTP date is checked against the captured wall instant.
    anchor = "            if not (0 <= int(r.headers.get("
    post = "        # /order priceImpact"
    assert v1.count(anchor) == v1.count(post) == 1
    v2 = v1.replace(anchor,
        '            if url == QUOTE:\n'
        '                header_ns = time.monotonic_ns()\n'
        '                wall_ns = time.time_ns()\n'
        + anchor)
    admission = '''            if url == QUOTE:
                age = r.headers.get("age", "0").strip(" \\t")
                stamp = parsedate_to_datetime(r.headers["date"])
                elapsed_ns = time.monotonic_ns() - header_ns
                if (not age.isascii() or not age.isdecimal() or stamp.tzinfo is None
                        or stamp.utcoffset().total_seconds() != 0 or elapsed_ns < 0):
                    raise Unavailable("stale or invalid response")
                date_ns = wall_ns - int(stamp.timestamp()) * 1_000_000_000
                age_ns = max(int(age) * 1_000_000_000, date_ns)
                if date_ns < -5_000_000_000 or age_ns + elapsed_ns > ttl * 1_000_000_000:
                    raise Unavailable("stale or invalid response")
'''
    return before, v2.replace(post, admission+post)


def diff():
    return "".join(unified_diff(*(s.splitlines(keepends=True) for s in source()),
                 fromfile="before/data/market_checks.py", tofile="research/data/market_checks.py"))


@lru_cache
def sources(patched):
    assert patched is True
    market = H["extract"](source()[1],{"_unique","_LIMIT","_identity_encoding","_request"})
    return market,H["sources"](True)[1]


def namespace(**kw):
    # Keep the earlier transport test untouched. Supply nanoseconds from identical fake clocks.
    if set(kw) == {"time", "monotonic"}:
        mono = kw["monotonic"]
        kw["monotonic_ns"] = lambda: round(mono()*1_000_000_000)
        kw["time_ns"] = lambda: H["T"]*1_000_000_000 + kw["monotonic_ns"]()
    return SimpleNamespace(**kw)


def make_runner():
    f = H["run"]
    return FunctionType(f.__code__, dict(f.__globals__, sources=sources, NS=namespace))


def check():
    original, combined = H["run"], make_runner()
    clean = original(False,{})
    assert clean == combined(True,{})
    kept = newly_held = no_rescue = 0
    for index in (0,1):
        for encoding in ("identity","Identity","IDENTITY","IdEnTiTy"):
            for age, date, duration, ok in (
                    (None,0,.1,True),("0",0,.1,True),("7",0,1,True),
                    ("7",0,1.000000001,False),("0",7,2,False),("8",0,.1,False),
                    ("+1",0,.1,False),("0_1",0,.1,False),("1, 1",0,.1,False),
                    ("0",-6,.1,False),("0",9,.1,False)):
                headers = {"content-encoding":encoding}
                if age is not None:
                    headers["age"] = age
                changes = {index:dict(headers=headers,age_date=date,duration=duration)}
                prev = original(True,changes)
                result = combined(True,changes)
                assert result[2] is ok
                if ok:
                    assert result == prev == clean
                    kept += 1
                elif prev[2]:
                    newly_held += 1
                else:
                    no_rescue += 1
            # Date 7s old plus one second stays just inside TTL only if the
            # header arrives on an exact second. The sale starts 2.1 seconds in.
            changes = {index:dict(headers={"content-encoding":encoding},age_date=7,duration=1)}
            assert combined(True,changes)[2] is (index == 0)
            for item in (dict(status=429),dict(status=403),dict(edit={"routePlan":[]}),
                         dict(edit={"slippageBps":99}),dict(edit={"inAmount":"0"})):
                changes = {index:dict(headers={"content-encoding":encoding},**item)}
                assert original(True,changes)[2] is combined(True,changes)[2] is False
                no_rescue += 1
    assert (kept,newly_held,no_rescue) == (24,40,64)
    # Keep all non-order code paths outside the extra timing branch.
    t = ast.parse(source()[1])
    conditional = [n for n in ast.walk(t) if isinstance(n,ast.If) and ast.unparse(n.test) == "url == QUOTE"]
    assert len(conditional) == 2
    return dict(kept=kept, additionally_held_vs_case_only=newly_held, preserved_holds=no_rescue,
                date_edges=8, body_tests=kept+newly_held+no_rescue+8, network_calls=0,
                operational_recommendation="hold pending provider shape and separate staged review")
