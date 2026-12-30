"""Historical wallet diagnostics only. A notice has no ballot, token or order ID."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat

from live.provider_notice import exit_refusal, refusal


_TAIL = 16_384
_DAY = 86_400

# Match complete local messages only. Never send log text or identifiers to a
# browser. The older combined check cannot tell us which of its two tests failed.
_BLOCKS = {
    "Entry quote changed pools or predates the ballot evidence": (
        "pool_or_age", "Buy price could not be verified",
        "The pool could not be matched or the price was older than the vote. The log combined both reasons."),
    "Entry quote did not match the approved pool.": (
        "pool", "Pool could not be matched", "The buy price did not identify the same pool the agents checked."),
    "Entry quote was older than the price used for the vote.": (
        "stale", "Buy price was out of date", "The wallet received an older price than the agents used."),
    "Entry route uses an unaudited pool": (
        "pool", "Buy route changed pools", "The route did not use the pool checked by the agents."),
    "Return quote uses an unaudited pool": (
        "pool", "Resale route changed pools", "The resale quote did not use the pool checked by the agents."),
    "Missing independent price or depth": (
        "data", "Market check was incomplete", "Pip could not verify a current price and enough liquidity."),
    "Entry price moved after voting": (
        "price", "Price moved after voting", "The new market price was outside the 3% limit."),
    "Buy route blocked. Estimated impact above 1%.": (
        "impact", "Buy impact exceeded 1%", "The estimated price impact exceeded the buy limit."),
    "Sell route blocked. Estimated impact above 1%.": (
        "impact", "Sale impact exceeded 1%", "The estimated price impact exceeded the sale limit."),
    "Buy blocked. Exit quote failed. Estimated impact above 1%.": (
        "impact", "Resale impact exceeded 1%", "Pip skipped a buy because the immediate resale looked too expensive."),
    "Immediate return route unavailable or too expensive": (
        "route", "Resale check failed", "Pip could not verify an affordable route back to USDC."),
    "Return route would recover less than 95% after network fees": (
        "cost", "Round trip was too costly", "The estimated resale would return less than 95% after network fees."),
    "Rent and fees could immediately trigger the 15% hard stop": (
        "cost", "Setup costs were too high", "Account deposits and fees could trigger the 15% stop immediately."),
    "Return route requires unbudgeted wrapped SOL account rent": (
        "cost", "Resale needed another account", "The planned cost did not cover a wrapped SOL account deposit."),
    "No room for the minimum ticket and network costs": (
        "cost", "Minimum buy exceeded the limit", "The smallest buy plus setup and network costs would not fit."),
    "Entry and fees exceed size limits": (
        "cost", "Buy exceeded the spending limit", "The purchase and its costs exceeded the allowed amount."),
    "Account cost exceeded the verified estimate": (
        "cost", "Setup cost increased", "A token account would have cost more to create than the reserved amount."),
    "Quote expired": (
        "stale", "Quote expired", "The price was too old to use for this check."),
    "Stale market response": (
        "stale", "Market data expired", "The provider response was too old to use."),
    "Buy blocked. The exit quote expired.": (
        "stale", "Resale quote expired", "Pip could not verify a current resale price before buying."),
    "Buy blocked. The exit quote could not be verified.": (
        "route", "Resale check failed", "Pip could not verify the resale quote before buying."),
    "Market provider refused this request": (
        "provider", "Provider declined a request", "The earlier log did not identify the data provider."),
    "Market provider unavailable or response malformed": (
        "provider", "Market data was unavailable", "Pip could not verify the provider response."),
    "Buy blocked. The provider refused the exit quote.": (
        "provider", "Resale price was unavailable", "The provider declined a resale quote request."),
}

# The scanner remains independent of the signing application. Only exact,
# predefined pre-submission messages are eligible for this read-only view.
_BUY_CHECKS = {
    "provider": (
        "Solana provider unavailable", "Solana read failed verification",
        "Solana provider limited requests", "Solana provider is behind the required update",
        "Solana provider reported an unhealthy node", "Solana provider rejected the request",
        "Solana read timed out", "Solana could not confirm the transaction details",
        "Transaction check timed out", "The check timed out", "The data connection failed",
    ),
    "stale": (
        "Solana data expired", "SOL balance is out of date", "Balance updates are out of sync",
        "Token and wallet data are out of sync", "The transaction is invalid or nearly expired",
    ),
    "cost": (
        "Too little SOL would remain for fees", "Network fee estimates disagree",
        "The account deposit changed",
    ),
    "route": (
        "The unsigned trial swap failed", "The transaction is too large",
        "The trial swap would move unexpected SOL", "The trial swap returned unexpected token amounts",
        "A required token account is missing", "A token account disappeared",
        "Pool details could not be verified", "Pool accounts did not match",
        "A required address list is inactive or unavailable", "The route needs unsupported token permissions",
        "The unsigned swap could not be verified",
    ),
    "data": (
        "Token settings could not be verified", "Solana data could not be verified",
        "The SOL balance changed", "A token balance changed", "Token settings changed",
        "The check could not be completed",
    ),
}
for _group, _details in _BUY_CHECKS.items():
    for _detail in _details:
        _BLOCKS["Buy skipped. " + _detail + "."] = (
            _group, _detail, "Pip stopped this buy during the final checks.")

for _prefix, _side in (("Buy route blocked. ", "Buy"), ("Sell route blocked. ", "Sale"),
                       ("Buy blocked. Exit quote failed. ", "Resale")):
    for _issue in ("Unsupported venue or route version.", "Unsupported venue.", "Unsupported route format.",
                   "Unsupported shared Token-2022 route.", "Unsupported Token-2022 swap format.",
                   "Unsupported split Token-2022 route.", "Unsupported or inconsistent route.",
                   "The route failed account checks.", "The route amounts did not match."):
        _BLOCKS[_prefix + _issue] = (
            "route", _side + " route failed checks", "The proposed swap did not meet the supported route rules.")
    _BLOCKS[_prefix + "Invalid price impact estimate."] = (
        "data", _side + " impact was unknown", "Pip could not verify the estimated price impact.")
for _subject, _side in (("Buy quote", "Buy"), ("Sell quote", "Sale"), ("Buy blocked. Exit quote", "Resale")):
    _BLOCKS[_subject + " outside the 3% limit for the market quote."] = (
        "price", _side + " quote missed the 3% limit", "The quoted price differed too much from the market price.")
for _service in ("Jupiter", "Kraken"):
    for _code in (400, 401, 403, 404, 408, 422, 429, 451, 500, 502, 503, 504, None):
        _notice = refusal(_service, _code)
        _reason = _service + (" limited requests" if _code == 429 else
                              " was unavailable" if _code in (408, 500, 502, 503, 504) else
                              " declined a request")
        _BLOCKS[_notice] = ("provider", _reason, "A required market check could not be completed.")
        if _service == "Jupiter":
            _BLOCKS["Buy blocked. " + exit_refusal(_notice)] = (
                "provider", _reason, "Pip could not get the immediate resale price before a buy.")

# Only these informational transitions can sit above a past block. In
# particular, submissions, receipt checks, confirmations and unknown notices
# invalidate it. A malformed last line could also conceal a newer transaction.
_PASSIVE = {
    "Market strategy enabled. Monitoring positions and 12 votes.",
    "Automatic swaps enabled. Monitoring positions and votes.",
    "Wallet verified. Automatic swaps are off.",
    "Gas reserve updated. Swaps remain off.",
}


def _unique(items):
    row = dict(items)
    if len(items) != len(row):
        raise ValueError("ambiguous notice")
    return row


def _tail(path: Path) -> bytes:
    # No retry, lock or full journal scan on the status request path.
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        return b""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        current = os.fstat(fd)
        if not os.path.samestat(info, current):
            return b""
        start = max(0, current.st_size - _TAIL)
        os.lseek(fd, start, os.SEEK_SET)
        raw = os.read(fd, _TAIL)
        if (len(raw) != current.st_size - start or not raw.endswith(b"\n")
                or os.fstat(fd).st_size != current.st_size):
            return b""
        return raw.partition(b"\n")[2] if start else raw
    finally:
        os.close(fd)


def last_block(state: Path, now: float) -> dict | None:
    """Return a fixed description, never a status, a trade or a link to a vote."""
    try:
        raw = _tail(state / "execution.jsonl")
        upper = now
        for line in reversed(raw.splitlines()):
            if not line or len(line) > 1024:
                return None
            row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
            if not isinstance(row, dict):
                return None
            at, msg = row.get("at"), row.get("message")
            if (type(at) not in (int, float) or not 0 < at <= upper or now-at >= _DAY
                    or type(msg) is not str or row.get("pending") is not False
                    or type(row.get("armed")) is not bool):
                return None
            upper = at
            if msg in _PASSIVE or (msg.startswith("Session closed. ")
                                  and msg.endswith(" No further swaps will be submitted.")):
                continue
            block = _BLOCKS.get(msg)
            if not block or row["armed"]:
                return None
            category, title, detail = block
            return dict(at=at, category=category, title=title, detail=detail)
    except (OSError, ValueError, OverflowError, RecursionError):
        pass
    return None


def linked_blocks(state: Path, now: float) -> dict:
    """Index only known pre-submission refusals with explicit ballot references.

    Older logs have no reference. Never pair a wallet message with a token by
    proximity in time. Multiple notices for one reference are ambiguous.
    """
    output = {}
    try:
        raw = _tail(state / "execution.jsonl")
    except OSError:
        return output
    for line in raw.splitlines():
        if not line or len(line) > 1024 or b"blocked_ballot" not in line:
            continue
        try:
            row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
        except (ValueError, OverflowError, RecursionError):
            continue
        if not isinstance(row, dict):
            continue
        stamp, cycle = row.get("blocked_ballot"), row.get("blocked_cycle")
        if (type(stamp) is not str or len(stamp) != 64 or type(cycle) is not int or cycle < 1):
            continue
        key = (stamp, cycle)
        at, msg = row.get("at"), row.get("message")
        if (key in output or type(at) not in (int, float) or not now - _DAY < at <= now
                or row.get("pending") is not False or row.get("armed") is not False
                or type(msg) is not str or msg.startswith(("Sell ", "Sale "))
                or msg not in _BLOCKS):
            output[key] = None
            continue
        category, title, detail = _BLOCKS[msg]
        output[key] = dict(at=at, category=category, title=title, detail=detail)
    return output
