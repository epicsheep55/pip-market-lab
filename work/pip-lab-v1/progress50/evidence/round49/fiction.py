"""Entirely fictional times and statuses for one offline display example."""
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
feed = run_path(str(HERE / "feed.py"))


def row(i, cycle, asset=1, pool=2, principal=500000, at=None, migration_at=998.125,
        status="safety", fee=30000, back=None):
    if at is None:
        at = 1000.125 + 4 * (cycle-1)
    floor = principal - principal // 20
    x = dict(i=i, cycle=cycle, asset=asset, pool=pool, principal=principal,
             at=at, migration_at=migration_at, dex=True, confirmed=True, source=True,
             same_mint=True, same_pool=True, covered=True, migration=True, rug=False,
             macro=False, veto=True, quote=False, quote_reason="safety",
             macro_reason="route_safety", inferred="route_safety", base="SOL",
             impact_kind="none", band="unknown", side="unknown", route_also=False,
             exit_skipped=False, fee=fee, amount=None, back=None, threshold=floor + 2*fee,
             ceiling=None)
    if status == "impact":
        x.update(rug=True, quote_reason="impact", macro_reason="route_impact",
                 inferred="route_impact", impact_kind="above", band="1to2", side="buy",
                 exit_skipped=True)
    elif status == "missing":
        x.update(quote_reason="no_quote", macro_reason="route_no_quote", inferred="route_no_quote")
    elif status in ("usable", "approved"):
        approved = status == "approved"
        reason = "approved" if approved else "cost"
        x.update(rug=True, macro=approved, veto=not approved, quote=True,
                 quote_reason="verified", macro_reason=reason, inferred=reason,
                 amount=principal, back=back, ceiling=(back-floor)//2)
    elif status != "safety":
        raise ValueError("Unknown fictional case")
    return x


def example():
    reviews = []

    def add(*args, **kwargs):
        reviews.append(row(len(reviews), *args, **kwargs))

    for cycle in (1, 2, 3):
        add(cycle)
        add(cycle, 3, 4, 750000, at=1000.625 + 4*(cycle-1))
    for cycle in (4, 5):
        add(cycle, status="impact")
        add(cycle, 3, 4, 750000, at=1000.625 + 4*(cycle-1), status="missing")
    for cycle in (6, 7):
        add(cycle, status="impact")
    add(8, status="usable", back=481111)
    add(9, status="usable", back=481111)
    add(10, status="usable", back=482222)
    add(11, status="approved", back=542222)
    add(12, status="approved", back=542222)
    add(13)
    add(14, fee=29000)
    add(15, principal=750000)
    for cycle in (16, 17, 19):
        add(cycle, fee=29000)
    add(20, at=1088.125, fee=29000)
    add(21, at=1088.126, fee=29000)
    for cycle in (22, 23):
        add(cycle, 5, 6, 820000, at=1090.125 + (cycle-22)*4, migration_at=None)
    for cycle in (24, 25, 26):
        add(cycle, 5, 6, 820000, at=1098.125 + (cycle-24)*4, migration_at=1090.125)
    return dict(fictional=True, model=feed["build"](reviews))
