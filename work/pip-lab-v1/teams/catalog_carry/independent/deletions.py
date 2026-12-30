"""PIP-286 supplement. Review the omission diagnostic on supplied inputs only."""
from collections import defaultdict
from fractions import Fraction as Q

from .rebuild import ARMS, SLOTS, _same, dollars, require, screen, simulate


def _contributions(views, arm, bp, expected):
    """Independently settle contiguous selection runs, once the full path is valid.

    The final review has no target. Looking up the endpoint of a run is an
    accounting identity only. No future proceeds enter cash until that exit.
    """
    factor = Q(10000-bp, 10000+bp)
    selections = [set(view[1][arm]) for view in views[:-1]] + [set()]
    cash = Q(3100)
    released = [Q() for _ in views]
    previous = set()
    net = defaultdict(Q)
    for t, selected in enumerate(selections):
        cash += released[t]
        arriving = selected - previous
        if arriving:
            debit = cash / (5-len(previous & selected))
            for i in arriving:
                until = next(u for u in range(t+1, len(views)) if i not in selections[u])
                proceeds = debit * factor * views[until][0][i][0] / views[t][0][i][0]
                released[until] += proceeds
                net[i] += proceeds-debit
                cash -= debit
        require(cash >= 0, "omission overspend")
        previous = selected
    require(cash-3100 == sum(net.values()), "omission cash")
    require(dollars(cash) == expected["end"] and dollars(cash-3100) == expected["net"],
            "run-based terminal balance")
    require({i:dollars(n) for i,n in net.items()} == expected["by_id"], "run-based attribution")
    return dict(net)


def _diagnostic(views, arm, bp):
    base = simulate(views, arm, bp, "carry")
    if base["state"] != "complete":
        return None
    net = _contributions(views, arm, bp, base)
    omitted = min((i for i,n in net.items() if n > 0),
                  key=lambda i:(-net[i], int(i)), default=None)
    # Filtering AFTER ranking preserves the cash slot. No sixth name can enter.
    filtered = [(marks, {arm:[i for i in picks[arm] if i != omitted]})
                for marks, picks in views]
    cases = {path:simulate(filtered, arm, bp, path) for path in ("carry", "reset", "hold")}
    residual = _contributions(filtered, arm, bp, cases["carry"])
    return dict(omitted=omitted, cases=cases, beats_cash=sum(residual.values()) > 0)


def calculate_deletions(history):
    require(tuple(history["slots"]) == SLOTS and len(history["visits"]) == 12, "calendar")
    visits = history["visits"]
    require(all(v is None or v.get("slot", s) == s for s,v in zip(SLOTS, visits, strict=True)),
            "receipt slot")
    views = [screen(v) for v in visits]
    return {a:{str(bp):_diagnostic(views, a, bp) for bp in (20, 50)} for a in ARMS}


def check_deletions(history: dict, effects: dict) -> dict:
    own = calculate_deletions(history)
    reports = {a:{bp:effects[a][bp]["deletion"] for bp in own[a]} for a in ARMS}
    compared = _same(own, reports, "PIP-286 omissions")
    valid = [d for a in own.values() for d in a.values() if d is not None]
    return dict(verdict="agree", diagnostics=6, blocked=6-len(valid), replays=3*len(valid),
                positive_ids_removed=sum(d["omitted"] is not None for d in valid),
                fields_checked=compared,
                attribution="Data provided by [CoinLore](https://www.coinlore.com/)")
