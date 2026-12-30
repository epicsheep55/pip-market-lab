"""PIP-83 version 5 challenge preserved for independent comparison with a subsequent isolated revision."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scenarios as s
from lab import T, require

ARCHIVE = "db0d91a394001b16d7ebb62dafd616b9cb6a0060635bc9a0d6694104eb56acc3"
POSITIVE = ("canonical", "reversed", "unrelated_market", "other_asset_elsewhere", "extended", "locked_99")
NEGATIVE = ("wrong_quote", "reversed_wrong", "missing_quote", "null_quote", "invalid_quote",
            "quote_is_base", "case_mismatch", "duplicate", "duplicate_other_quote",
            "duplicate_other_base", "duplicate_no_assets", "only_foreign", "no_lock_amount",
            "unconfirmed_full_lock", "below_threshold")


def pin(path):
    return sha256(path.read_bytes()).hexdigest()


def check_archive():
    require(pin(HERE/"Original.json") == ARCHIVE, "original receipt changed")
    old = json.loads((HERE/"Original.json").read_bytes())
    for name, digest in old["code"].items():
        require(pin(HERE/name) == digest, "original harness changed")
    return old


def setup(candidate=None, feed_pin=None, extras=""):
    old = check_archive()
    hashes = old["source"].copy()
    if candidate is not None:
        require(feed_pin and candidate.is_absolute() and candidate.resolve() == candidate
                and candidate.is_relative_to(HERE.parents[1]) and candidate.name == "scratch",
                "only a separately pinned research copy")
        hashes["data/feeds.py"] = feed_pin
        s.lab.BASE = candidate
    for name, expected in hashes.items():
        require(sha256(s.lab.read(name)).hexdigest() == expected, "source mismatch " + name)
    if extras:
        original = s.lab.compile_part
        def with_helpers(name, selected="", **env):
            return original(name, selected + (" " + extras if name == "data.feeds" else ""), **env)
        s.lab.compile_part = with_helpers
    q = s.lab.load()
    require(s.lab.PINS == hashes, "unexpected source inventory")
    q.mint = s.opaque(21)
    q.engine = q.vote.VotingEngine()
    return q, old


def change(q, c, report, problem):
    markets = report["markets"]
    require(len(markets) == 1 and c.quote_mint == q.tok.USDC, "direct pair")
    row = markets[0]
    require((row["pubkey"],row["mintA"],row["mintB"]) == (c.pair,c.mint,c.quote_mint), "initial pair")
    if problem in ("reversed", "reversed_wrong"):
        row["mintA"], row["mintB"] = row["mintB"], row["mintA"]
    if problem == "wrong_quote":
        row["mintB"] = q.tok.WSOL
    elif problem == "reversed_wrong":
        row["mintA"] = q.tok.WSOL
    elif problem == "missing_quote":
        del row["mintB"]
    elif problem == "null_quote":
        row["mintB"] = None
    elif problem == "invalid_quote":
        row["mintB"] = [c.quote_mint]
    elif problem == "quote_is_base":
        row["mintB"] = c.mint
    elif problem == "case_mismatch":
        row["mintB"] = c.quote_mint.swapcase()
    elif problem == "duplicate":
        markets.append(row.copy())
    elif problem == "duplicate_other_quote":
        markets.append(dict(row, mintB=q.tok.WSOL))
    elif problem == "duplicate_other_base":
        markets.append(dict(row, mintA=s.opaque(182)))
    elif problem == "duplicate_no_assets":
        markets.append(dict(pubkey=c.pair))
    elif problem == "only_foreign":
        row["pubkey"] = s.opaque(180)
    elif problem == "unrelated_market":
        markets.insert(0, dict(row, pubkey=s.opaque(181)))
    elif problem == "other_asset_elsewhere":
        markets.insert(0, dict(row, pubkey=s.opaque(182), mintB=q.tok.WSOL))
    elif problem == "no_lock_amount":
        del row["lp"]["lpLockedUSD"]
    elif problem == "unconfirmed_full_lock":
        del row["lp"]["lpUnlocked"]
    elif problem in ("below_threshold", "locked_99"):
        row["lp"].update(lpUnlocked=100, lpLockedPct=98.99 if problem == "below_threshold" else 99)
    else:
        require(problem in ("canonical","extended","reversed"), "unknown intervention")


async def compare(*, candidate=None, feed_pin=None, extras=""):
    q, old = setup(candidate, feed_pin, extras)
    real = q.feeds._audit
    results, unsafe = {}, []
    for case in POSITIVE + NEGATIVE:
        locked = []
        def audit(c, report, at):
            if at == T - 20:
                change(q, c, report, case)
            value = real(c, report, at)
            if at == T - 20:
                locked.append(value.lp_locked_pct)
            return value
        q.feeds._audit = audit
        row = await s.trial(q, "extended" if case == "extended" else "complete")
        require(len(locked) == 1 and row["approved_migration"] is True, "changed base evidence")
        if case in POSITIVE:
            require(row == old["cases"]["complete"], "lost support for "+case)
        elif row["approved"]:
            unsafe.append(case)
        else:
            require(row["quote_legs"] == 0 and not row["full"] and row["yes"] == 7
                    and row["veto"] == ["RUG_GUARD", "MACRO_CHIEF"], "incomplete rejection "+case)
        results[case] = dict(locked=locked[0], yes=row["yes"], qualified=row["approved"],
                             veto=row["veto"], quote_legs=row["quote_legs"])
    require(not s.lab.ATTEMPTS, "non-fixture interaction")
    for name in s.lab.PINS:
        s.lab.read(name)
    check_archive()
    return dict(earlier=ARCHIVE, source=s.lab.PINS["data/feeds.py"], checker=pin(Path(__file__)),
                source_count=len(s.lab.PINS), cases=results, surviving_conflicts=unsafe,
                supported=len(POSITIVE), rejected=len(NEGATIVE)-len(unsafe), external_calls=0)


if __name__ == "__main__":
    require(len(sys.argv) == 1, "the direct runner checks only the preserved v5 source")
    result = asyncio.run(compare())
    print(json.dumps(result, sort_keys=True, indent=2))
