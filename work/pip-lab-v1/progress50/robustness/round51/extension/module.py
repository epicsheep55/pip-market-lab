"""Compare two recorded same-feed ledgers, preserving each paid lot and its exit."""
from decimal import Decimal as D
from itertools import product


PANELS = tuple(product(("full", "restart"), ("kucoin", "binance")))


def require(ok, why):
    if not ok:
        raise ValueError(why)


def money(amount):
    return format(amount, "f")


def index(rows, key):
    result = {}
    cash = D(8)
    for row in rows:
        require((row["window"], row["feed"], row["micro"]) == key, "wrong case")
        entry = row["entry"], row["symbol"]
        require(entry not in result, "duplicate entry")
        units, buy, sell, debit, credit, net, cap = (
            D(row[f]) for f in ("units", "buy", "sell", "debit", "credit", "net", "cap")
        )
        require(all(x.is_finite() for x in (units, buy, sell, debit, credit, net, cap))
                and min(units, buy, sell, debit, credit) > 0 and debit <= cap and credit - debit == net,
                "invalid recorded payments")
        cash += net
        require(cash == D(row["settled"]), "unreconciled settlement")
        result[entry] = row, net
    return result, cash - 8


def strongest(rows):
    winners = [(k, r, n) for k, (r, n) in rows.items() if n > 0]
    if not winners:
        return dict(entry="", symbol="", exit="", gain="0", positive_total="0")
    (entry, coin), row, net = min(winners, key=lambda x: (-x[2], x[0], x[1]["exit"]))
    return dict(entry=entry, symbol=coin, exit=row["exit"], gain=money(net),
                positive_total=money(sum(n for _, _, n in winners)))


def compare(base, extra, panel):
    left, left_net = index(base, panel + ("0",))
    right, right_net = index(extra, panel + ("200",))
    shared = sorted(left.keys() & right.keys())
    removed = left.keys() - right.keys()
    added = right.keys() - left.keys()
    stats = dict(same_entries=len(shared), same_exits=0, same_units=0, same_cap=0,
                 win_both=0, lost_win=0, gained_win=0, unchanged_terms=0,
                 base_only=len(removed), extra_only=len(added),
                 base_only_wins=sum(left[k][1] > 0 for k in removed),
                 extra_only_wins=sum(right[k][1] > 0 for k in added))
    changes = dict(unchanged=D(0), resized=D(0), other_terms=D(0),
                   unmatched=sum((right[k][1] for k in added), D(0))
                             - sum((left[k][1] for k in removed), D(0)))
    flips = []
    for entry, coin in shared:
        a, old = left[entry, coin]
        b, new = right[entry, coin]
        require(a["decision"] == b["decision"], "same entry with a different decision")
        same_exit = a["exit"] == b["exit"]
        same_units = D(a["units"]) == D(b["units"])
        same_cap = D(a["cap"]) == D(b["cap"])
        stats["same_exits"] += int(same_exit)
        stats["same_units"] += int(same_units)
        stats["same_cap"] += int(same_cap)
        stats["win_both"] += int(old > 0 and new > 0)
        stats["lost_win"] += int(old > 0 >= new)
        stats["gained_win"] += int(new > 0 >= old)
        comparable = (same_exit and same_cap and a["reason"] == b["reason"]
                      and all(D(a[f]) == D(b[f]) for f in ("buy", "sell")))
        group = ("unchanged" if same_units else "resized") if comparable else "other_terms"
        if group == "unchanged":
            require(D(b["debit"]) - D(a["debit"]) == D(a["credit"]) - D(b["credit"])
                    == D(".0002"), "extra charge differs from the recorded two-sided charge")
            stats["unchanged_terms"] += 1
        changes[group] += new - old
        if (old > 0) != (new > 0):
            flips.append(dict(entry=entry, symbol=coin, terms=group, base=money(old), extra=money(new)))
    require(sum(changes.values()) == right_net - left_net, "paired differences fail to reconcile")
    return dict(**stats, net_change=money(right_net - left_net), base_net=money(left_net),
                extra_net=money(right_net), sign_flips=flips,
                changes={k: money(v) for k, v in changes.items()},
                strongest_base=strongest(left), strongest_extra=strongest(right))


def analyze(cases):
    require(set(cases) == {key + (fee,) for key in PANELS for fee in ("0", "200")},
            "incomplete or unexpected ledgers")
    return {"|".join(k): compare(cases[k + ("0",)], cases[k + ("200",)], k) for k in PANELS}
