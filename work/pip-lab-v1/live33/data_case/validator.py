"""Synthetic decisions.jsonl projection. No I/O. Returns aggregate counters only."""
from decimal import Decimal as D
from hashlib import sha256
import json
import re

ROSTER = frozenset(("WHALE_TRACKER","DEV_WATCHER","RUG_GUARD","X_SENTIMENT",
                    "VOLUME_ANALYST","LIQUIDITY_WARDEN","TG_SCANNER","MIGRATION",
                    "POSITION_SIZER","SNIPER_EXEC","EXIT_MANAGER","MACRO_CHIEF"))
TOP = set(("cycle at mode source event mint symbol evidence evidence_hash votes yes vetoes faults "
           "approved entered reference_only quote_coverage migration_coverage amount plan").split())
EVIDENCE = set(("mint symbol pair source observed_at dex_id migration_verified migration_at "
                "migration_pool migration_mint migration_source contract_safe audit_at macro_at "
                "quote_full quote_status quote_pool quote_mint_in_scope entry_quote_raw "
                "tokens_quote_raw return_quote_raw quote_at exit_quote_at impact_pct quote_usdc_price").split())


def _need(ok):
    if not ok:
        raise ValueError("unlinked")


def _unique(items):
    out = dict(items)
    _need(len(out) == len(items))
    return out


def _invalid(_):
    raise ValueError("nonfinite")


def _pin(record):
    serial = json.dumps(record, sort_keys=True, separators=(",",":"), allow_nan=False)
    return sha256(serial.encode("utf-8")).hexdigest()


def _units(x):
    _need(type(x) is int and 0 < x < 2**64)
    return x


def _number(x):
    _need(type(x) in (int, float, D))
    n = D(str(x))
    _need(n.is_finite() and len(n.as_tuple().digits) <= 28 and -24 <= n.as_tuple().exponent <= 12)
    return n


def _time(x):
    n = _number(x)
    _need(0 < n <= 253402300799)
    return n


def _recent(x, now, ttl):
    n = _time(x)
    _need(now-ttl <= n <= now)
    return n


def _risk(row):
    _need(type(row["votes"]) is list and len(row["votes"]) == len(ROSTER))
    votes = {}
    for v in row["votes"]:
        _need(type(v) is dict and set(v) == {"agent","vote","confidence","reason"})
        _need(type(v["confidence"]) is int and 0 <= v["confidence"] <= 100
              and type(v["reason"]) is str and v["reason"] == "fictional")
        name, value = v["agent"], v["vote"]
        _need(name in ROSTER and name not in votes and value in ("YES","NO"))
        votes[name] = value
    _need(all(votes[k] == "YES" for k in ("MIGRATION","RUG_GUARD","MACRO_CHIEF")))
    _need(row["vetoes"] == [] and row["faults"] == [] and type(row["approved"]) is bool)
    yes = sum(v == "YES" for v in votes.values())
    _need(type(row["yes"]) is int and row["yes"] == yes)
    _need((row["event"] == "approval" and row["approved"] and yes >= 10)
          or (row["event"] == "skip" and not row["approved"]))


def _match(line, target, as_of):
    # Check decimals without any float conversion before using the archive's
    # original sorted-key JSON fingerprint convention.
    row = json.loads(line, object_pairs_hook=_unique, parse_float=D, parse_constant=_invalid)
    _need(type(row) is dict and set(row) == TOP and type(row["evidence"]) is dict)
    e = row["evidence"]
    _need(set(e) == EVIDENCE and type(row["plan"]) is dict and set(row["plan"]) == {"amount"})
    # Reject contradictory fields on other rows too, including aliases
    # present only in a migration record or swapped across identity roles.
    references = (row["mint"], e["mint"], e["pair"], e["quote_mint_in_scope"],
                  e["quote_pool"], e["migration_mint"], e["migration_pool"])
    if target["mint"] not in references and target["pair"] not in references:
        return None
    _need(_units(row["cycle"]) == target["cycle"])
    _need(row["mode"] == row["source"] == e["source"] == "live")
    _need(row["reference_only"] is False and row["entered"] is False)
    _need(row["mint"] == e["mint"] == e["migration_mint"] ==
          e["quote_mint_in_scope"] == target["mint"])
    _need(row["symbol"] == e["symbol"] and e["dex_id"] == "pumpswap")
    _need(e["pair"] == e["migration_pool"] == e["quote_pool"] == target["pair"])
    _need(e["migration_verified"] is row["migration_coverage"] is True)
    _need(e["migration_source"] == "fictional")
    _need(e["contract_safe"] is True)
    at = _recent(row["at"], as_of, 60)
    _need(at == _time(target["at"]))
    for key, ttl in (("observed_at",120), ("migration_at",90), ("audit_at",600), ("macro_at",600)):
        _recent(e[key], at, ttl)
    _risk(row)
    _need(row["quote_coverage"] is e["quote_full"] is True and e["quote_status"] == "verified")
    q, z = _recent(e["quote_at"], at, 60), _recent(e["exit_quote_at"], at, 60)
    _need(q == _time(target["quote_at"]) and z == _time(target["exit_quote_at"]))
    _need(q <= z <= q + 12 and as_of <= q + 60 and as_of <= z + 60)
    _need(_units(e["entry_quote_raw"]) == target["amount_raw"] == 500000)
    _need(_number(row["amount"]) == _number(row["plan"]["amount"]) == D("0.500000"))
    _units(e["tokens_quote_raw"])
    _units(e["return_quote_raw"])
    _need(0 <= _number(e["impact_pct"]) <= 1)
    if e.get("quote_usdc_price") is not None:
        _need(D(".995") <= _number(e["quote_usdc_price"]) <= D("1.005"))
    canonical = json.loads(line, object_pairs_hook=_unique, parse_constant=_invalid)
    _need(_pin(canonical["evidence"]) == row["evidence_hash"])
    _need(_pin(canonical) == target["decision_sha256"])
    return row["approved"]


def summarize(lines, target, as_of):
    """For one fictional target and review time, accept only a unique linked row.

    A separate holder must supply the expected decision commitment. No identity,
    vote, quote, reason or digest is returned, even on input failure.
    """
    result = {"linked":0, "approved_in_linked_row":0, "provider_pairs_verified":0,
              "fresh_sales":0, "live_authority":False}
    try:
        _need(type(target) is dict and target["synthetic"] is True and target["asset"] == "USDC")
        _need(_units(target["amount_raw"]) == 500000 and _units(target["cycle"]) > 0)
        _need(re.fullmatch("fixture-[A-Z]",target["mint"]) and
              re.fullmatch("pool-[A-Z]",target["pair"]) and target["mint"] != target["pair"])
        _need(re.fullmatch("[0-9a-f]{64}",target["decision_sha256"]))
        now = _time(as_of)
        selected = None
        for i, line in enumerate(lines):
            _need(i < 4096 and type(line) is str and 1 <= len(line) <= 65536)
            state = _match(line, target, now)
            if state is not None:
                _need(selected is None)
                selected = state
        if selected is not None:
            result.update(linked=1, approved_in_linked_row=int(selected))
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
        pass
    return result
