"""Stricter offline result for two *already completed* synthetic responses.

No copy of the packet is persisted. No fresh response or retry can be requested here.
The header and monotonic metadata is supplied by the test double, not retained in the app.
"""
from email.utils import parsedate_to_datetime, formatdate
from pathlib import Path
import runpy
from types import FunctionType

HERE = Path(__file__).resolve().parent
B = runpy.run_path(str(HERE/"body_trial.py"))
H = B["H"]
P, R = H["P"], H["R"]
NS = 10**9


def confirm(captured, finish, base):
    if not base[2]:
        return base
    try:
        if base[1] != 2 or len(captured) != 2:
            raise ValueError
        bounds = []
        for _, _, headers, wall, mono in captured:
            stamp = headers["date"]
            date = parsedate_to_datetime(stamp)
            if (date.tzinfo is None or stamp != formatdate(date.timestamp(), usegmt=True)
                    or not 0 <= mono <= finish):
                raise ValueError
            raw_age = headers.get("age","0").strip(" \t")
            if not (raw_age.isascii() and raw_age.isdecimal()):
                raise ValueError
            # Compare both messages at the end without adding their Age and Date estimates.
            delta = wall - int(date.timestamp()) * NS
            if delta < -5*NS or max(int(raw_age)*NS,delta) + finish - mono > 8*NS:
                raise ValueError
            bounds.append(mono)
        if not 0 <= bounds[1] - bounds[0] <= finish - bounds[0] <= 12*NS:
            raise ValueError
        labels = {}
        strict = P["tests"]("strict")
        candidate = R["fixture"]("buy","bridge")["c"]
        amount = 500000
        for index, (params, raw, _, _, _) in enumerate(captured):
            src, dst = ((P["USDC"],candidate.mint),(candidate.mint,P["USDC"]))[index]
            if (params["inputMint"],params["outputMint"],params["amount"],params["slippageBps"]) != (
                    src,dst,str(amount),"74"):
                raise ValueError
            amount = strict(candidate, dict(body=raw,src=src,dst=dst,raw=amount), labels)
        return base
    except R["ERRORS"]:
        return ("shadow hold",base[1],False)


def constrained_run(patched, changes):
    captures, instances = [], []

    class MemoryOnly(H["Stub"]):
        def __init__(self, changes):
            super().__init__(changes)
            instances.append(self)

        def stream(self, method, parsed, *, params, **kwargs):
            response = super().stream(method,parsed,params=params,**kwargs)
            served = response.aiter_bytes
            start = round(self.t * NS)
            info = dict(response.headers)
            async def once(size):
                data = bytearray()
                async for chunk in served(size):
                    data.extend(chunk)
                    yield chunk
                captures.append((params,bytes(data),info,H["T"]*NS+start,start))
            response.aiter_bytes = once
            return response

    run = B["make_runner"]()
    test = FunctionType(run.__code__,dict(run.__globals__, Stub=MemoryOnly))
    base = test(patched,changes)
    assert len(instances) == 1
    return confirm(captures,round(instances[0].t*NS),base)


def check():
    run = B["make_runner"]()
    normal = ("verified",2,True)
    held = ("shadow hold",2,False)
    assert constrained_run(True,{}) == normal
    counts = dict(old_body_expired=0, carried_age=0, missing=0, clean=0, over_cap_sale=0)
    for index in (0,1):
        mixed = {"content-encoding":"Identity"}
        changes = {index:dict(headers=mixed)}
        assert constrained_run(True,changes) == normal
        counts["clean"] += 1
        changes[index].update(age_date=7,duration=2)
        assert not run(True,changes)[2] and constrained_run(True,changes) == run(True,changes)
        counts["old_body_expired"] += 1
        changes[index].update(status=429)
        assert not run(True,changes)[2] and constrained_run(True,changes) == run(True,changes)
        counts["missing"] += 1
        for age in (5,6,7):
            changes = {0:dict(headers={"age":str(age)}),1:dict(headers={"age":"0"})}
            changes[index]["headers"].update(mixed)
            assert run(True,changes) == normal
            assert constrained_run(True,changes) == (normal if age == 5 else held)
            counts["carried_age"] += 1
        changes = {0:dict(headers={}),1:dict(headers={},edit=dict(priceImpact=1.01))}
        changes[index]["headers"].update(mixed)
        assert run(True,changes) == normal and constrained_run(True,changes) == held
        counts["over_cap_sale"] += 1
    return dict(tests=counts, prior_parser_controls_only=True, external_calls=0, real_quotes=0,
                stage="withhold only", provider_market_age_known=False)
