"""Isolate the staged header, stamp and screen branches with invented, qualified inputs."""
import ast
from dataclasses import dataclass, replace
from decimal import Decimal
from email.utils import formatdate
from itertools import product
import math
from pathlib import Path
from runpy import run_path
import sys
from types import FunctionType, SimpleNamespace

from diagnostic import classify, counts

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
STAGE = FIXED / "operator/trial03"
sys.path.insert(0, str(STAGE))
from data import reference_rate as rate

BASE = 1_800_000_000
NS = 1_000_000_000


@dataclass(frozen=True)
class Market:
    mint: str
    observed_at: float
    pair: str = "pool"
    quote_mint: str = "unit"
    dex_id: str = "pumpswap"
    token_program: str = "token"
    mint_check: str = "verified"
    mint_decimals: int = 6
    price: float = 1.
    source: str = "live"
    quote_check: str = ""


def complete(task):
    try:
        task.send(None)
    except StopIteration as answer:
        return answer.value
    finally:
        task.close()
    raise AssertionError("unexpected wait")


def scanner():
    # Use only the staged grouping and proof branch. Both qualifying response
    # shapes are stipulated here. The independent reader exercises body parsing.
    file = STAGE / "data/market_checks.py"
    code = [fn for fn in ast.parse(file.read_bytes()).body
            if getattr(fn,"name","") in ("screen","usd_quotes")]
    assert len(code)==2

    async def gather(left, right):
        return await left, await right

    env = dict(USDC="unit", WSOL="wrapped", PRICE="fixture", replace=replace, Unavailable=ValueError,
               math=math, mint_address=lambda x: bool(x),
               rug_issues=lambda *args: [], asyncio=SimpleNamespace(gather=gather))
    exec(compile(ast.Module(code,[]), str(file), "exec"), env)

    def run(stamps, *, wall, tick, position, raw=None, block=1000):
        async def mints(client, tokens, *, _inputs):
            _inputs["mint"] = stamps["mint"]
            return tokens, "verified", 1000

        async def prices(client, method, url, *, ttl, params, _inputs):
            assert (method,url,ttl)==("GET","fixture",60)
            price = stamps["raw"] if raw is None else raw
            _inputs.update(raw=price, price=stamps["price"])
            return {asset:dict(usdPrice=float(price) if asset=="unit" else 1.,
                               blockId=block if asset=="unit" else 1000)
                    for asset in params["ids"].split(",")}

        env.update(verify_mints=mints, _request=prices, time=SimpleNamespace(time=lambda:wall))
        tokens = [Market("slot"+str(i),wall-1) for i in range(3)]
        rows, labels, proofs = complete(env["screen"](None,tokens,position-1,False,True,include_inputs=True))
        current = [rate.reference_usdc(r,p,cycle=position,now=wall,tick_ns=tick)
                   for r,p in zip(rows,proofs,strict=True)]
        return dict(marks=labels["Jupiter"], captured=sum(p is not None for p in proofs),
                    usable=sum(v is not None for v in current))
    return run


