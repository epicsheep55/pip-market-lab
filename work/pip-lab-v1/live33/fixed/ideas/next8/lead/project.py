"""Synthetic-only test of a same-review conjunction. No real ballots or execution."""
import hashlib
import math
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[1] / "eight/lead/paper_plan.py"
if hashlib.sha256(PLAN.read_bytes()).hexdigest() != "30ab2da76187e01fcb9b9994a3cf0c2431c4400ba71de6dcb6213d4b4eb69d51":
    raise ValueError("Planner changed")
staged = runpy.run_path(str(PLAN))
paper_plan = staged["paper_plan"]
root = staged["ROOT"]
for src in ("agents/risk.py", "agents/market.py"):
    if hashlib.sha256((root / src).read_bytes()).hexdigest() != staged["manifest"][src]:
        raise ValueError("Staged source changed")
sys.path.insert(0, str(root))
try:
    from core.models import AGENTS, Candidate, VETOES
    from agents.market import entry_signal, ENTRY_READY
finally:
    sys.path.pop(0)
for name in ("agents.risk", "agents.market"):
    if Path(sys.modules[name].__file__).resolve() != root / (name.replace(".", "/") + ".py"):
        raise ImportError("Unexpected module")

DEPTH = {400000:30000, 600000:50000, 800000:100000}
REQUIRED = VETOES | {"MIGRATION"}
FEATURES = {"liquidity_usd", "whale_wallets", "btc_change_pct", "sol_change_pct", "volatility_pct"}


def fixture(i=0, size=400000, asset=1, pool=1):
    """Generate deliberately artificial truth labels. No real or surrogate vote."""
    if type(size) is not int or size not in DEPTH:
        raise ValueError("Unsupported fixture")
    return dict(synthetic=True, i=i, cycle=i+1, at=1000+i, asset=asset, pool=pool,
                features=dict(liquidity_usd=DEPTH[size], whale_wallets=3,
                              btc_change_pct=0., sol_change_pct=0., volatility_pct=5.),
                principal=size, quote_size=size, fresh=True, veto=False, faults=[],
                ballots=[[name, "YES" if name in REQUIRED else "NO"] for name in AGENTS],
                chart=dict(closes=[.98, .99, 1.], price=1., change_5m=2.))


def trigger(chart, at):
    if not isinstance(chart, dict) or set(chart) != {"closes", "price", "change_5m"}:
        return None
    bars = chart["closes"]
    if type(bars) is not list or len(bars) < 3:
        return None
    if any(type(x) not in (int, float) or not -1e12 <= x <= 1e12 or not math.isfinite(x)
           for x in (*bars, chart["price"], chart["change_5m"])):
        return None
    token = Candidate(mint="synthetic", symbol="TEST", source="mock", observed_at=at,
                      price=chart["price"], closes=tuple(bars), change_5m=chart["change_5m"])
    status, _ = entry_signal(token)
    if status in ("Need recent closes", "Invalid price history"):
        return None
    return status == ENTRY_READY


def checks(items):
    if (type(items) is not list or len(items) != len(AGENTS)
        or any(type(x) is not list or len(x) != 2 or type(x[0]) is not str
               or x[0] not in AGENTS or x[1] not in ("YES", "NO") for x in items)):
        return None
    by_role = dict(items)
    if set(by_role) != set(AGENTS):
        return None
    return {name: by_role[name] == "YES" for name in sorted(REQUIRED)}


def observe(item):
    if type(item["features"]) is not dict or set(item["features"]) != FEATURES:
        raise ValueError("Planner features absent")
    terms = paper_plan(frame="eight", profile="balance_no_pause", **item["features"])
    size = terms["amount_raw"]
    for name in ("principal", "quote_size"):
        field = item.get(name)
        if field is not None and (type(field) is not int or field <= 0):
            raise ValueError("Invalid amount")
    if any(item.get(name) is not None and type(item[name]) is not bool for name in ("veto", "fresh")):
        raise ValueError("Invalid flag")
    sized = item.get("principal") == size and item.get("quote_size") == size
    chart = trigger(item.get("chart"), item["at"])
    votes = checks(item.get("ballots"))
    current = item.get("fresh") is True
    complete = (sized and current and votes is not None and chart is not None
                and type(item.get("faults")) is list and item.get("veto") is not None)
    joint = (chart and all(votes.values()) and not item["veto"] and not item["faults"]
             if complete else None)
    return dict(i=item["i"], cycle=item["cycle"], at=item["at"], asset=item["asset"],
                pool=item["pool"], target=size, principal=item.get("principal"),
                quote_size=item.get("quote_size"), sized=sized, current=current,
                chart=chart, required= votes, veto=item.get("veto"),
                no_faults=item.get("faults")==[], joint=joint,
                planning_cost_ok=terms["estimated_round_trip_ok"])


def project(stream):
    """Consume each artificial record exactly once. No joins by market or amount."""
    rows = []
    summary = {}
    identities = {}
    for key in ("all", *map(str, DEPTH)):
        summary[key] = dict(rows=0,assets=0,markets=0,repeats=0,exact_amount=0,
                            evaluable=0,unknown=0,joint=0,joint_assets=0,
                            joint_markets=0,planning_cost_ok=0)
        identities[key] = (set(), set(), set(), set())
    prev = (0, 0)
    seen = set()
    for index, item in enumerate(stream):
        if (type(item) is not dict or item.get("synthetic") is not True
            or set(item) - set(fixture())
            or any(type(item.get(k)) is not int or item[k] < int(k != "i")
                   for k in ("i","cycle","at","asset","pool"))
            or item["i"] != index or item["cycle"] < prev[0] or item["at"] < prev[1]
            or (item["asset"],item["cycle"]) in seen):
            raise ValueError("Noncanonical or unordered synthetic review")
        prev = item["cycle"], item["at"]
        seen.add((item["asset"],item["cycle"]))
        row = observe(item)
        market = row["asset"], row["pool"]
        row["repeat"] = market in identities["all"][1]
        rows.append(row)
        for key in ("all", str(row["target"])):
            counts = summary[key]
            assets, markets, positive_assets, positive_markets = identities[key]
            counts["rows"] += 1
            counts["repeats"] += market in markets
            counts["exact_amount"] += row["sized"]
            counts["evaluable"] += row["joint"] is not None
            counts["unknown"] += row["joint"] is None
            counts["planning_cost_ok"] += row["planning_cost_ok"]
            assets.add(row["asset"])
            markets.add(market)
            if row["joint"] is True:
                counts["joint"] += 1
                positive_assets.add(row["asset"])
                positive_markets.add(market)
            counts.update(assets=len(assets), markets=len(markets),
                          joint_assets=len(positive_assets), joint_markets=len(positive_markets))
    return dict(synthetic=True, rows=rows, summary=summary)


def artificial():
    # A repeat changes lot. One nominal/quoted mismatch, two missing fields,
    # a veto and a flat chart challenge the three intact control rows.
    sizes = (400000,600000,800000,400000,600000,800000,400000,400000)
    for i, size in enumerate(sizes):
        market = (1,1,2,3,2,2,3,1)[i]
        r = fixture(i,size,market,market)
        if i == 3:
            r.update(principal=500000,quote_size=500000)
        if i == 4:
            r["chart"] = None
        if i == 5:
            r.update(veto=True)
            for pair in r["ballots"]:
                if pair[0] == "MACRO_CHIEF":
                    pair[1] = "NO"
        if i == 6:
            r["chart"]["closes"] = [1.,1.,1.]
        if i == 7:
            r["quote_size"] = None
        yield r


def calculate():
    return project(artificial())
