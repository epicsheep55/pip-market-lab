"""PIP-83. Which two optional votes can suffice, and which timestamps can still veto?"""
from __future__ import annotations
import asyncio
from dataclasses import replace
from itertools import combinations
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bindings import ARCHIVE, check_archive, pin, setup
import scenarios as s
from lab import require, T

OPTIONS = {"W":"WHALE_TRACKER", "V":"VOLUME_ANALYST", "P":"X_SENTIMENT", "D":"TG_SCANNER"}


async def challenge():
    q, archived = setup()
    required = q.strength.REQUIRED
    require(set(q.roster.VOTERS) - required == set(OPTIONS.values()) and len(required) == 8,
            "market voter set changed")
    original_dex = q.feeds._deepest_quotes
    original_ballot = q.engine.evaluate
    current = []
    async def capture(c, book, now, *, market):
        if now == T:
            current.append((c, book, market))
        return await original_ballot(c, book, now, market=market)
    q.engine.evaluate = capture
    optional = {}
    for n in range(5):
        for subset in combinations(OPTIONS, n):
            def observe(rows, mints, at):
                first = rows[0]
                if "V" not in subset and at == T - 924:
                    del first["volume"]["m5"]
                if "P" not in subset and at == T - 324:
                    first["priceUsd"] = "0.0098"
                if "D" not in subset and at == T - 624:
                    first["liquidity"]["usd"] = 130000
                return original_dex(rows, mints, at)
            q.feeds._deepest_quotes = observe
            r = await s.trial(q, "complete" if "W" in subset else "small")
            expected_no = {OPTIONS[k] for k in OPTIONS if k not in subset}
            require(not r["veto"] and set(r["no"]) == expected_no and r["yes"] == 8 + n
                    and r["approved"] == (n >= 2), "incorrect quorum for " + "".join(subset))
            require(r["quoted_units"] == (800_000 if "W" in subset else 600_000) and r["full"],
                    "inconsistent amount")
            optional["".join(subset) or "none"] = {k:r[k] for k in ("yes","approved","quoted_units")}
    require(len(current) == 16 and r == archived["cases"]["complete"], "fixture drift")
    c, book, h = current[-1]
    require(c.social_at is None and c.dev_at is None and c.x_at is None and c.tg_at is None,
            "unexpected alternate evidence")

    async def vary(**fields):
        token = replace(c, **fields)
        old = h.previous
        # Shift prior price marks in parallel to retain exactly five-minute gaps.
        if "observed_at" in fields:
            shift = token.observed_at - c.observed_at
            old = tuple(replace(x, observed_at=x.observed_at+shift) for x in old)
        if "audit_at" in fields:
            shift = token.audit_at - c.audit_at
            old = tuple(replace(x, audit_at=x.audit_at+shift) for x in old)
        ht = replace(h, current=q.strength.point(token, h.current.cycle, h.current.at), previous=old)
        return await vote(token, ht)

    async def vote(token, ht):
        d, _ = await original_ballot(token, book, T, market=ht)
        require(not d.faults, "worker fault")
        return dict(yes=d.yes, veto=list(d.vetoes), approved=d.approved,
                    no=[v["agent"] for v in d.votes if v["vote"] != "YES"])

    def clocks(name, age):
        if name == "quote_at":
            return dict(quote_at=T-age, exit_quote_at=T-age+3)
        if name == "pair_span":
            return dict(quote_at=T-20, exit_quote_at=T-20+age)
        return {name:T-age}

    boundaries = {}
    for name, cutoff in (("observed_at",90),("audit_at",120),("sale_at",120),("macro_at",600),
                         ("migration_at",90),("quote_at",60),("pair_span",12),("decision",30)):
        def changes(age):
            if name == "decision":
                # Earlier decision time needs the current observation and audit to predate it.
                new = replace(c, observed_at=T-44, audit_at=T-40, flow_at=T-44, sale_at=T-44,
                              macro_at=T-46, migration_at=T-60, quote_at=T-36, exit_quote_at=T-33)
                older = tuple(replace(x, observed_at=x.observed_at-20, audit_at=x.audit_at-20)
                              for x in h.previous)
                return vote(new, replace(h, current=q.strength.point(new,h.current.cycle,T-age),
                                        previous=older))
            return vary(**clocks(name, age))
        exact, expired = await changes(cutoff), await changes(cutoff+1)
        require(exact["approved"] and exact["yes"] == 12 and not expired["approved"],
                "unexpected cutoff " + name)
        boundaries[name] = dict(limit=cutoff, at_boundary=exact, one_second_beyond=expired)
    only = await vary(migration_verified=None, migration_source="", migration_at=None,
                      migration_pool="", migration_mint="", migration_status="unknown")
    require(only == dict(yes=11, veto=[], approved=False, no=["MIGRATION"]), "mandatory test")
    # A missing independent seller at voting can never be repaired by fresh buys.
    missing = await vary(sale_at=None, seller_wallets=0)
    require(missing["yes"] == 11 and missing["veto"] == ["RUG_GUARD"] and not missing["approved"],
            "lost sale veto")
    require(not s.lab.ATTEMPTS, "non-fixture interaction")
    for name in s.lab.PINS:
        s.lab.read(name)
    check_archive()
    return dict(baseline=ARCHIVE, code={p:pin(HERE/p) for p in ("quorum.py","bindings.py")},
                combinations=optional, optional_letters=OPTIONS, required=sorted(required),
                veto=sorted(q.model.VETOES), ballot_clock_seconds=boundaries,
                vote_only_holding_quote_constant={"unknown_migration":only, "missing_seller":missing},
                external_calls=0)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(challenge()), sort_keys=True, indent=2))
