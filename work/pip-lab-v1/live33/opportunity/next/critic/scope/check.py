"""Does an absent report erase an independently known age or liquidity defect?"""
from __future__ import annotations
import ast
from dataclasses import asdict, replace
import hashlib
import math
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
FINAL = runpy.run_path(str(HERE.parent / "final/check.py"))
BASE = FINAL["BASE"]
ROOT = BASE["STAGED"]
require = BASE["require"]
NOW = 1_800_000_000


def setup():
    raw = FINAL["REG"]["CANDIDATE"].read_bytes()
    require(hashlib.sha256(raw).hexdigest() == FINAL["REVISION"], "candidate changed")
    current = FINAL["shape"](ROOT, raw.decode())
    old, _ = BASE["load"](ROOT, FINAL["REG"]["SNAPSHOT"].read_text(encoding="utf-8-sig"))
    current.update(math=math, token_links=lambda _: {}, _address=lambda x: x)
    for path, names in [("data/feeds.py", "_candidate _num"), ("agents/common.py", "vote missing"),
                        ("agents/proof.py", "dev_complete volume_complete"), ("agents/risk.py", "rug_guard"),
                        ("agents/market.py", "whale_tracker volume_analyst")]:
        BASE["extract"](current, BASE["source"](ROOT, path), names)
    dev, = [n for n in ast.parse(BASE["source"](ROOT, "agents/market.py")).body
            if getattr(n, "name", "") == "dev_watcher"]
    # Only the ordinary branch. The market branch imports another voter.
    require(isinstance(dev.body[0], ast.If) and "market" in ast.unparse(dev.body[0].test), "roster")
    dev.body.pop(0)
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(dev)), "imports")
    exec(compile(ast.Module([dev], []), "<ordinary voter>", "exec"), current)
    return old, current


def row(ops, at, age, depth):
    ops["time"] = Box(time=lambda: at)
    # A Raydium lead from ordinary public discovery does not require a launch-queue turn.
    pair = dict(baseToken={"symbol": "TEST"}, quoteToken={"address": ops["USDC"]},
                pairCreatedAt=(at-age*60)*1000, dexId="raydium", volume={"m5": 1800, "h1": 20000},
                txns={"m5": {"buys": 16, "sells": 9}}, priceChange={"m5": 3})
    token = ops["_candidate"]((pair, "m0", "p0", 1, depth), at)
    require(ops["_shortlist"]([token], 3, 1, {}, funded_search=False) == [token], "weak candidate removed")
    async def timeout(*_):
        return None, None, "ConnectTimeout"
    scanner = Box(client=object(), _fetch=timeout, _risk_report=timeout)
    c = BASE["finish"](ops["_inspect"](scanner, token))
    require(c.age_minutes == age and c.liquidity_usd == depth and c.audit_at is None, "inspection")
    require(c.dev_status == "creator identity or fresh contract report unavailable"
            and not ops["warning"](c), "issuer interpretation")
    ctx = Box(token=c, now=at)
    ballots = [BASE["finish"](ops[k](ctx)) for k in ("rug_guard", "dev_watcher", "volume_analyst",
                                                     "whale_tracker")]
    require(all(v["vote"] == "NO" for v in ballots), "fallback preconditions")
    ballots += [ops["vote"](k, k == "POSITION_SIZER", 50, "synthetic")
                for k in ops["AGENTS"] if k not in {v["agent"] for v in ballots}]
    d = ops["tally"](ballots)
    require(d.vetoes == ("RUG_GUARD", "MACRO_CHIEF") and not d.approved and not d.faults, "veto")
    return c, dict(roster=ops["ORIGINAL"], source="live", mint=c.mint, at=at, evidence=asdict(c),
                   votes=d.votes, vetoes=d.vetoes, yes=d.yes, faults=d.faults, reference_only=True,
                   approved=False, entered=False, event="skip")


def check():
    old, current = setup()
    for defect in ("age", "depth"):
        original, revised = {}, {}
        for elapsed in (0, 30):
            at = NOW-60+elapsed
            token, entry = row(current, at, (9 if defect == "age" else 60)+elapsed/60,
                               24999 if defect == "depth" else 50000)
            require(any(issue.startswith("pool " + defect) for issue in current["rug_issues"](token, at)),
                    "independent defect absent")
            old["remember"](original, entry, at)
            current["remember"](revised, entry, at)
        require(len(original) == 1 and next(iter(original.values())).repeated and not revised, defect)
        for eligible in (False, True):
            asof = NOW if eligible else NOW-30
            peers = [replace(token, mint=f"r{i}", pair=f"q{i}", liquidity_usd=50000, age_minutes=60,
                             observed_at=asof) for i in range(3)]
            target = replace(token, observed_at=asof, age_minutes=token.age_minutes + (asof - token.observed_at)/60,
                             liquidity_usd=25000 if defect == "depth" and eligible else token.liquidity_usd)
            delays = [current["_rotate"]([target, *peers], 3, memory, (), asof)[1]
                      for memory in (original, revised)]
            require(delays == ([1, 0] if eligible else [0, 0]), (defect, delays))
    # A deliberately inserted warning label differs from an actual failed inspection.
    token, record = row(current, NOW, 60, 50000)
    warning = replace(token, dev_status="unresolved project risk")
    require(current["warning"](warning), "synthetic adverse label")
    history = {}
    current["remember"](history, record | {"evidence": asdict(warning)}, NOW)
    require(not history, "text label alone unexpectedly blocked exception")
    current["remember"](history, record | {"evidence": asdict(replace(warning, dev_rugs=1))}, NOW)
    require(len(history) == 1, "actual adverse count ignored")
    return dict(known_defects=2, vetoes_unchanged=True, still_ineligible_delays=[0, 0],
                recovered_delays=[1, 0], issuer_warning_from_plain_timeout=False)


if __name__ == "__main__":
    print(check())
