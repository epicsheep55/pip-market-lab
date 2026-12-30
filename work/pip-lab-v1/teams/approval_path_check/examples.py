"""PIP-82 synthetic rows only. The three pure research dependencies are pinned."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import sys
from types import ModuleType

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
sys.path.insert(0, str(HERE))
import oracle as ref


def pure(name, relative, pin):
    f = LAB / relative
    if f.resolve() != f:
        raise ValueError("Unexpected source path")
    content = f.read_bytes()
    if sha256(content).hexdigest() != pin:
        raise ValueError("Research code changed, review the version before rerunning")
    mod = ModuleType(name)
    exec(compile(content, name, "exec"), mod.__dict__)
    return mod


prices = pure("prices", "screen_size/prices.py",
              "258c82f6d3990ba2ea7710b84f93680feef3b4a5e1f1f73ad4c6fcb13286f799")
lots = pure("lots", "quote_lots/quantities.py",
            "a6d4e67b2d62987aa88696da6a072bc1207c17c257de3e40b362172de5b65563")
method = pure("path", "approval_path/path.py",
              "758f823d7e28f3b6853fa62f121c4996564cd36bf7cda23e930b13343aaae56b")

A = ref.SLOT
B = A + ref.LENGTH
POOL = ("a", "pair", "u", "pumpswap", "program")
MAP = {"u": "direct", "w": "wrapped"}


def row(t=A, *, qty=100, principal=620000, back=620000, fee=3000, rate=1, decimals=6,
        pool=POOL, approved=None, cycle=None, mark=1000, age=1, clean=True,
        raw_patch=None, evidence_patch=None, sale_age=1):
    """Invent a research input, passing through only pure quote validation functions."""
    if cycle is None:
        cycle = 1 + int((t - A) * 100)
    if approved is None:
        approved = t == A
    e = dict(quote_full=True, quote_status="verified", mint=pool[0], pair=pool[1],
             quote_pool=pool[1], quote_mint_in_scope=pool[0], dex_id=pool[3],
             quote_at=t-sale_age-2, exit_quote_at=t-sale_age, quote_usdc_price=rate,
             impact_pct=1, entry_quote_raw=principal, tokens_quote_raw=qty,
             return_quote_raw=back, mint_decimals=decimals)
    e.update(evidence_patch or {})
    raw = dict(evidence=e, at=t, amount=principal / 1_000_000,
               plan=dict(amount=principal / 1_000_000, gas_usd=float(D(str(fee))/1_000_000)))
    raw.update(raw_patch or {})
    decoded = dict(at=t, cycle=cycle, approved=approved, market=True, pool=pool, clean=clean,
                   observed=dict(observed_at=t-age, price=mark))
    return prices.decorate(raw, lambda item: lots.item(lambda _: decoded, item), MAP)


def many():
    """One pool shares endpoints, another has the same mint but a different program."""
    alt = (*POOL[:-1], "other")
    third = (*POOL[:2], "w", *POOL[3:])
    return {
        POOL: [row(A), row(A+50, approved=True), row(A+1000, back=630000, mark=1007),
               row(A+2800, qty=99, back=790000, mark=1050),
               row(B-1, approved=True), row(B, approved=True),
               row(B+899, qty=101), row(B+3299, rate=None)],
        alt: [row(A+20, pool=alt, approved=False), row(A+30, pool=alt, approved=True),
              row(A+931, pool=alt, clean=False), row(A+932, pool=alt, approved=False)],
        third: [row(B+500, pool=third, approved=True)],
    }


def independent(visits, start=A, end=B, audit=None):
    base, first, repeat = ref.population(visits, start, end)
    data = dict(entries=len(base), retained=sum(len(seq) for seq in visits.values()),
                approvals=len(first)+len(repeat), pools=len(first), audit=dict(audit or {}))
    for horizon, (lo, hi) in zip(("quarter", "later"), ref.RANGES):
        arrivals = Counter()
        table = {}
        for mode, anchors in (("first", first), ("repeat", repeat), ("all", first+repeat)):
            inspected = []
            for a in anchors:
                seq = visits[a["pool"]]
                inspected.append(ref.inspect(seq, a, lo, hi))
                if mode == "all":
                    _, b = ref.diagnose(seq, a, lo, hi)
                    if b is not None:
                        arrivals[(b["pool"], b["cycle"], b["at"])] += 1
            group = {}
            for key in ("match", "chart", "quantity", "decimals", "chart_time", "sale_time"):
                group[key] = dict(Counter(r[key] for r in inspected))
            for case in ref.CASES:
                sub = {}
                for key in ("input", "cash", "eligible", "exact", "gain"):
                    sub[key] = dict(Counter(r[case][key] for r in inspected))
                for key, field in (("lots", "cash"), ("matched_lots", "eligible")):
                    sub[key] = dict(Counter("_".join([r["quantity"], r[case][field]]) for r in inspected))
                group[case] = sub
            table[mode] = group
        data[horizon] = dict(table, endpoints=len(arrivals),
                             distinct=len({key[0] for key in arrivals}),
                             largest=max(arrivals.values(), default=0))
    return data
