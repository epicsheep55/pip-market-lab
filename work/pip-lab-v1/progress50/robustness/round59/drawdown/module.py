"""Cash movements and fixed-lot affordability, preserving the original A ledger."""
from decimal import Decimal as D


EDGES = tuple(x + "-01T00:00Z" for x in ("2025-08", "2025-12", "2026-04", "2026-08", "2026-12"))
CAP = D(".62")


def _cash(rows):
    events = []
    for number, r in enumerate(rows):
        if not EDGES[0] <= r["entry"] <= r["exit"] < EDGES[-1]:
            raise ValueError("unresolved transaction or invalid window")
        events.extend(((r["entry"], number, 0, r), (r["exit"], number, 1, r)))
    events.sort()
    cash = D(8)
    active = None
    movements = []
    halt = ""
    for t, number, selling, row in events:
        debit, credit = D(row["debit"]), D(row["credit"])
        if credit - debit != D(row["net"]) or not debit.is_finite() or not credit.is_finite():
            raise ValueError("unreconciled original terms")
        if selling:
            if active != number:
                raise ValueError("unmatched credit")
            cash += credit
            active = None
            movements.append((t, cash, D(0), credit, None, 0))
        else:
            if active is not None:
                raise ValueError("overlapping retained purchases")
            cap = min(CAP, cash / 10)
            margin = cap - debit
            change = int(cap != D(row["cap"]))
            if margin < 0 or debit <= 0 or debit > cash:
                halt = row["decision"]
                movements.append((t, cash, D(0), D(0), margin, change))
                break
            cash -= debit
            active = number
            movements.append((t, cash, debit, D(0), margin, change))

    def block(left, right):
        opening = D(8)
        during = []
        for event in movements:
            if event[0] < left:
                opening = event[1]
            elif event[0] < right:
                during.append(event)
        margins = [e[4] for e in during if e[4] is not None]
        output = dict(min_cap_margin=format(min(margins), "f") if margins else "",
                      cap_changes=sum(e[5] for e in during), unsupported="")
        if halt and movements[-1][0] < right:
            output["unsupported"] = halt
            output.update(free_open=None, free_close=None, min_free=None, debits=None, credits=None)
            return output
        closing = during[-1][1] if during else opening
        amounts = dict(free_open=opening, free_close=closing,
                       min_free=min([opening] + [e[1] for e in during]),
                       debits=sum((e[2] for e in during), D(0)),
                       credits=sum((e[3] for e in during), D(0)))
        if closing - opening != amounts["credits"] - amounts["debits"]:
            raise ValueError("free cash change mismatch")
        output.update({k: format(v, "f") for k, v in amounts.items()})
        return output

    result = {b: block(EDGES[i], EDGES[i + 1]) for i, b in enumerate("BCD", 1)}
    result["T"] = block(EDGES[1], EDGES[-1])
    return result


def analyze(cases, paths):
    if cases.keys() != paths.keys():
        raise ValueError("missing case")
    result = {}
    for case, original in cases.items():
        path = paths[case]
        if path["control"] != original:
            raise ValueError("altered control")
        retained = {r["decision"] for r in path["skip"]}
        if any(r["decision"] < EDGES[1] and r["decision"] not in retained for r in original):
            raise ValueError("missing training purchase")
        if [r for r in original if r["decision"] in retained] != path["skip"]:
            raise ValueError("altered retained terms")
        result["|".join(case)] = {name: _cash(path[name]) for name in ("control", "skip")}
    return result
