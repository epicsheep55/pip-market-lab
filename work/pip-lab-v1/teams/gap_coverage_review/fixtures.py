"""Load a restricted list of pure, pinned functions for inputs generated below."""
import ast
from collections import Counter, defaultdict
from decimal import Decimal as D, InvalidOperation, ROUND_CEILING, localcontext
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace

import oracle
import verify

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PINS = {
    "quote_lots/quantities.py": "a6d4e67b2d62987aa88696da6a072bc1207c17c257de3e40b362172de5b65563",
    "quote_lots/record.py": "95aace942f4bf0849982de2aa15ca9a9a9274d96c23b073799780208fb868bdc",
    "screen_size/prices.py": "258c82f6d3990ba2ea7710b84f93680feef3b4a5e1f1f73ad4c6fcb13286f799",
    "teams/gate_causes/classifier.py": "873b3dc391c6475bc34d3284b84644561d76b827486a7630d5423d6b70d659c1",
    "quote_gaps/report.py": "01ad27c0488a767dac1b97283129e9d0ca2cdce64754b80b4b18ba060473ec6d",
    "quote_gaps/Design.json": verify.PIN,
}


def checked(rel):
    raw = (LAB / rel).read_bytes()
    verify.need(sha256(raw).hexdigest() == PINS[rel], "source pin mismatch")
    return raw


def subset(rel, functions, assignments="", **bindings):
    functions = set(functions.split())
    assignments = set(assignments.split())
    selected = []
    for node in ast.parse(checked(rel)).body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            selected.append(node)
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", "") in assignments:
            selected.append(node)
    scope = dict(Counter=Counter, defaultdict=defaultdict, math=math, re=re, D=D, Decimal=D,
                 InvalidOperation=InvalidOperation, ROUND_CEILING=ROUND_CEILING, localcontext=localcontext,
                 **bindings)
    exec(compile(ast.Module(body=selected, type_ignores=[]), rel, "exec"), scope)
    return SimpleNamespace(**{name: scope[name] for name in assignments | functions})


def check(ok, msg="synthetic validation"):
    verify.need(ok, msg)


def fixed(obj):
    if type(obj) is dict:
        for key, item in obj.items():
            check(type(key) is str)
            fixed(item)
    elif obj is not None:
        check(verify.natural(obj))


DESIGN = json.loads(checked("quote_gaps/Design.json"))
check(DESIGN["method"]["files"]["report.py"] == PINS["quote_gaps/report.py"])
check(DESIGN["at"] < verify.START + 14400)
GATE = subset("teams/gate_causes/classifier.py", "classify quote_state",
              "PRIMARY LEG_MESSAGES LEG DEFER TREND IMPACT")
PRICE = subset("screen_size/prices.py", "quote_kind decorate")
LOT = subset("quote_lots/quantities.py",
             "require price_number read_view relation principal item prepare compare choices duration categorize measure")
NAMES = tuple("r" + str(n) for n in range(12))
ROLES = SimpleNamespace(NAMES=NAMES, VETOES=NAMES[:2], MINIMUM=NAMES[:8],
                        observe=lambda q, memo: {"history_consistent": q["clean"]})
DAY = SimpleNamespace(gate=GATE, reader=ROLES, fixed_only=fixed)
LIB = subset("quote_lots/record.py", "validate compare merge", "GROUPS LOST PEERS", day=DAY, check=check, lot=LOT)
OP = subset("quote_gaps/report.py", "grade count validate", "DELAYS CAUSES LABELS",
            day=DAY, check=check, lot=LOT, lib=LIB)
check(verify.CAUSES == OP.CAUSES and verify.LABELS["first"] == OP.LABELS and
      verify.ORIGINAL == LIB.LOST | LIB.PEERS and oracle.WINDOWS == OP.DELAYS)
T = verify.START


