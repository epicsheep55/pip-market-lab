"""Cross-feed attribution of supported paths using supplied sales only."""
from decimal import Decimal as D, localcontext


FEEDS = ("kucoin", "binance")
MIXES = ("odd", "even")


def _net(row):
    value = D(row["net"])
    if not value.is_finite() or value != D(row["credit"]) - D(row["debit"]):
        raise ValueError("unverified settlement")
    return value


def _index(sales, policy=None):
    by_event, seen = {}, set()
    for r in sales:
        d = r["decision"]
        if d in seen or not r["symbol"]:
            raise ValueError("duplicate or missing funded nomination")
        if policy in MIXES:
            delayed = int(d[8:10]) % 2 == (1 if policy == "odd" else 0)
            if str(r["lag"]) != ("2" if delayed else "1"):
                raise ValueError("assigned delay disagrees with UTC decision day")
        _net(r)
        by_event[d, r["symbol"]] = r
        seen.add(d)
    return by_event


def _lot(r):
    # An earlier balance difference does not change an otherwise identical lot.
    return ((r["entry"], r["exit"], r["reason"]),
            tuple(D(r[k]) for k in ("units", "buy", "sell", "debit", "credit", "net")))


def _repeat(rows, full):
    if full["halt"]:
        return {"supported": False, "halt": full["halt"]}
    earlier = _index(full["sales"])
    common = rows.keys() & earlier.keys()
    same = {k for k in common if rows[k]["lag"] == earlier[k]["lag"]}
    return dict(supported=True, n=len(rows), same_event=len(common), same_lag=len(same),
                exact=sum(_lot(rows[k]) == _lot(earlier[k]) for k in same))


def _component(changes, events):
    return sum((changes[0].get(k, D(0)) - changes[1].get(k, D(0)) for k in events), D(0))


def _panel(cases, paths, window, micro, policy):
    keys = [(window, f, micro) for f in FEEDS]
    controls = [[_index(cases[key][lag]["sales"]) for key in keys] for lag in (1, 2)]
    common_one, common_two = [a.keys() & b.keys() for a, b in controls]
    stable = common_one & common_two
    result = dict(original_joint_entries=len(common_one), two_joint_entries=len(common_two),
                  common_both_controls=len(stable))
    halted = {f + "|" + p: paths[(*key, p)]["halt"]
              for f, key in zip(FEEDS, keys) for p in ("one", "two", policy)
              if paths[(*key, p)]["halt"]}
    if halted:
        return dict(result, supported=False, halt=halted, joint_entries=None, kucoin_delta=None,
                    binance_delta=None, gap_delta=None, shared_gap_delta=None, other_gap_delta=None)

    mixed = [_index(paths[(*key, policy)]["sales"], policy) for key in keys]
    joint = mixed[0].keys() & mixed[1].keys()
    same_times = {k[0] for k in mixed[0]} & {k[0] for k in mixed[1]}
    changes = []
    for i, (feed, key) in enumerate(zip(FEEDS, keys)):
        for j, name in enumerate(("one", "two")):
            reproduced = _index(paths[(*key, name)]["sales"])
            archive = controls[j][i]
            if reproduced.keys() != archive.keys() or any(
                    _lot(archive[k]) != _lot(reproduced[k]) for k in archive):
                raise ValueError("control sale disagreement")
        base, actual = controls[0][i], mixed[i]
        diff = {k: (_net(actual[k]) if k in actual else D(0)) -
                   (_net(base[k]) if k in base else D(0)) for k in actual.keys() | base.keys()}
        change = sum(diff.values(), D(0))
        if change != D(paths[(*key, policy)]["cash"]) - D(paths[(*key, "one")]["cash"]):
            raise ValueError("mixed minus one does not reconcile")
        changes.append(diff)
        result[feed + "_delta"] = str(change)
        result[feed + "_only"] = len(actual) - len(joint)
        result[feed + "_added"] = len(actual.keys() - base.keys())
        result[feed + "_lost"] = len(base.keys() - actual.keys())
        if window == "restart":
            result[feed + "_repeats"] = _repeat(actual, paths["full", feed, micro, policy])
    all_events = changes[0].keys() | changes[1].keys()
    shared, other = _component(changes, stable), _component(changes, all_events-stable)
    gap = D(result["kucoin_delta"]) - D(result["binance_delta"])
    if shared + other != gap:
        raise ValueError("cross-feed attribution disagreement")
    return dict(result, supported=True, joint_entries=len(joint),
                same_lag=sum(mixed[0][k]["lag"] == mixed[1][k]["lag"] for k in joint),
                different_symbol_times=len(same_times)-len(joint),
                stable_retained=len(stable & joint), gap_delta=str(gap),
                shared_gap_delta=str(shared), other_gap_delta=str(other),
                shared_at_one_gap_delta=str(_component(changes, common_one)),
                retained_gap_delta=str(_component(changes, stable & joint)))


def analyze(cases, paths):
    with localcontext() as ctx:
        ctx.prec = 64
        return {"|".join((w, m, p)): _panel(cases, paths, w, m, p)
                for w, m in sorted({(k[0], k[2]) for k in cases}) for p in MIXES}
