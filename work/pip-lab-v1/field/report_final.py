"""Describe the frozen two-window illustration using the three separate cost scenarios."""
from pathlib import Path
from decimal import Decimal as D
from collections import Counter
import hashlib
import sys
import json

FOLDER=Path(__file__).resolve().parent
PRIOR="980a0b5f82adfa23d9cca95345fc885aae0684c33dd3cfc41384def41dfcb474"


def read(path,pin):
    assert path==path.resolve() and path.is_file() and path.stat().st_size<2000000
    b=path.read_bytes()
    assert hashlib.sha256(b).hexdigest()==pin
    return json.loads(b)


def cents(x):
    if x is None:
        return "Missing"
    assert type(x) is int
    return f"{D(x)/10000:+.4f}¢" if x else "0¢"


def quotes(x):
    if x is None:
        return "Missing"
    assert isinstance(x,str) and 0<D(x)<1e14
    return f"{D(x):f}".rstrip("0").rstrip(".") if "." in x else x


def same(sample,prior):
    assert sample["study"]==prior["study"] and sample["distinct_selection_windows"]==4
    assert sample["raw"]["2"]=="missing" and not (FOLDER/"2.json").exists()
    assert all(sample["raw"][k]==h for k,h in prior["raw"].items())
    assert sample["windows"][0]==prior["windows"][0]
    assert [q["start"] for q in sample["windows"]]==["a","b"]
    assert sample["orders"]==sample["eligible_pilot_count"]==sample["closed_for_promotion"]==0
    for w,p in zip(sample["windows"],prior["windows"],strict=True):
        assert all(w[k]==p[k] for k in ("start","asof","picks","available","missing","mood"))
        assert len(w["choices"])==len(p["choices"])==24
        for r,o in zip(w["choices"],p["choices"],strict=True):
            assert all(r[j]==o[j] for j in ("basket","capacity","chosen","id"))
        for k,z in w["prices"].items():
            assert all(p["prices"][k][a]==z[a] for a in ("ask","ask_ms","capacity","minimum"))
            assert z["capacity"]=="above ceiling" and D(z["minimum"])==D(5)


def render(v):
    labels=("22:05 → 10:05","04:05 → 16:05")
    rows=[]
    market_checks=[]
    used=distinct=selected=0
    for label,window in zip(labels,v["windows"],strict=True):
        counts=Counter(r["chosen"] for r in window["choices"])
        selected+=24-counts[None]
        assert sorted(x for x in counts if x)==window["picks"]
        assert all(x["basket"]=="majors" for x in window["choices"] if x["chosen"])
        for sym in window["picks"]+["SOLUSDT","SOLUSDC"]:
            q=window["prices"][sym]
            pick=bool(counts.get(sym,0))
            samples=counts[sym] if pick else "Control"
            arr=[cents(q["net"].get(k)) for k in ("spread","standard","stress")]
            if pick:
                distinct+=1
                if q["net"].get("standard") is not None:
                    used+=1
            parts=[label,sym,str(samples),quotes(q["ask"]),quotes(q.get("bid")),*arr]
            (rows if pick else market_checks).append("| "+" | ".join(parts)+" |")
    assert selected==5 and distinct==4
    head="| UTC | Market | Selections | Entry ask | Later bid | Spread only | Standard | Stress |\n|---|---|---:|---:|---:|---:|---:|---:|"
    return f"""# Could the public spot comparison fit $8?

**No selected order fit.** All four selected market windows had a minimum of 5 USDT. The hypothetical amount was 0.62, with an all-in ceiling of 0.80. The frozen prices can illustrate direction. No order was placed, no sale was booked and there is no measured portfolio gain or loss.

The two signal snapshots ran twelve rules on each of two baskets. Of the 48 choices, 43 held cash. Five selections produced four distinct market windows. The same XRP price appears in two choices and counts once below. The Solana basket stayed in cash. The public Binance spot check is separate from the Jupiter scanner. It cannot establish a Solana route or justify a larger ticket.

## Four market windows

The first clock starts on December 27, 2026 and ends on December 28. The second starts and ends on December 28. Times are UTC. The first closing window was missed. Those two prices remain unknown. The second window is also separate from any earlier TAO vote. Standard pricing is available in {used} of {distinct} distinct selections.

{head}
{chr(10).join(rows)}

## Same-size controls

{head}
{chr(10).join(market_checks)}

All controls had the same 5-unit minimum in their respective quote currencies. Holding cash has a modeled change of zero. Every result in cents assumes parity with the dollar, one independent 0.62 hypothetical purchase and no compounding. We use the displayed ask and later bid, requiring sufficient displayed quantities, and round proceeds down once to millionths. Standard takes 0.2% on each side and 0.31¢ per side. Stress takes 0.5% per side and 0.62¢ per side. The spread column uses neither additional allowance. These fixed illustrations are independent of any personal fee tier. No intra-period stop or price path is known. The two 12-hour windows overlap.

[Method](Field.md) · [Selections before final prices](comparison-5.json) · [Calculation](comparison-6.json) · [Reproduction code](../teams/forward_recount/verify.py)
"""


if __name__=="__main__":
    prior=read(FOLDER/"comparison-5.json",PRIOR)
    scored=read(FOLDER/"comparison-6.json",sys.argv[1])
    same(scored,prior)
    body=render(scored).encode()
    f=FOLDER/"README.md"
    if not f.exists():
        with f.open("xb") as stream:stream.write(body)
    assert f.read_bytes()==body
    print("report",hashlib.sha256(body).hexdigest())