def run():
    owner = run_path(str(HERE/"peer_drop/module.py"))
    original = owner["_read"]
    mock = owner["_staged"]()
    check = scanner()

    def pair(wall, price, mint, *, age="0", duration_ns=0, position=1, raw=None, block=1000):
        read = FunctionType(original.__code__, dict(original.__globals__, WALL=wall))
        read.__kwdefaults__ = original.__kwdefaults__
        stamps, categories = {}, {}
        for kind, unix in (("mint",mint),("price",price)):
            status, _ = read(mock, stamps, kind, offset=unix-wall, age=age, body_ns=duration_ns)
            assert status=="accepted", (kind,status)
            categories[kind] = classify([formatdate(unix,usegmt=True)],wall)
            assert (categories[kind]=="ahead") == (stamps[kind][3]<0)
        return counts(**categories),check(stamps,wall=wall+duration_ns/NS,
                         tick=owner["TICK"]+duration_ns,position=position,raw=raw,block=block)

    result = {}
    all_marks, passed = 0, 0
    for j,k in product(range(6),repeat=2):
        flags, screen = pair(BASE, BASE+j, BASE+k, age="3", duration_ns=100_000_000)
        assert flags["either_date_future"]==bool(j or k)
        assert flags["both_date_future"]==bool(j and k)
        assert screen["usable"]==screen["captured"]==(0 if j or k else 3)
        all_marks += screen["marks"]=="5/5 USD marks"
        passed += screen["usable"]>0
    assert (all_marks,passed)==(36,1)
    result["offset_matrix"] = dict(pairs_with_all_marks=all_marks, usable_pairs=passed,
                                    ineligible_pairs=36-passed, missing_row_proofs=3*(36-passed))

    # Aligned controls with identical source and transmission offsets, synthetic
    # HTTP dates from a whole-second origin. No delay is added to any real clock.
    hist = {}
    for phase in (.125,.875):
        totals = dict(positions=12, full_marks=0, future_price=0, future_mint=0, usable_rows=0)
        for i in range(12):
            issued = BASE+30*i+phase
            flags, screen = pair(issued+.0625,math.floor(issued+.25),math.floor(issued),position=i+1)
            totals["full_marks"] += screen["marks"]=="5/5 USD marks"
            totals["future_price"] += flags["price_date_future"]
            totals["future_mint"] += flags["mint_date_future"]
            totals["usable_rows"] += screen["usable"]
        hist[str(phase)] = totals
    assert hist["0.125"]["usable_rows"]==36 and hist["0.875"]["usable_rows"]==0
    result["aligned"] = hist

    # Sweep all sixteenth-second phases. These are exact counterexamples, not frequencies.
    matrix = {}
    for delta in (0,.125,.25,.5,1,5):
        matrix[str(delta)] = []
        for lag in (0,.125,.25,.5,1):
            future = 0
            for p in range(16):
                sent = BASE+p/16
                measured, _ = pair(sent+lag, math.floor(sent+delta), math.floor(sent))
                future += measured["price_date_future"]
            assert future == min(16,max(0,16*(delta-lag)))
            matrix[str(delta)].append(future)
    result["future_per_16"] = matrix
    # Header fence and reader use separate clock samples. A change before
    # observation affects the stamp. No later wait repairs a captured lead.
    edge = BASE+1
    date = formatdate(edge,usegmt=True)
    for invalid in (None, [], [date,date], ["not a date"], [date.replace(" GMT","")], [False]):
        assert classify(invalid,BASE)=="unknown"
    for invalid in (None, False, float("nan"), float("inf"), -1):
        assert classify([date],invalid)=="unknown"
    assert classify([date],edge)=="nonfuture"
    assert classify([date],math.nextafter(float(edge),-math.inf))=="ahead"
    assert classify([date],edge-5)=="ahead"
    assert classify([date],math.nextafter(float(edge-5),-math.inf))=="over5"
    assert counts()["mint_date_unknown"]==counts()["price_date_unknown"]==1
    drift = {}
    for label, fence, reader, expected in (
        ("still_ahead", edge-.125, edge-.0625,(1,1)),
        ("crossed_before_read", edge-.0625, edge,(1,0)),
        ("rollback_between_samples", edge, edge-.0625,(0,1))):
        before = counts(price=classify([date],fence))
        after, observed = pair(reader,edge,edge-1,duration_ns=1_000_000_000)
        actual = (before["price_date_future"],after["price_date_future"])
        assert actual==expected and observed["usable"]==(0 if expected[-1] else 3)
        drift[label]=dict(before=actual[0], at_read=actual[1], usable_after_1s=observed["usable"])
    result["counter_timing"] = drift

    # Correct signs alone cannot establish usability. Movement of either clock
    # independently spends the mint's remaining budget. A later regression fails.
    good = rate.Stamp(BASE,NS,0,0.)
    old = rate.Stamp(BASE,NS,29,1.)
    c = Market("one",BASE-1)
    proof = rate.capture(c,cycle=1,slot=1000,raw_usdc=1,block=1000,price_clock=good,mint_clock=old)
    assert proof is not None
    for wall, tick, expected in ((BASE+1,2*NS,True), (BASE+.5,2*NS+1,False),
            (BASE+1.25,NS+100_000_000,False), (BASE-.25,NS+1,False),(BASE+.25,NS-1,False)):
        assert (rate.reference_usdc(c,proof,cycle=1,now=wall,tick_ns=tick) is not None)==expected
    for value in (Decimal("1.006"),Decimal("1.000000000000000000001")):
        flags, denial = pair(BASE,BASE,BASE,raw=value)
        assert not flags["either_date_future"] and not denial["usable"]
        assert denial["marks"]=="5/5 USD marks"
    flags,denial=pair(BASE,BASE,BASE,block=1097)
    assert not flags["either_date_future"] and not denial["usable"]
    assert denial["marks"]=="4/5 USD marks"
    result["other_causes"] = ["peg", "decimal_precision", "block_offset"]
    return result
