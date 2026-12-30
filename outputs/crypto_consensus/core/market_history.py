"""Rebuild one hour of market inputs. Signing reads its own local journal.
The durable warning set is mint-wide and can only grow. Only the scanner writes it.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from agents.common import fresh, number
from agents.strength import History, MARKET, ORIGINAL, identity, point, warning
from core.models import Candidate
from core.storage import fingerprint, read, write
from core.voting_engine import tally

INDEX = "market-warnings.json"
SPAN = 3600


def required(ok):
    if not ok:
        raise ValueError("Unverified pool history")


def digest(history):
    return fingerprint({"version": MARKET, "history": asdict(history)})


def open_index(state):
    data = read(state / INDEX)
    required(set(data) == {"mints", "version", "check"} and data["version"] == MARKET)
    names = data["mints"]
    required(isinstance(names, list) and all(isinstance(s, str) and 1 <= len(s) <= 64 for s in names)
             and names == sorted(set(names)) and data["check"] == fingerprint([MARKET, names]))
    return set(names)


def save_index(state, names):
    names = sorted(names)
    write(state / INDEX, dict(version=MARKET, mints=names, check=fingerprint([MARKET, names])))
    required(open_index(state) == set(names))


def journal(state, cutoff=None):
    """Newest first. Stop at the first older closed decision during rolling reads."""
    stamp = None
    for suffix in ("", ".1", ".2", ".3"):
        path = state / ("decisions" + suffix + ".jsonl")
        if not path.exists():
            continue
        required(path.resolve() == path.absolute() and path.stat().st_size <= 9 * 1024 * 1024)
        raw = path.read_bytes()
        required(not raw or raw.endswith(b"\n"))
        for line in reversed(raw.splitlines()):
            row = json.loads(line)
            if row.get("event") in ("error", "breaker"):
                continue
            if row.get("source") != "live":
                continue
            when = row["at"]
            required(number(when, 1) and (stamp is None or stamp >= when))
            stamp = when
            if cutoff is not None and when < cutoff - SPAN:
                return
            yield row


def evidence(row):
    e = row["evidence"]
    required(isinstance(e, dict) and fingerprint(e) == row["evidence_hash"]
             and type(row["cycle"]) is int and row["cycle"] > 0
             and e["source"] == "live" and e["mint"] == row["mint"]
             and e["symbol"] == row["symbol"] and e["price"] == row["price"])
    return Candidate(**e)


def record_warnings(state: Path, tokens=(), *, initialize=False, known=()):
    """Only provision an index before the first new-mode review. Never reset a missing one."""
    path = state / INDEX
    exists = path.exists()
    names = open_index(state) if exists else set()
    before = names.copy()
    if initialize or not exists:
        for row in journal(state):
            required(exists or row.get("roster") != MARKET)
            c = evidence(row)
            if warning(c):
                names.add(c.mint)
    names.update(known)
    for c in tokens:
        if c.source == "live" and warning(c):
            names.add(c.mint)
    if not exists or before != names:
        save_index(state, names)
    return names


def unavailable(c, cycle, at):
    return History(point(c, cycle, at), (), False, False)


def histories(state, tokens, cycle, at, *, receipt=None):
    """For admission require the exact current review too. Never use it as a past point."""
    required(type(cycle) is int and cycle > 0 and number(at, 1))
    flagged = open_index(state)
    by = {c.mint: c for c in tokens}
    required(len(by) == len(tokens) and all(c.source == "live" for c in tokens))
    earlier = {m: [] for m in by}
    seen = set()
    current = []
    for row in journal(state, at):
        mint = row["mint"]
        if mint not in by:
            continue
        c = evidence(row)
        key = (mint, row["cycle"])
        required(key not in seen)
        seen.add(key)
        if warning(c):
            flagged.add(mint)
        if row["cycle"] == cycle:
            required(receipt is not None and at <= row["at"])
            current.append(row)
            continue
        required(row["cycle"] < cycle and row["at"] < at)
        if (row.get("reference_only") is not False or row.get("faults") != []
                or identity(c) != identity(by[mint]) or row.get("roster") not in (MARKET, ORIGINAL)):
            continue
        decision = tally(row["votes"])
        required(not decision.faults and row["yes"] == decision.yes
                 and tuple(row["vetoes"]) == decision.vetoes)
        earlier[mint].append(point(c, row["cycle"], row["at"]))
    if receipt is not None:
        required(len(tokens) == len(current) == 1)
        keys = ("mint", "cycle", "at", "votes", "approved", "yes", "faults", "vetoes", "action",
                "source", "entered", "roster", "market_at", "market_hash", "evidence_hash", "amount",
                "reference_only")
        required(fingerprint([current[0][k] for k in keys]) == fingerprint([receipt[k] for k in keys]))
    return {m: History(point(c, cycle, at), tuple(reversed(earlier[m])),
                       m in flagged or warning(c), True) for m, c in by.items()}


def verify_history(state, c, scan, now):
    at = scan["market_at"]
    required(scan["roster"] == MARKET and scan["reference_only"] is False
             and fresh(at, scan["at"], 30) and fresh(at, now, 30))
    result = histories(state, [c], scan["cycle"], at, receipt=scan)[c.mint]
    required(result.verified and not result.flagged and digest(result) == scan["market_hash"])
    return result
