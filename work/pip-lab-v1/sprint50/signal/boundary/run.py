"""Offline synthetic calls into the archived PIP-422 isolated definitions."""
from copy import copy
import csv
from dataclasses import asdict
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ISOLATED = ROOT / "progress50/execution/round59/isolated.py"
TRIAL = ROOT / "live33/fixed/operator/trial04"
CASES = {
    "intact": {},
    "sale_missing": {"sale_at": None},
    "macro_missing": {"macro_at": None},
    "migration_missing": {"migration_verified": None},
    "migration_failed": {"migration_verified": False},
    "flow_missing": {"flow_at": None},
    "foreign_size": {"entry_quote_raw": 500_000},
    "quote_incomplete": {"quote_full": False},
}


def pinned(path, digest):
    if path.resolve() != path or sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Changed source {path.name}")


def load():
    if sys.version_info[:2] != (3, 12) or not (
        sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
    ):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    pinned(HERE / "Plan.md", "aae9ba25fef71245380f73d908136b569c5ed63df443a370cda81b29b0abd6f5")
    pinned(ISOLATED, "ed03fedead3983ed68cf448a67391ceb758051d145fa5f0cb51d03a6a4c76b7e")
    lab = runpy.run_path(str(ISOLATED))
    assert len(lab["PINS"]) == 10
    for name, digest in lab["PINS"].items():
        pinned(TRIAL / (name + ".py"), digest)
    return lab


def test(lab, depth, whale_net, volume, start, depth_pct, case):
    env = lab["E"]
    ctx = lab["fixture"]()
    c = ctx.token
    c.liquidity_usd, c.whale_net_usd, c.volume_5m = depth, whale_net, volume
    c.closes = (start / 10_000, 1.0475, 1.05)
    c.change_5m = (c.price / c.closes[1] - 1) * 100
    # All metadata, including flags needed by the pure profile validator, is fictional.
    ctx.equity, ctx.cash, ctx.reference_only = 8, 7.40, False
    profile = dict(risk_mode=env["BALANCE"], budget=10, capital=8, capital_exact="8.00",
                   funded=True, equity=ctx.equity, cash=ctx.cash, reference_only=False,
                   sol_price=60, positions=[], connected=False, armed=False, authorized=False)
    plan, ctx.limits = env["plan_and_limits"](c, profile)
    ctx.plan = SimpleNamespace(**asdict(plan))
    target = round(plan.amount * 1_000_000)
    c.entry_quote_raw = target
    c.quote_usdc_price = 1
    c.mint_decimals = 6
    c.tokens_quote_raw = target * 99 // 105
    c.return_quote_raw = target * 98 // 100
    for key, value in CASES[case].items():
        setattr(c, key, value)
    past = []
    for n, at, price, pct in [(1, 400, c.closes[0], 100), (2, 700, c.closes[1], depth_pct)]:
        old = copy(c)
        old.price, old.observed_at, old.audit_at = price, at, at
        old.liquidity_usd = depth * pct // 100
        past.append(env["point"](old, n, at))
    ctx.market = env["History"](env["point"](c, 3, ctx.now), tuple(past), False, True)
    ballots = [lab["vote"](ctx, name) for name in env["AGENTS"]]
    d = env["tally"](ballots)
    assert len(ballots) == 12 and not d.faults and env["usable"](ctx)
    assert env["entry_signal"](c)[0] == env["ENTRY_READY"]
    return dict(depth=depth, whale_net=whale_net, volume=volume, first_price_1e4=start,
                mid_depth_pct=depth_pct, case=case, target=target, entry=c.entry_quote_raw,
                minimum_return=c.return_quote_raw, gas_each=round(plan.gas_usd * 1_000_000),
                no=" ".join(sorted(v["agent"] for v in ballots if v["vote"] == "NO")),
                vetoes=" ".join(sorted(d.vetoes)), yes=d.yes, tally=int(d.approved),
                strength=int(lab["gate"](d, ctx)))


def main():
    lab = load()
    samples = [test(lab, *settings) for settings in product(
        (30_000, 50_000, 100_000), (749, 750), (2249, 2250), (10450, 10000), (90, 100), CASES)]
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=samples[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(samples)
    raw = stream.getvalue().encode("ascii")
    dest = HERE / "Ballots.csv"
    if dest.exists():
        assert dest.read_bytes() == raw, "Prior run differs. Preserve the original."
    else:
        with dest.open("xb") as out:
            out.write(raw)
    print(len(samples), "synthetic checks, 10 source matches, SHA256", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
