"""Source-based synthetic experiment. No project imports, file inputs or outbound clients."""
from __future__ import annotations

import ast
import asyncio
from collections import OrderedDict, defaultdict, deque
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import math
import json
from pathlib import Path
import re
from statistics import median
from types import SimpleNamespace

BASE = Path(__file__).resolve().parents[3] / "pip-resilience"
NOW = 1_800_000_000
DECLARATIONS = {
    "core/models.py": "MAX_AGE ROLE_NAMES AGENTS",
    "agents/strength.py": "MARKET ORIGINAL NAMES",
    "agents/common.py": "fresh number missing vote",
    "agents/proof.py": "count volume_complete",
    "agents/market.py": ("accumulation_signal _measures _reading whale_tracker turnover_multiple "
                         "volume_signal volume_analyst"),
    "data/flow_continuity.py": "PAGE",
    "data/volume_windows.py": ("WINDOW MIN_WINDOWS HORIZON MAX_POOLS MAX_SAMPLES _valid "
                               "unavailable VolumeWindows"),
    "data/evidence.py": "LARGE_SWAP_USD MAX_SWAPS DECIMAL_AMOUNT _positive _flow_number _tape",
}


def synthetic_rows(rows, *unused, **ignored):
    """Start at the already-normalized stage, with deliberately non-address labels."""
    labels = [event[0] for event in rows]
    if len(set(labels)) != len(labels):
        raise ValueError("Duplicate synthetic event. The provider filter is outside this experiment.")
    bids = {evt[1]["tx_hash"] for evt in rows if evt[3]}
    return rows, bids, True


def read_offline():
    space = dict(__name__=__name__, Decimal=Decimal, localcontext=localcontext,
                 defaultdict=defaultdict, OrderedDict=OrderedDict, deque=deque, Fraction=Fraction,
                 math=math, inf=math.inf, nextafter=math.nextafter, median=median, re=re,
                 _trades=synthetic_rows, _executed=lambda e: e.get("fixture") is True,
                 _address=lambda label: label == "issuer-fixture")
    fingerprints = {}
    for path, wanted in DECLARATIONS.items():
        raw = (BASE / path).read_text(encoding="utf-8-sig")
        fingerprints[path] = sha256(raw.encode()).hexdigest()
        required = set(wanted.split())
        found = []
        for node in ast.parse(raw).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
            elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = node.name
            else:
                continue
            if name in required:
                found.append(node)
                required.remove(name)
        tree = ast.Module(found, type_ignores=[])
        if required or any(isinstance(node, (ast.Import, ast.ImportFrom)) for node in ast.walk(tree)):
            raise ValueError(f"Re-review declaration list for {path}")
        exec(compile(tree, path, "exec"), space)
    return SimpleNamespace(**space, fingerprints=fingerprints)


class ReadTrace:
    """Capture accesses to the synthetic candidate, including guard short circuits."""
    def __init__(self, values):
        self.values = values
        self.reads = set()

    def __getattr__(self, key):
        if key not in self.values:
            raise AttributeError(key)
        self.reads.add(key)
        return self.values[key]


def events(*, merged=False, small_merge=False, tiny=False, issuer=False, when=NOW, few=False):
    rows = []
    for i, amount in enumerate(["250", "250", "249.99" if tiny else "250", "50", "50", "50",
                                "100", "100", "100", "100"]):
        actor = f"actor-{i}"
        if merged and i == 2:
            actor = "actor-1"
        if small_merge and i == 5:
            actor = "actor-4"
        if issuer and i == 2:
            actor = "issuer-fixture"
        fields = dict(tx_hash=f"event-{i}", tx_from_address=actor, fixture=True,
                      volume_in_usd=amount, kind="buy" if i < 6 else "sell")
        rows.append((f"row-{i}", fields, when-i, i < 6, float(amount)))
    return rows[:4] if few else rows


def aggregate(lib, rows):
    outputs, _ = lib._tape(rows, "asset-fixture", "issuer-fixture", set(), NOW,
                           pool="pool-fixture", quote="unit-fixture", source="synthetic")
    return outputs


def sample(family, stamps, records):
    if not records:
        return {"ref": None, "times": []}
    raw = json.dumps([family, "synthetic-pool", records], sort_keys=True, allow_nan=False)
    return {"ref": sha256(raw.encode()).hexdigest(), "times": sorted(stamps)}


def calculate(lib, *, dex=1500, windows=3, merged=False, small_merge=False, tiny=False, issuer=False,
              when=NOW, few=False, omit=False, buys=12, sells=8, dex_time=NOW):
    # The literal source label is necessary for the pure historical-volume validator.
    # All quantities, identifiers and clocks here are frozen synthetic constants.
    volume = lib.VolumeWindows()
    prior = [dex_time - i*300 for i in range(windows, 0, -1)]
    for stamp in [*prior, dex_time]:
        fake = SimpleNamespace(observed_at=stamp, source="live", pair="pool-fixture",
                               mint="asset-fixture", age_minutes=70,
                               volume_5m=dex if stamp == dex_time else 1000)
        history = volume.observe(fake, stamp)
    rows = [] if omit else events(merged=merged, small_merge=small_merge, tiny=tiny,
                                issuer=issuer, when=when, few=few)
    fields = {name: None for name in ("flow_at", "flow_wallets", "whale_wallets",
                                      "whale_net_usd", "whale_dominance_pct",
                                      "buy_share_pct", "wash_pct")}
    fields.update(aggregate(lib, rows))
    fields.update(history, observed_at=dex_time, volume_5m=dex, buys_5m=buys, sells_5m=sells)

    async def collect():
        output = []
        for evaluator in (lib.whale_tracker, lib.volume_analyst):
            traced = ReadTrace(fields)
            result = await evaluator(SimpleNamespace(token=traced, now=NOW))
            output.append((result, sorted(traced.reads)))
        return output

    # This fixture generates only valid consecutive nonoverlapping 300s windows.
    # Source selection drops ends outside the 1h horizon, never interpolating them.
    n = history["volume_windows"] or 0
    selected = prior[-n:] if n else []
    samples = {
        "signer_sample": sample("signer_sample", [r[2] for r in rows], sorted(rows)),
        "dex_current": sample("dex_current", [dex_time], [dex_time, dex, buys, sells]),
        "dex_prior": sample("dex_prior", selected, [(t,1000) for t in selected]),
    }
    return fields, asyncio.run(collect()), samples
