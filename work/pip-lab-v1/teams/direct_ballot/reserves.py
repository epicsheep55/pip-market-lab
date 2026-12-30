"""Check a second kind of contradiction in synthetic audited PumpSwap reserve identities."""
from __future__ import annotations
import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lab import T, require
import scenarios as s
import bindings as b
import trial85 as trial

PROBLEMS = ("same_address","base_is_mint","base_is_quote","base_is_pool","quote_is_mint",
            "quote_is_quote","quote_is_pool","bad_base","bad_quote","base_other_address",
            "quote_other_address","counter_owner","capitalized_mismatch")
CONTROLS = ("agrees","wrong_nested_mint","wrong_counter_mint","base_owner")


async def check(folder=trial.FOLDER, manifest=trial.MANIFEST, feed=trial.FEED, original=False):
    if original:
        q, _ = b.setup()
    else:
        trial.verify(folder, manifest, feed)
        trial.install_import()
        q, _ = b.setup(HERE.parents[1]/folder,feed)
    original_bank, original_audit = s.bank, q.feeds._audit
    supply = 37_500_000 * 10**6
    def bank(q, kind):
        original_bank(q, kind)
        old_read = q.mig._request
        async def read(*args, **kwargs):
            body = await old_read(*args, **kwargs)
            values = body["result"]["value"]
            # The synthetic pool has 6m units at $0.01 each, exactly 16% of this invented supply.
            values[0 if len(values)==1 else 4] = s.account(
                q.program,bytes(q.Mint(None,supply,6,True,None)))
            return body
        q.checks._request = q.mig._request = read
    s.bank = bank
    results = {}
    for reverse in (False,True):
        for case in CONTROLS + PROBLEMS:
            inspected = []
            def audit(c, report, at):
                report["token"]["supply"] = supply
                row = report["markets"][0]
                pool = q.Pubkey.from_string(c.pair)
                base = str(q.ata(pool, q.Pubkey.from_string(c.mint)))
                other = str(q.ata(pool, q.Pubkey.from_string(c.quote_mint)))
                require(len({c.pair,c.mint,c.quote_mint,base,other})==5,"malformed control")
                malformed = "2"*32
                require(not q.checks.mint_address(malformed),"bad address fixture unexpectedly valid")
                if at == T-20:
                    base = {"base_is_mint":c.mint, "base_is_quote":c.quote_mint, "base_is_pool":c.pair,
                            "bad_base":malformed, "base_other_address":s.opaque(201)}.get(case,base)
                    other = {"same_address":base,"quote_is_mint":c.mint,"quote_is_quote":c.quote_mint,
                             "quote_is_pool":c.pair, "bad_quote":malformed,
                             "quote_other_address":s.opaque(202),
                             "capitalized_mismatch":other.swapcase()}.get(case,other)
                a, z = ("B","A") if reverse else ("A","B")
                for role, mint, address in ((a,c.mint,base),(z,c.quote_mint,other)):
                    row["mint"+role] = mint
                    row["liquidity"+role] = address
                    row["liquidity"+role+"Account"] = dict(owner=c.pair,mint=mint)
                if at == T-20:
                    if case=="wrong_nested_mint":
                        row["liquidity"+a+"Account"]["mint"] = c.quote_mint
                    if case=="wrong_counter_mint":
                        row["liquidity"+z+"Account"]["mint"] = c.mint
                    if case=="base_owner":
                        row["liquidity"+a+"Account"]["owner"] = s.opaque(198)
                    if case=="counter_owner":
                        row["liquidity"+z+"Account"]["owner"] = s.opaque(199)
                report["topHolders"].insert(0,dict(owner=c.pair,address=base,pct=16))
                value = original_audit(c,report,at)
                if at == T-20:
                    inspected.append(value)
                return value
            q.feeds._audit = audit
            ballot = await s.trial(q,"complete")
            require(len(inspected)==1 and ballot["approved_migration"] is True,"bank fixture")
            c, = inspected
            if case=="agrees":
                require(ballot["yes"]==12 and ballot["approved"], "consistent case should pass")
            if case in ("wrong_nested_mint","wrong_counter_mint","base_owner") and not original:
                require(not ballot["approved"], "known contradiction survived")
            result = dict(top10=c.top10_pct, largest=c.largest_pct, lock=c.lp_locked_pct,
                          qualified=ballot["approved"], yes=ballot["yes"], veto=ballot["veto"],
                          quote_legs=ballot["quote_legs"])
            if reverse:
                require(results[case]==result, "direction-dependent acceptance " + case)
            else:
                results[case]=result
    require(not s.lab.ATTEMPTS,"forbidden input")
    for name in s.lab.PINS:
        s.lab.read(name)
    b.check_archive()
    if not original:
        trial.verify(folder, manifest, feed)
    return dict(results=results, paired_direction_checks=len(results), external_calls=0,
                checker=b.pin(Path(__file__)), source=s.lab.PINS["data/feeds.py"],
                manifest=None if original else manifest, archived=b.ARCHIVE,
                code={p:b.pin(HERE/p) for p in ("bindings.py","trial85.py")})


if __name__=="__main__":
    require(sys.argv[1:] in (["v5"],["v1"]), "only the two pinned versions")
    print(json.dumps(asyncio.run(check(original=sys.argv[1]=="v5")),sort_keys=True,indent=2))
