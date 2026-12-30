"""Reprice only new daily appointments with the earlier independent rational calculator."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import runpy


BASE = Path(__file__).resolve().parents[3]
CALCULATOR = BASE / "ideas/round25/critic/check.py"
PIN = "32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892"


def _library():
    if sha256(CALCULATOR.read_bytes()).hexdigest() != PIN:
        raise ValueError("independent calculator changed")
    return runpy.run_path(str(CALCULATOR))


def _verify(row, d, tape, rule, lib):
    fee = F(int(row["micro"]), 10**6)
    quote, gate = lib["quote"], lib["gate"]
    cap = lib["MAX"]
    if gate(rule, quote(tape, d - 1)[3], cap, fee) is None:
        status, sale = "close", None
    else:
        lot = gate(rule, quote(tape, d + 1)[0], cap, fee)
        if lot is None:
            status, sale = "open", None
        else:
            status = "ok"
            sale, _ = lib["liquidate"](rule, tape, d + 1, d + 25, lot, fee)
    if row["status"] != status:
        raise ValueError(f"{row['decision']} expected status {status}")
    if sale is None:
        return False
    for field in ("entry", "exit", "reason", "units", "buy", "sell", "debit", "credit", "net", "gross"):
        value = row[field] if field in ("entry", "exit", "reason") else F(row[field])
        if value != sale[field]:
            raise ValueError(f"{row['feed']} {row['decision']} {row['micro']} {field} mismatch")
    return sale["reason"] == "stop"


def analyze(opportunities):
    fresh = [row for row in opportunities if row["origin"] == "new"]
    result = dict(checked=0, ok=0, close=0, open=0, stops=0, feeds={})
    if not fresh:
        return result
    lib = _library()
    rules = {s: {k: F(v) for k, v in spec.items()} for s, spec in
             lib["sealed"]("teams/quantity_hold/Rules.json").items()}
    pick_pin = lib["sealed"]("progress50/source/Choices.json")["files"]["Picks.csv"]
    picks = {r["decision"]: r for r in lib["table"](BASE / "source/Picks.csv", pick_pin)}
    grouped, seen = defaultdict(list), set()
    for row in fresh:
        feed, fee, stamp, token = (row[k] for k in ("feed", "micro", "decision", "symbol"))
        key = feed, fee, stamp
        d = lib["hour"](stamp)
        if (key in seen or feed not in lib["FEEDS"] or fee not in ("0", "200")
                or token not in rules or picks[stamp][feed] != token or stamp != lib["iso"](d)
                or d < lib["START"]["full"] or d % 6 or d + 25 >= lib["END"]):
            raise ValueError(f"duplicate or ineligible new appointment {key}")
        seen.add(key)
        grouped[feed, token].append((row, d))
    for feed in sorted({r["feed"] for r in fresh}):
        counts = Counter()
        for token, raw in lib["prices"](feed):
            appointments = grouped.pop((feed, token), [])
            if not appointments:
                continue
            tape = lib["Market"](raw)
            for row, d in appointments:
                result["stops"] += _verify(row, d, tape, rules[token], lib)
                counts[row["status"]] += 1
                result[row["status"]] += 1
                result["checked"] += 1
            del tape
        result["feeds"][feed] = dict(sorted(counts.items()))
    if grouped or result["checked"] != len(fresh):
        raise ValueError("incomplete independent price coverage")
    return result
