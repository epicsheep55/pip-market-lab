"""PIP-392. Offline, anonymous synthetic rehearsal of one PIP-332 witness.

Only the *format* and the coherence of one invented example can succeed. No trust
registry, live intake, retained observation file or milestone writer exists here.
"""
from functools import cache
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
MODE = "synthetic-only"
MODULES = {"calculator", "controls", "fees", "months", "outliers", "progress_bars",
           "regimes", "status"}


@cache
def _source(owner):
    if owner not in MODULES:
        raise ValueError("fixed local modules only")
    script = HERE / owner / "audit.py"
    if script.resolve() != script:
        raise ValueError("relocated module")
    return run_path(str(script))


def _need(truth):
    if not truth:
        raise ValueError("inconsistent synthetic example")


def _alias(n):
    """Encode only a small local ordinal as the prior fixture's 32-byte placeholder."""
    _need(type(n) is int and 1 <= n <= 2048)
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    text = "1" * (32 - (n.bit_length()+7)//8)
    digits = ""
    while n:
        n, digit = divmod(n, 58)
        digits = alphabet[digit] + digits
    return text + digits


def example():
    """The only example source is the existing invented lab fixture and two fake rows."""
    pair, at, packet = _source("calculator")["example"]()
    rows = _source("controls")["example"]()
    summary = _source("fees")["summarize"](packet["terms"])
    body = dict(rows=rows, selected=1, handoff=pair, fee_packet=packet,
                review_at=at, summary=summary)
    return dict(mode=MODE, body=body, independent=_source("status")["example"](body))


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2,
                       sort_keys=True) + "\n").encode("ascii")


def _result(stage):
    result = dict(mode=MODE, complete_hypothesis=stage == "synthetic_complete", reason=stage,
                  verified_trades=0, official_credit=0, live_authority=False, trusted=False)
    _need(_source("progress_bars")["validate"](result) is True)
    return result


def _select(body):
    rows = body["rows"]
    choice = _source("controls")["validate"](rows)
    _need(type(body["selected"]) is int and body["selected"] == choice["i"])
    _need(type(body["review_at"]) is int and body["review_at"] > 0)
    _need(all(0 < row["at_ms"] <= body["review_at"] * 1000 for row in rows))
    # Reject a new label for a known role or an attempt to hide a veto in a row
    # which would otherwise be skipped. Use the original scanner's risk rule.
    seen = set()
    for row in rows:
        for name in (row["asset"], row["pool"]):
            _need(name in seen or name == len(seen) + 1)
            seen.add(name)
        _need(row["asset"] != row["pool"])
        votes = {v["agent"]: v["vote"] for v in row["votes"]}
        _need(row["veto"] is (votes["RUG_GUARD"] != "YES" or votes["MACRO_CHIEF"] != "YES"))
    return choice


def _seconds(ms):
    return ms // 1000 if not ms % 1000 else ms / 1000


@cache
def _profile():
    # Fixed public asset class and token standard from the old synthetic fixture.
    screen = _source("calculator")["example"]()[0]["screen"]
    return screen["quote_mint"], screen["token_program"]


def _identity(row, handoff):
    s = handoff["screen"]
    quote, program = _profile()
    market = dict(mint=_alias(row["asset"]), pool=_alias(row["pool"]), quote_mint=quote,
                  token_program=program, at=_seconds(row["at_ms"]),
                  migration_at=_seconds(row["migration_ms"]))
    _need(row["dex"] == s["dex"] == "pumpswap" and s["profile"] == "screen74")
    _need(s["reference_only"] is True and s["entered"] is False and s["approved"] is False
          and s["event"] == "skip" and s["vetoes"] == [])
    _need(s["migration_verified"] is row["confirmed"]
          and s["migration_coverage"] is row["covered"])
    roster = {v["agent"]: v["vote"] for v in s["votes"]}
    _need(len(roster) == len(s["votes"]) == 12)
    _need(all(roster[v["agent"]] == v["vote"] == "YES" for v in row["votes"]))
    _need(all(s[name] == market[name] for name in ("mint", "pool", "quote_mint", "token_program")))
    _need(s["mint"] == s["migration_mint"] and s["pool"] == s["migration_pool"])
    return market


def _costs(body, verdict):
    _need(verdict["consistent"] is True)
    q = verdict["comparison"]
    x = body["summary"]
    _source("fees")["verify"](body["fee_packet"]["terms"], x)
    for key in ("principal", "sale_minimum", "entry_fee", "exit_fee", "net_minimum", "rent", "debit"):
        _need(q[key] == x[key])
    _need(q["lot"] == body["handoff"]["screen"]["buy"]["minimum_raw"])
    _need(q["after_fees"] == x["net_recovery"] and q["required"] == 475000)
    _need(q["cap_ok"] is x["cap_met"] is True and q["recovery_ok"] is x["recovery_met"] is True)
    _need(q["economic_ok"] is True and verdict["target_pair"] is True and not verdict["reasons"])
    _need(verdict["approval_granted"] is False and verdict["execution_verified"] is False
          and verdict["forward_trades"] == 0)


def check(raw):
    """Return a fixed synthetic result, including a short refusal stage on malformed input."""
    phase = "envelope"
    try:
        packet = _source("regimes")["decode"](raw)
        body = packet["body"]
        handoff, at = body["handoff"], body["review_at"]
        phase = "selection"
        row = _select(body)
        phase = "clocks"
        _source("months")["validate"](row, handoff["screen"], handoff["receipts"], at)
        phase = "identity"
        market = _identity(row, handoff)
        phase = "pricing"
        _source("outliers")["validate"](market, handoff)
        verdict = _source("calculator")["validate"](handoff, at, body["fee_packet"])
        _need(verdict["market_diagnostic"] is True and verdict["measured"] is True)
        phase = "costs"
        _costs(body, verdict)
        phase = "independent"
        _source("status")["validate"](body, packet["independent"])
    except (ValueError, TypeError, LookupError, ArithmeticError, AttributeError, RecursionError):
        return _result(phase)
    return _result("synthetic_complete")
