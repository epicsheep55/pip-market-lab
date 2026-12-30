"""One Adaptive mix lot, original or conditional sale. Integer USD millionths."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

from data import H, month
from record import SYMS, require

START = 8_000_000
LIMIT = 620_000
CASES = {"standard": (20, 3100), "stress": (50, 6200), "lower": (10, 310)}
RULES = ("baseline", "persist")


def size(cash, f):
    p = min(LIMIT, ((min(820_000, cash // 10) - 2 * f) // 10_000) * 10_000)
    return p if p >= 420_000 else 0


def net(p, ratio, bp, f):
    require(math.isfinite(ratio) and ratio > 0, "invalid return")
    return math.floor(p * ((10_000 - bp) / 10_000) ** 2 * ratio) - p - 2 * f


@dataclass(frozen=True)
class Exit:
    hour: int
    reason: str
    ratio: float | None
    extensions: int
    grace: int


def expiry(s, entry_mode, due, e, b, decisions):
    """Only facts known by R decide a possible extension, excluding R's own candle."""
    require(e + 24 <= due <= e + 72 and (due - e) % 6 == 0, "expiry schedule")
    if due == e + 72:
        return "limit"
    r = due - 1
    current = decisions[r]
    if current.regime == -entry_mode:
        return "change"
    if current.winner == s and current.regime == entry_mode:
        keep = "direct"
    else:
        prev = decisions[r - 6]
        if prev.winner != s or prev.regime != entry_mode:
            return "change"
        keep = "grace"
    return keep if due + 6 < b else "boundary"


def sale(tape, decisions, d, b, rule):
    """Follow one position in chronological blocks. A stopped review cannot extend."""
    first = decisions[d]
    s = first.winner
    e = d + 1
    require(first.regime in (-1, 1) and s is not None and e + 24 < b and rule in RULES,
            "inadmissible sale")
    bar = tape.bar(s, e)
    if not bar or bar[0] <= 0:
        return Exit(e, "no_entry", None, 0, 0)
    bought = bar[0]
    start, due, extensions, grace = e, e + 24, 0, 0
    while True:
        require(due < b and due <= e + 72, "exit outside calendar")
        for k in range(start, due):
            bar = tape.bar(s, k)
            if not bar or min(bar[0], bar[2], bar[3]) <= 0:
                return Exit(k, "held_missing", None, extensions, grace)
            if bar[2] <= .85 * bought:
                return Exit(k, "stop", min(.85, bar[0] / bought), extensions, grace)
        action = "time" if rule == "baseline" else expiry(s, first.regime, due, e, b, decisions)
        if action not in ("direct", "grace"):
            bar = tape.bar(s, due)
            if not bar or bar[0] <= 0:
                return Exit(due, "exit_missing", None, extensions, grace)
            return Exit(due, action, bar[0] / bought, extensions, grace)
        extensions += 1
        grace += int(action == "grace")
        start, due = due, due + 6


def passive(tape, a, b, bp, f):
    first = tape.bar("SOLUSDT", a + 1)
    for k in range(a + 1, b):
        bar = tape.bar("SOLUSDT", k)
        if not bar or bar[0] <= 0:
            return None
    return net(LIMIT, bar[0] / first[0], bp, f)


