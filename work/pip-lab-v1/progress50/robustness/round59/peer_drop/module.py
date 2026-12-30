"""Independently verify the forward purchase mask and attribute settlement changes."""
from collections import defaultdict
from decimal import Decimal as D, localcontext


EDGES = ("2025-08-01T00:00Z", "2025-12-01T00:00Z", "2026-04-01T00:00Z",
         "2026-08-01T00:00Z", "2026-12-01T00:00Z")


def _money(x):
    return format(x, "f") if x else "0"


def _net(row):
    amount = D(row["credit"]) - D(row["debit"])
    if not amount.is_finite() or amount != D(row["net"]):
        raise ValueError("Invalid original settlement")
    return amount


def _leader(rows, start, end):
    totals = defaultdict(D)
    for row in rows:
        if start <= row["exit"] < end:
            totals[row["symbol"]] += _net(row)
    candidates = [coin for coin, value in totals.items() if value > 0]
    return min(candidates, key=lambda coin: (-totals[coin], coin), default="")


def _account(rows, path):
    if rows != path["control"]:
        raise ValueError("Control differs from the original ledger")
    blocks = {name: (EDGES[i], EDGES[i + 1]) for i, name in enumerate("BCD", 1)}
    banned = {name: _leader(rows, EDGES[i - 1], EDGES[i]) for i, name in enumerate("BCD", 1)}
    if banned != path["blocked"]:
        raise ValueError("Blocked coin differs from preceding original settlements")
    removed, retained = [], []
    previous_exit = ""
    for row in rows:
        decision, entry, exit_time = row["decision"], row["entry"], row["exit"]
        if not (EDGES[0] <= decision < entry <= exit_time < EDGES[-1] and previous_exit < decision):
            raise ValueError("Invalid or overlapping original decision")
        if not row["symbol"] or D(row["units"]) <= 0:
            raise ValueError("Invalid original lot")
        previous_exit = exit_time
        skip = any(lo <= decision < hi and row["symbol"] == banned[block]
                   for block, (lo, hi) in blocks.items())
        (removed if skip else retained).append(row)
    if path["skip"] != retained:
        raise ValueError("Substitution, changed terms or incorrect skip mask")

    blocks["T"] = (EDGES[1], EDGES[-1])
    report = {}
    for name, (lo, hi) in blocks.items():
        omissions = [r for r in removed if lo <= r["exit"] < hi]
        gains = [_net(r) for r in omissions]
        loss_saved = -sum((v for v in gains if v < 0), D(0))
        gain_forgone = sum((v for v in gains if v > 0), D(0))
        earlier = sum((_net(r) for r in omissions if r["entry"] < lo), D(0))
        late = sum((_net(r) for r in omissions if r["entry"] >= lo), D(0))
        control = sum((_net(r) for r in rows if lo <= r["exit"] < hi), D(0))
        adjusted = sum((_net(r) for r in retained if lo <= r["exit"] < hi), D(0))
        if adjusted - control != loss_saved - gain_forgone or control - adjusted != earlier + late:
            raise ValueError("Settlement attribution mismatch")
        report[name] = dict(skipped_buys=sum(lo <= r["decision"] < hi for r in removed),
                            skipped_sales=len(omissions), removed_wins=sum(v > 0 for v in gains),
                            removed_losses=sum(v < 0 for v in gains), net_change=_money(adjusted - control),
                            loss_saved=_money(loss_saved), gain_forgone=_money(gain_forgone),
                            earlier_skip_net=_money(earlier))
    return report


def analyze(cases, paths):
    if set(cases) != set(paths):
        raise ValueError("Account coverage mismatch")
    with localcontext() as context:
        context.prec = 60
        return {"|".join(key): _account(rows, paths[key]) for key, rows in cases.items()}