def row(offset=0, *, pool="a", denomination="direct", cycle=None, clean=True, votes=12, approved=False,
        status="verified", full=True, scale=6, raw=1000, principal=620000, back=630000,
        sale_age=0, buy_age=None, rate=1, edits=None, amount=None):
    """Only invented labels and numbers. No public keys, files or clients."""
    at = float(D(T) + D(str(offset)))
    subtract = lambda lag: float(D(str(at)) - D(str(lag)))
    evidence = dict(pair=pool, quote_pool=pool, mint="asset" + pool, quote_mint_in_scope="asset" + pool,
                    dex_id="pumpswap", quote_full=full, quote_status=status,
                    quote_at=subtract(sale_age + 1 if buy_age is None else buy_age),
                    exit_quote_at=subtract(sale_age), entry_quote_raw=principal, return_quote_raw=back,
                    tokens_quote_raw=raw, impact_pct=0.25, quote_usdc_price=rate, mint_decimals=scale)
    evidence.update(edits or {})
    plan = dict(amount=principal / 1000000, gas_usd=0.003)
    data = dict(at=at, evidence=evidence, plan=plan, amount=plan["amount"] if amount is None else amount)
    metadata = dict(pool=(pool, "asset" + pool, denomination), at=at, market=True, observed=at,
                    approved=approved, yes=set(NAMES[:votes]) if type(votes) is int else set(votes),
                    cycle=cycle if cycle is not None else int(D(str(at)) * 1000000),
                    clean=clean, quote_state=GATE.quote_state(evidence))
    return PRICE.decorate(data, lambda r: LOT.item(lambda _: metadata.copy(), r),
                          {"direct": "direct", "wrapped": "wrapped"})


def arrange(*rows):
    data = defaultdict(list)
    for r in sorted(rows, key=lambda x: (x["at"], x["cycle"])):
        data[r["pool"]].append(r)
    return dict(data)


def original(pools, i=0):
    """Recreate the entire PIP-62 report with an in-memory substitute for PIP-44."""
    entries = [q for items in pools.values() for q in items]
    start = T + 7200 * i
    count = sum(x["clean"] for x in entries)
    gap = max((int(v - u) for u, v in zip([start] + sorted(x["at"] for x in entries),
                                         sorted(x["at"] for x in entries) + [start + 7200])), default=0)
    summary = dict(excluded={}, all=dict(rows=len(entries), history_consistent=count), largest_absence_seconds=gap)
    reader = SimpleNamespace(**vars(ROLES), aggregate=lambda *args: summary)
    payload = LIB.compare(reader, entries, Counter(), start, start + 7200)
    return dict(pin=verify.LOT, index=i, start=start, end=start + 7200, outcome=payload)


def all_groups(pools, i=0, method=OP.count):
    return {g: {d: method(ROLES, pools, g, T + i * 7200, *limits) for d, limits in OP.DELAYS.items()}
            for g in LIB.GROUPS}


def reference(roles, pools, group, start, lo, hi):
    return oracle.expect(pools, roles, group, start, lo, hi)


def counterexample(i, variant):
    base = 7200 * i
    status = ("Quote skipped after a failed safety check", "entry on cooldown")[variant & 1]
    return arrange(row(base, approved=True), row(base + 920, status=status, votes=5, full=False),
                   row(base + 1200, raw=999 if variant & 2 else 1000, votes=5))


def exchanged(later_after_missing):
    """Switch only the association between two later sizes and the pools that receive them."""
    return arrange(row(approved=True), row(approved=True, pool="b"),
                   row(920, full=False, status="entry on cooldown", votes=5),
                   row(920, raw=1001, votes=5, pool="b"),
                   row(1200, raw=1000 if later_after_missing else 999, votes=5),
                   row(1200, raw=999 if later_after_missing else 1000, votes=5, pool="b"))


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")


def packet(i, pools):
    pair = original(pools, i)
    gap = dict(index=i, pin=verify.PIN, source=sha256(encode(pair)).hexdigest(), groups=all_groups(pools, i))
    return pair, gap
