"""Synthetic, single-use paper receipt exercise. No market or account interfaces."""
import hashlib
import json
import runpy
import sys
from decimal import Decimal as D, DecimalException
from pathlib import Path

here = Path(__file__).resolve().parent
study = here.parents[1]
lab = study.parent
old = lab / "teams/quantity_hold"
if sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
    raise RuntimeError("Use Python 3.12 -B")


def pinned(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Source changed")
    return path


freeze = json.loads((study / "Freeze.json").read_bytes())
summary = "runs/brief29/margin/Summary.json"
pins = json.loads(pinned(lab / summary, freeze["sources"][summary]).read_bytes())["inputs"]
for name in ("record.py", "replay.py"):
    pinned(old / name, pins["teams/quantity_hold/" + name])
sys.path.insert(0, str(old))
import record, replay as v
sys.path.pop(0)
if Path(v.__file__) != old/"replay.py" or Path(record.__file__) != old/"record.py":
    raise ImportError("Wrong spot model")
rule = "robustness/omit_jump"
choose = runpy.run_path(str(pinned(study/rule/"rule.py", freeze["rules"][rule])))["choose"]

# Invented venue and terms. Integer seconds from a synthetic origin. One fixed slot.
SOURCE, SLOT = "fixture-spot-USDT", "weekly-001"
H = 3600
REVIEW, ENTRY, EXIT = 168*H, 169*H, 193*H
TERMS = v.Rule(*map(D, (".01","100",".01",".01",".10","100",".10",".0000001")))


def need(ok):
    if not ok:
        raise ValueError("ineligible")


def number(x, step):
    need(type(x) is D and x.is_finite() and 0 < x <= 1_000_000 and x % step == 0)
    return x


def second(x):
    need(type(x) is int)
    return x


def seal(prior):
    """Create this independent commitment before entry, using prior data only."""
    need(set(prior) == {"source","id","decision","bars"})
    need(prior["source"] == SOURCE and prior["id"] == SLOT and second(prior["decision"]) == REVIEW)
    need(set(prior["bars"]) == set(v.TICKERS))
    history = {}
    for s in v.TICKERS:
        rows = prior["bars"][s]
        need(len(rows) == 168)
        closes = []
        for i, (t, close) in enumerate(rows):
            need(second(t) == i*H)
            closes.append(float(number(close, TERMS.tick)))
        history[s] = tuple(closes)
    original = v.rank({s:v.features(a) for s,a in history.items()})[0]
    pick = choose(history, original)
    need(pick is not None and pick == original)
    need(not v.size(D(8), prior["bars"][pick][-1][1], TERMS, 10).refused)
    blob = json.dumps(prior, sort_keys=True, default=str).encode()
    return SLOT, pick+"-USDT", hashlib.sha256(blob).hexdigest()


def quote(q, pair, buy, units=None):
    need(set(q) == set("id source pair side stamp received units available price fee complete".split()))
    need((q["id"],q["source"],q["pair"]) == (SLOT,SOURCE,pair) and q["complete"] is True)
    due, side = (ENTRY, "ask") if buy else (EXIT, "bid")
    need(q["side"] == side and second(q["stamp"]) == due <= second(q["received"]) <= due+2)
    ref = number(q["price"], TERMS.tick)
    qty = number(q["units"], TERMS.step)
    need(qty <= number(q["available"], TERMS.step))
    price = v.ticked(ref, TERMS, 10, buy)
    if buy:
        ticket = v.size(D(8), ref, TERMS, 10)
        need(not ticket.refused and ticket.units == qty)
    else:
        need(qty == units and not v.bounds(TERMS, price, qty, False))
    fee = number(q["fee"], TERMS.quote_step)
    need(fee == price * qty * v.FEE)
    return price, qty, price*qty + (fee if buy else -fee)


def check(attempt, commitment, used):
    """Validate once per sealed slot in the supplied set. No persistent storage."""
    debit = None
    try:
        need(type(used) is set and SLOT not in used)
        need(seal(attempt["prior"]) == commitment)
        used.add(SLOT)  # A missing entry or sale cannot be repaired with a later estimate.
        pair = commitment[1]
        price, qty, debit = quote(attempt["buy"], pair, True)
        # A malformed later receipt cannot erase an independently valid buy.
        need(set(attempt) == {"prior","buy","held","sale"})
        held = attempt["held"]
        need((held["id"],held["source"],held["pair"]) == (SLOT,SOURCE,pair))
        need(set(held) == {"id","source","pair","lows"} and len(held["lows"]) == 24)
        for i,(t,low) in enumerate(held["lows"]):
            need(second(t) == ENTRY+i*H and number(low, TERMS.tick) > price*v.STOP)
        _, _, credit = quote(attempt["sale"], pair, False, qty)
        return "fixture only", debit, credit
    except (ValueError, KeyError, IndexError, TypeError, DecimalException, OverflowError):
        return ("unresolved" if debit is not None else "rejected"), debit, None