def run(tape, decisions, a, b, case, rule):
    """No use of future proceeds before the busy test permits a new entry."""
    bp, f = CASES[case]
    audit, reasons = Counter(), Counter()
    ledger, statuses, extra = [], [], []
    cash, busy, unresolved = START, a - 1, None
    for d in range(a, b, 6):
        if unresolved and d > busy:
            statuses.append("unreached")
            audit["unreached"] += 1
            continue
        symbol = decisions[d].winner
        audit["reviews"] += 1
        if symbol is None:
            statuses.append("quiet")
            continue
        audit["signals"] += 1
        if d <= busy:
            code = "overlap"
        elif d + 25 >= b:
            code = "late"
        elif not (p := size(cash, f)):
            code = "too_small"
        else:
            require(p + 2 * f <= min(820_000, cash // 10) and 420_000 <= p <= LIMIT,
                    "budget violation")
            result = sale(tape, decisions, d, b, rule)
            code = "ordered"
            reasons[result.reason] += 1
            if result.ratio is None and result.reason != "no_entry":
                # Preserve occupied reviews through the first missing hour. At that
                # hour the review still uses only earlier, completed data.
                busy = result.hour
                unresolved = dict(decision=d * H, symbol=symbol, entry=(d + 1) * H,
                                  first_missing=result.hour * H, reason=result.reason,
                                  open_debit=p + f, available=cash - p - f)
            elif result.ratio is not None:
                pnl = net(p, result.ratio, bp, f)
                cash += pnl
                require(cash >= 0 and d < result.hour < b, "cash or clock")
                ledger.append([d * H, symbol, (d + 1) * H, result.hour * H, result.reason,
                               p, result.ratio, pnl, cash])
                extra.append([result.extensions, result.grace])
                busy = result.hour
        statuses.append(code)
        audit[code] += 1
    require(audit["signals"] == sum(audit[k] for k in ("overlap", "late", "too_small", "ordered")),
            "unaccounted signals")
    require(len(ledger) + reasons["no_entry"] + bool(unresolved) == audit["ordered"], "sale count")
    require(all(prior[3] < new[0] for prior, new in zip(ledger, ledger[1:])), "overlap")
    summary = {k: audit[k] for k in
               ("reviews", "signals", "overlap", "late", "too_small", "ordered", "unreached")}
    return dict(**summary, reasons=dict(reasons), unresolved=unresolved, trades=ledger,
                closed_net=cash - START, net=None if unresolved else cash - START,
                statuses=statuses, extensions=extra, n=len(ledger))


def omission(rows, bp, f, omit):
    cash, kept, blocked, smaller, resized = START, 0, 0, 0, 0
    for row in rows:
        if row[0] in omit:
            continue
        p = size(cash, f)
        if not p:
            blocked += 1
            continue
        smaller += int(p < LIMIT)
        resized += int(p != row[5])
        kept += 1
        cash += net(p, row[6], bp, f)
    require(kept + blocked + len(omit) == len(rows), "omission totals")
    return dict(omitted=len(omit), sales=kept, blocked=blocked, resized=resized,
                smaller=smaller, net=cash - START)


def fragility(rows, bp, f):
    by_asset = Counter()
    for row in rows:
        by_asset[row[1]] += row[7]
    peak = max([0] + [r[7] for r in rows])
    best_id = next((r[0] for r in rows if peak > 0 and r[7] == peak), None)
    best_asset = min((s for s in by_asset if by_asset[s] > 0),
                     key=lambda s: (-by_asset[s], s), default=None)
    sale = omission(rows, bp, f, {best_id} if best_id is not None else set())
    asset = omission(rows, bp, f, {r[0] for r in rows if r[1] == best_asset})
    return dict(best_id=best_id, best_asset=best_asset, best_sale=peak,
                net_by_asset=dict(by_asset), by_name=dict(Counter(r[1] for r in rows)),
                without_best=sale["net"], without_asset=asset["net"],
                sale_removal=sale, asset_removal=asset)


def statements(rows, a, b, f):
    months = {month(i): Counter() for i in range(a, b, 24)}
    for _, _, entry, exit_, _, p, _, pnl, _ in rows:
        opening, closing = months[month(entry // H)], months[month(exit_ // H)]
        opening["buys"] += 1
        opening["debits"] += p + f
        closing["sales"] += 1
        closing["credits"] += p + f + pnl
        closing["net"] += pnl
    cash = settled = START
    previous_open = 0
    output = []
    for ym, val in months.items():
        cash += val["credits"] - val["debits"]
        prior = settled
        settled += val["net"]
        carried = settled - cash
        previous_open += val["buys"] - val["sales"]
        require(previous_open in (0, 1) and
                (carried == 0 if not previous_open else 420_000 + f <= carried <= LIMIT + f),
                "month reconciliation")
        output.append(dict(month=ym, before=prior, settled=settled, available=cash,
                           open_debit=carried, **{k: val[k] for k in
                                                ("buys", "sales", "debits", "credits", "net")}))
    require(cash == settled and not previous_open, "unsettled final month")
    return output


def risks(tape, rows, bp, f):
    settled = peak = mark_peak = START
    draw = marked_draw = principal_hours = hours = independent = 0
    previous_end = -10**12
    largest = 0
    for d, s, e, sale_, why, p, ratio, pnl, post in rows:
        if d - 168 * H > previous_end:
            independent += 1
            previous_end = sale_
        first, end = e // H, sale_ // H
        held = end - first + (why == "stop")
        require(1 <= held <= 72, "held hours")
        hours += held
        principal_hours += p * held
        largest = max(largest, held)
        opening = tape.bar(s, first)[0]
        for k in range(first, end):
            current = tape.bar(s, k)[3]
            mark = settled + net(p, current / opening, bp, f)
            mark_peak = max(mark_peak, mark)
            marked_draw = max(marked_draw, mark_peak - mark)
        require(post == settled + pnl, "risk path mismatch")
        settled = post
        peak = max(peak, post)
        draw = max(draw, peak - post)
        mark_peak = max(mark_peak, post)
        marked_draw = max(marked_draw, mark_peak - post)
    require(marked_draw >= draw, "drawdown trace")
    return dict(draw=draw, marked_draw=marked_draw, principal_hours=principal_hours,
                risk_hours=hours, longest=largest, disjoint_spans=independent,
                worst_loss=max([0] + [-r[7] for r in rows]))


def account(tape, decisions, a, b, case, rule):
    obj = run(tape, decisions, a, b, case, rule)
    rows = obj["trades"]
    bp, f = CASES[case]
    hold = passive(tape, a, b, bp, f)
    require(hold is not None and not obj["unresolved"] and not obj["reasons"].get("no_entry"),
            "missing observed outcome")
    gross = sum(math.floor(r[5] * r[6]) - r[5] for r in rows)
    fixed = len(rows) * 2 * f
    debits = sum(r[5] + f for r in rows)
    credits = sum(math.floor(r[5] * ((10_000 - bp) / 10_000) ** 2 * r[6]) - f for r in rows)
    observed = statements(rows, a, b, f)
    require(credits - debits == obj["net"] == sum(x["net"] for x in observed), "cash mismatch")
    require(sum(x["credits"] for x in observed) == credits
            and sum(x["debits"] for x in observed) == debits, "payment mismatch")
    require(sum(x["sales"] for x in observed) == len(rows), "sales mismatch")
    obj.update(sol=hold, end=START + obj["net"], gross=gross, fixed=fixed, months=observed,
               proportional=gross - fixed - obj["net"], debits=debits, credits=credits,
               wins=sum(r[7] > 0 for r in rows), stops=obj["reasons"].get("stop", 0),
               extended_lots=sum(ext > 0 for ext, _ in obj["extensions"]),
               extended_steps=sum(ext for ext, _ in obj["extensions"]),
               grace_steps=sum(grace for _, grace in obj["extensions"]),
               smaller=sum(r[5] < LIMIT for r in rows), cash_reference=START,
               **fragility(rows, bp, f), **risks(tape, rows, bp, f))
    return obj


def compare(old, new):
    """Attribute differences in dollars, keeping displaced and extra trades visible."""
    left = {(r[0], r[1]): r for r in old["trades"]}
    right = {(r[0], r[1]): r for r in new["trades"]}
    timeline = list(zip(new["trades"], new["extensions"], strict=True))
    groups, pairs = defaultdict(Counter), []
    for key in sorted(left.keys() | right.keys()):
        x, y = left.get(key), right.get(key)
        holder = None
        if x and y:
            group = "common" if x[3] == y[3] and x[6] == y[6] else "changed_sale"
        elif x:
            group = "other_baseline_only"
            for r, (extended, _) in timeline:
                if r[0] < x[0] <= r[3]:
                    holder = r[0]
                    if extended and x[0] > r[2] + 24 * H:
                        group = "blocked_same" if r[1] == x[1] else "blocked_other"
                    break
        else:
            group = "persist_only"
        v = groups[group]
        v["count"] += 1
        v["baseline"] += x[7] if x else 0
        v["persist"] += y[7] if y else 0
        v["delta"] += (y[7] if y else 0) - (x[7] if x else 0)
        pairs.append([key[0], key[1], group, x[7] if x else None, y[7] if y else None, holder])
    saved_fixed = old["fixed"] - new["fixed"]
    saved_variable = old["proportional"] - new["proportional"]
    gross_delta = new["gross"] - old["gross"]
    delta = new["net"] - old["net"]
    require(sum(v["delta"] for v in groups.values()) == delta
            == gross_delta + saved_fixed + saved_variable, "attribution")
    tests = dict(
        pricing=new["unresolved"] is None and not new["reasons"].get("no_entry"),
        funding=new["too_small"] == 0 and not new["sale_removal"]["blocked"]
                and not new["asset_removal"]["blocked"],
        hundred=new["n"] >= 100, cash=new["net"] > 0, sol=new["net"] > new["sol"],
        no_best=new["without_best"] > 0, no_asset=new["without_asset"] > 0,
        fewer=new["n"] < old["n"], cheaper=saved_fixed + saved_variable > 0,
        improved=delta > 0, draw=new["draw"] <= old["draw"],
        marked=new["marked_draw"] <= old["marked_draw"], worst=new["worst_loss"] <= old["worst_loss"],
        exposure=new["principal_hours"] <= old["principal_hours"])
    return dict(groups={k: dict(v) for k, v in groups.items()}, pairs=pairs,
                gross_delta=gross_delta, fixed_saved=saved_fixed, variable_saved=saved_variable,
                charges_saved=saved_fixed + saved_variable, delta=delta, checks=tests,
                pass_all=all(tests.values()))
