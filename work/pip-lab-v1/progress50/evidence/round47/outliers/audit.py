"""Independent cross-stage links for an already selected synthetic research market.

No first-row selection, vote authentication, external review clock or fee validation
is done here. The independent binding must also cover the entire original packet.
"""
from decimal import Decimal as D
from fractions import Fraction
from math import isfinite
import re

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOL = "So11111111111111111111111111111111111111112"
PROGRAMS = ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
SOURCE = "https://api.jup.ag/swap/v2/order"
IDENTITY = "mint pool quote_mint token_program at migration_at"
SCREEN = IDENTITY + (" dex migration_verified migration_coverage migration_mint migration_pool"
                     " migration_source reference_only entered approved event roster votes vetoes"
                     " profile buy sale")
LEG = ("at expires_at mode router input_mint output_mint input_raw output_raw minimum_raw"
       " slippage_bps impact_pct steps")
STEP = "label pool input_mint output_mint input_raw output_raw bps"
RECEIPT = ("side source venue mint pool input_mint output_mint input_raw requested_bps"
           " error_free public_only requested_at received_at")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _keys(obj, spec):
    _require(type(obj) is dict and obj.keys() == set(spec.split()), "Missing or unexpected fields")


def _match(obj, **fields):
    for key, value in fields.items():
        _require(type(obj[key]) is type(value) and obj[key] == value, "Mismatched "+key)


def _time(value):
    _require((type(value) is int or type(value) is float and isfinite(value))
             and value > 0, "Invalid time")
    return Fraction(str(value))


def _raw(v):
    _require(type(v) is int and 0 < v < 2**64, "Expected positive raw units")
    return v


def _impact(value):
    if type(value) is str:
        _require(1 <= len(value) <= 40 and
                 re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?",value)
                 and D(value).copy_abs() <= D("0.01"), "Invalid or excessive impact fraction")
    else:
        _require(type(value) in (int,float) and -1 <= value <= 1, "Invalid or excessive impact points")


def _path(q, buy, market):
    steps = q["steps"]
    _require(type(steps) is list and 1 <= len(steps) <= 6, "Incomplete path")
    target = steps[-1 if buy else 0]
    _keys(target, STEP)
    base, mint = market["quote_mint"], market["mint"]
    src, dst = (base,mint) if buy else (mint,base)
    _match(target,label="Pump.fun Amm",pool=market["pool"],bps=10000,input_mint=src,output_mint=dst)
    for step in steps:
        _keys(step,STEP)
        _raw(step["input_raw"])
        _raw(step["output_raw"])
        _require(type(step["bps"]) is int and 0 < step["bps"] <= 10000, "Invalid split weight")
    _match(target,**({"output_raw":q["output_raw"]} if buy else {"input_raw":q["input_raw"]}))
    if base == USDC:
        _require(len(steps)==1, "Extra direct step")
        _match(target,input_raw=q["input_raw"],output_raw=q["output_raw"])
        return
    bridge = steps[:-1] if buy else steps[1:]
    incoming, outgoing = (USDC,SOL) if buy else (SOL,USDC)
    total_in = q["input_raw"] if buy else target["output_raw"]
    total_out = target["input_raw"] if buy else q["output_raw"]
    for step in bridge:
        _match(step,input_mint=incoming,output_mint=outgoing)
        _require(step["label"] in ("Raydium","Raydium CLMM","Raydium CP")
                 and type(step["pool"]) is str and step["pool"].strip()
                 and step["pool"] not in (market["pool"],mint,USDC,SOL), "Invalid bridge")
        _require(abs(step["input_raw"]*10000-step["bps"]*total_in) <= (len(bridge)-1)*10000,
                 "Split amount mismatch")
    for field, amount in (("input_raw",total_in),("output_raw",total_out),("bps",10000)):
        _require(sum(step[field] for step in bridge) == amount,"Unbalanced bridge")


def validate(market, handoff):
    """Require exact links and normalized quote boundaries. Return None or raise ValueError."""
    _keys(market, IDENTITY)
    _keys(handoff, "screen source venue missing receipts")
    _match(handoff,source=SOURCE,venue="pumpswap")
    _keys(handoff["missing"],"buy sale")
    _match(handoff["missing"],buy=None,sale=None)
    _keys(handoff["receipts"],"buy sale")
    s = handoff["screen"]
    _keys(s, SCREEN)
    _match(s,**market)
    mint, pool = market["mint"], market["pool"]
    _require(all(type(v) is str and v.strip() and v not in (USDC,SOL,*PROGRAMS)
                 for v in (mint,pool)) and mint != pool and market["quote_mint"] in (USDC,SOL)
             and market["token_program"] in PROGRAMS, "Invalid selected market")
    _match(s,profile="screen74",dex="pumpswap",migration_verified=True,migration_coverage=True,
           migration_mint=mint,migration_pool=pool,migration_source="Solana finalized · PumpSwap",
           entered=False,approved=False,reference_only=True,event="skip",roster="flip12-v1")
    clock = _time(market["at"])
    _require(0 <= clock-_time(market["migration_at"]) <= 90,"Migration time mismatch")
    for side in ("buy","sale"):
        quote, receipt = s[side], handoff["receipts"][side]
        _keys(quote, LEG)
        _keys(receipt, RECEIPT)
        buy = side=="buy"
        src, dst, debit = (USDC,mint,500000) if buy else (mint,USDC,s["buy"]["minimum_raw"])
        _match(quote,mode="ExactIn",router="metis",input_mint=src,output_mint=dst,input_raw=debit)
        _match(receipt,side=side,source=SOURCE,venue="pumpswap",mint=mint,pool=pool,
               input_mint=src,output_mint=dst,input_raw=debit,requested_bps=74,error_free=True,
               public_only=True,requested_at=quote["at"])
        at, received = _time(quote["at"]), _time(receipt["received_at"])
        _require(clock-60 <= at <= received <= clock, "Invalid request or receipt time")
        _require(quote["expires_at"] is None or clock < _time(quote["expires_at"]), "Expired quote")
        if not buy:
            _require(_time(handoff["receipts"]["buy"]["received_at"]) <= at <= _time(s["buy"]["at"])+12,
                     "Sale request order or gap")
        out, minimum = _raw(quote["output_raw"]), _raw(quote["minimum_raw"])
        slip = quote["slippage_bps"]
        _require(type(slip) is int and 0 <= slip <= 75 and minimum <= out
                 and minimum*10000 >= out*9925
                 and abs(minimum*10000-out*(10000-slip)) < 10000, "Invalid reported minimum")
        _impact(quote["impact_pct"])
        _path(quote,buy,market)
