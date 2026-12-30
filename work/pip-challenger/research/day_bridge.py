"""Use the locally installed, verified day-trader computations without any broker."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
import hashlib
import math
from pathlib import Path
from types import ModuleType

SEED = 19
PATHS = 10_000
STEP = 300
HORIZON = 3
MIN_HOURS = 20
# Tested workspace versions. Never execute a downloaded or silently replaced file.
_FILES = {
    "budget": ("budget/size", "2dcb2ef604a92fb022ca210eb67a9b28ef82fefe5f7a2382ce2592461a6d3cba"),
    "risk": ("risk/check", "6faf9372c20d30b33dbc6175d0d81935f8dc88bc8e94aacd2ed0ae6919aafa18"),
    "entry": ("entry/entry","11518ca87e329520741044329e37066207d8a096d37809cd29ebed9f6d2776ec"),
    "sim": ("timemachine/timemachine", "5e73d566c78e5e42142371319491eef6257b6fc31fab5a87aa62506d03e9b5a1"),
    "scan": ("scanner/scan", "2cc0d99a4f21d2b8a28b6917d527ca17e3a71dea0951365d5f82c6b5afcac913"),
    "exit": ("exit/exit", "8183a2cc5c71cecef33d7ae6a401416a5d042aeb7d130a1f8d5e8a51642447fc"),
    "alerts": ("alerts/alerts", "2db22d8e9b27ff1776600dd53664e21b55fc8787ed1abdd9e6f1e79bcc80c74f"),
}


def _installed():
    for root in Path(__file__).resolve().parents:
        base = root / ".agents" / "skills"
        if (base / "trader-timemachine" / "timemachine.py").is_file():
            return base
    raise ValueError("The original day-trader package is unavailable here")


@lru_cache(maxsize=len(_FILES))
def component(key):
    name, expected = _FILES[key]
    target = _installed() / ("trader-" + name + ".py")
    src = target.read_bytes()
    if hashlib.sha256(src).hexdigest() != expected:
        raise ValueError("The installed day-trader calculation changed. Recheck it first.")
    module = ModuleType("offline_" + key)
    module.__file__ = str(target)
    exec(compile(src, str(target), "exec"), module.__dict__)
    return module


def index_plan(symbol, stop=85, target=120):
    """The stock planner rounds to cents. Index 100 avoids erasing tiny prices."""
    plan = component("exit").compute(Decimal(100), "price", Decimal(str(stop)),
                                    "price", Decimal(str(target)))
    values = {k: float(plan[k]) for k in ("entry","stop","target","reward_risk")}
    rules = component("alerts").rules_from_plan(dict(symbol=symbol, **values))
    # US closing-bell alerts do not apply. A separate 15-minute research limit applies.
    return values, [dict(type=r["type"], index=r["price"]) for r in rules if r["type"] in ("stop","target")]


def validate_bars(rows, interval):
    """Return one positive-volume record per exact UTC slot. Never fill a gap."""
    if type(interval) is not int or interval not in (60,STEP):
        raise ValueError("Unexpected candle size")
    result = {}
    for row in rows:
        if (not isinstance(row,(list,tuple)) or len(row)!=6 or
                any(type(x) not in (int,float) or not math.isfinite(x) for x in row)):
            raise ValueError("Malformed candle")
        at,o,h,l,c,v = row
        if (type(at) is not int or at <= 0 or at % interval or at in result
                or not 0 < l <= min(o,c) <= max(o,c) <= h < 1e12 or v <= 0):
            raise ValueError("Unreliable candle")
        result[at] = dict(start=datetime.fromtimestamp(at,UTC),o=o,h=h,l=l,c=c,v=v)
    return result


def block(bars, start, n, step=STEP):
    found = [bars.get(start+i*step) for i in range(n)]
    return found if all(found) else []


def setup(chunk):
    """One fresh close beyond the previous 15-minute high and above-normal volume."""
    if len(chunk)!=4:
        return None
    hit = component("scan").orb_hit(chunk,3)
    baseline = sum(b["v"] for b in chunk[:3])/3
    return dict(confirmed=bool(hit), volume_ratio=chunk[3]["v"]/baseline,
                high=max(b["h"] for b in chunk[:3]), low=min(b["l"] for b in chunk[:3]),
                trigger=bool(hit) and chunk[3]["v"] >= 1.5*baseline)


def time_pool(bars, cutoff):
    """Read only prior, disjoint 1-hour blocks, anchored before the current setup."""
    end = cutoff - 4*STEP
    if type(end) is not int or end % STEP:
        raise ValueError("The cutoff must be a completed five-minute boundary")
    windows = []
    earliest = min(bars, default=end)
    for earlier in range(60*24):
        start = end - (earlier+1)*3600
        session = block(bars,start,12)
        if session:
            windows.append(session)
        if start < earliest:
            break
    return windows[::-1]


def prior_events(blocks, stop, target):
    """One candidate per disjoint historical block with the exact same entry rule."""
    record = dict(target=0,stop=0,neither=0)
    multipliers = []
    end_moves = []
    for session in blocks:
        for i in range(3, len(session)-HORIZON):
            if not setup(session[i-3:i+1])["trigger"]:
                continue
            start = session[i]["c"]
            result = "neither"
            for b in session[i+1:i+1+HORIZON]:
                if b["l"]*100 <= stop*start:
                    result = "stop"
                    break
                if b["h"]*100 >= target*start:
                    result = "target"
                    break
            record[result] += 1
            factor = (dict(target=target/100, stop=stop/100).get(result, session[i+HORIZON]["c"]/start))
            multipliers.append(factor)
            end_moves.append(100*(session[i+HORIZON]["c"]/start-1))
            break
    record["n"] = len(multipliers)
    record["endpoint_moves"] = end_moves
    record["median_move"] = None
    if multipliers:
        from statistics import median
        record["median_move"] = round(100*(median(multipliers)-1),3)
    return record


def market_read(bars, at):
    """Features available at a decision, separate from all forward labels."""
    cutoff = int(at//STEP)*STEP
    current = block(bars,cutoff-4*STEP,4)
    from research.units import entry_test
    signal = setup(current)
    if signal is not None and entry_test(current)!=signal["trigger"]:
        raise ValueError("The scanner and entry timer disagree")
    window = block(bars,cutoff-15*STEP,15)
    hist = []
    for n in range(1,25):
        b = bars.get(cutoff-n*STEP)
        if not b:
            break
        hist.append(b["c"])
    info = dict(atr=None,rsi=None,setup=signal,history=[],cutoff=cutoff)
    if hist:
        info["history"] = [round(100*c/hist[0],5) for c in reversed(hist)]
    if window:
        info["rsi"] = component("scan").rsi([b["c"] for b in window])
        atr, n = component("exit").atr_of(window)
        if n == 14:
            info["atr"] = 100*atr/window[-1]["c"]
    return info


def replay(bars, at, *, symbol="MARKET"):
    """Adapt the original engine to 24/7 prices, preserving its default RNG and stop-first rule."""
    read = market_read(bars, at)
    plan, levels = index_plan(symbol)
    prior = time_pool(bars, read['cutoff'])
    read.update(plan=plan, alerts=levels, hours=len(prior), draw=None,
                historical=prior_events(prior,plan["stop"],plan["target"]))
    if len(prior)<MIN_HOURS or not read["setup"]:
        return read
    # The original slot sampler consumes a separate pool per future bar.
    # No synthetic overnight reset. No NYSE clocks or rounded token prices.
    ratios = []
    for history in prior:
        for previous,current in zip(history,history[1:]):
            ratios.append(tuple(current[k]/previous["c"] for k in ("o","h","l","c")))
    engine = component("sim")
    mc = engine.simulate([[]]+[ratios]*HORIZON,100.,plan["stop"],plan["target"],
                         0,HORIZON,replays=PATHS,seed=SEED,window=0)
    mc["until"] = datetime.fromtimestamp(at+HORIZON*STEP,UTC).strftime("%H:%M")
    mc["verdict"] = engine.verdict(mc)
    mc["notes"] = engine.verdict_notes(mc)
    mc["bands"] = [[p[0],p[2],p[4]] for p in mc["bands"]]
    for k in ("sample_paths","hist"):
        del mc[k]
    read["draw"] = mc
    return read
