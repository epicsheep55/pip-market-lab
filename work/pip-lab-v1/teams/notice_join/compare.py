"""Offline match of one already-validated, unique public approval. No I/O or app imports."""
from fractions import Fraction
from hashlib import sha256
from json import dumps
from math import isfinite

_MARKET = 'strength-pool-v1'
_SOL = 'Buy skipped. The trial swap would move unexpected SOL.'
_OLD = 'Entry quote was older than the price used for the vote.'


def _number(v):
    return type(v) is int or (type(v) is float and isfinite(v))


def _digest(v):
    return type(v) is str and len(v) == 64 and all(x in '0123456789abcdef' for x in v)


def classify(decision, notices):
    """Identify an explicit refusal within the supplied scope. No inference of execution."""
    if type(decision) is not dict or type(notices) is not list:
        return 'unresolved'
    cycle = decision.get('cycle')
    if type(cycle) is not int or cycle < 1:
        return 'unresolved'
    if type(decision.get('roster')) is not str or decision['roster'] != _MARKET:
        return 'unresolved'
    evidence = decision.get('evidence_hash')
    market = decision.get('market_hash')
    votes = decision.get('votes')
    if not (_digest(evidence) and _digest(market) and type(votes) is list):
        return 'unresolved'
    try:
        payload = dumps([_MARKET, evidence, market, votes], ensure_ascii=True,
                        allow_nan=False, sort_keys=True, separators=(',', ':'))
    except (TypeError, ValueError, OverflowError, RecursionError):
        return 'unresolved'
    expected = sha256(payload.encode('utf-8')).hexdigest()

    found = None
    for row in notices:
        if type(row) is not dict:
            continue
        key, n = row.get('blocked_ballot'), row.get('blocked_cycle')
        if type(n) is not int or n != cycle or type(key) is not str or key != expected:
            continue
        # Count all exact references before inspecting their time, flags or reason.
        if found is not None:
            return 'ambiguous'
        found = row
    if found is None:
        return 'absent'
    start, stop = decision.get('at'), found.get('at')
    if not (_number(start) and _number(stop) and 0 <= Fraction(stop) - Fraction(start) <= 60):
        return 'unresolved'
    if found.get('armed') is not False or found.get('pending') is not False:
        return 'unresolved'
    msg = found.get('message')
    if type(msg) is str:
        if msg == _SOL:
            return 'sol'
        if msg == _OLD:
            return 'old'
    return 'unresolved'
