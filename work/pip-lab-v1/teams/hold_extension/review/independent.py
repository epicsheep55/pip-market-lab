"""PIP-45 alternative implementation using complete 96-hour intervals and a one-hour audit tail."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TEST = HERE.parent
LAB = TEST.parent.parent
PRIOR = LAB / "teams" / "low_turnover" / "review"
READER = "87f0dc47049178dd275e2fbbaeef71cca207a7f14b385f4870647c59e4501aec"
PLAN = "2003371b741e63e2e53c8abe720352179127e77166c8cef4752ed6da2231f367"
if sha256((PRIOR / "rebuild.py").read_bytes()).hexdigest() != READER:
    raise ValueError("independent archive reader changed")
sys.path.insert(0, str(PRIOR))
from rebuild import (EDGES, FEES, START, Market, bytestring, change, choice, digest, iso,
                     need, passive, stake)


def save(name, content):
    p = HERE / name
    need(p.resolve().parent == HERE)
    if not p.exists():
        with p.open("xb") as stream:
            stream.write(content)
    need(p.read_bytes() == content, "different prior audit " + name)


def windows(g):
    bounds = EDGES[g]
    return dict(full=(bounds[0],bounds[-1]), matched=("2025-02","2026-08"),
                explore=(bounds[0],bounds[1]), validation=(bounds[1],bounds[2]),
                later=(bounds[2],bounds[3]))


def nominations(m, omit):
    # A nomination is known a full hour before its corresponding opening price.
    table = {}
    for t, readings in m.features.items():
        ranked = {name: p for name, p in readings.items() if name != omit}
        table[t] = (len(ranked), choice(ranked))
    return table


def episode(m, table, name, start, end, allow):
    """Read each successive segment in order. Do not reset stop, entry price or principal."""
    op, low = m.series[name]
    basis = op[start]
    need(basis > 0 and start + 96 < end)
    segment = start
    log = []
    def outcome(hour, reason):
        if reason == "missing":
            return hour, reason, None, log
        factor = op[hour] / basis
        return hour, reason, min(.85, factor) if reason == "stop" else factor, log
    while True:
        due = segment + 96
        check_at = due - 1
        need(due < end and check_at % 6 == 0)
        for hour in range(segment, check_at):
            if op[hour] == 0:
                return outcome(hour, "missing")
            if low[hour] <= .85 * basis:
                return outcome(hour, "stop")
        count, candidate = table[check_at]
        request = (allow and count >= 4 and candidate == name and due + 96 < end)
        if allow:
            review = dict(entry=m.when(start), symbol=name, decision=m.when(check_at),
                          due=m.when(due), available=count, leader=candidate,
                          same=candidate==name, room=due+96 < end, approved=request,
                          applied=False, result="exit")
            log.append(review)
        # A sale in this last hour of the old term precedes any effect of the choice.
        if op[check_at] == 0:
            if allow:
                review["result"] = "gap_decision"
            return outcome(check_at, "missing")
        if low[check_at] <= .85 * basis:
            if allow:
                review["result"] = "stop_before_due"
            return outcome(check_at, "stop")
        if op[due] == 0:
            if allow:
                review["result"] = "gap_due"
            return outcome(due, "missing")
        if not request:
            return outcome(due, "time")
        review.update(applied=True, result="carried")
        # The former due hour becomes the first hour of the next segment.
        segment = due


def replay(m, first, end, table, rule, scenario, omit=""):
    bp, fixed = FEES[scenario]
    names = len(m.names) - int(bool(omit))
    cash = peak = START
    through = last_disjoint = -1
    rows, records = [], []
    tally = Counter()
    unpriced = None
    for t in range(first, end, 6):
        count, selected = table[t]
        tally["reviews"] += 1
        tally["missing_histories"] += names-count
        if count < 4:
            tally["no_quorum"] += 1
        elif not selected:
            tally["no_pick"] += 1
        elif t <= through:
            tally["busy"] += 1
        elif t + 97 >= end:
            tally["too_late"] += 1
        elif not (principal := stake(cash, fixed)):
            tally["too_small"] += 1
        elif not m.series[selected][0][t+1]:
            tally["missed_entry"] += 1
        else:
            bought = t+1
            cash -= principal + fixed
            tally["entered"] += 1
            through, reason, factor, checks = episode(m, table, selected, bought, end, rule=="renew")
            records.extend(checks)
            applied = sum(c["applied"] for c in checks)
            if reason == "missing":
                unpriced = dict(decision=m.when(t), open_entry=m.when(bought), open_symbol=selected,
                                unpriced_at=m.when(through), open_stake=principal, renewals=applied)
            else:
                need(0 <= through - bought <= (applied+1)*96)
                if reason == "time":
                    need(through == bought + (applied+1)*96)
                gain = change(principal, factor, bp, fixed, scenario)
                paid = principal + fixed
                received = paid + gain
                raw = floor(principal*factor) - principal
                cash += received
                need(cash >= 0)
                peak = max(peak, cash)
                tally["draw"] = max(tally["draw"], peak-cash)
                if t - 168 > last_disjoint:
                    tally["disjoint"] += 1
                    last_disjoint = through
                tally.update(wins=int(gain>0), sales=1, paid=paid, received=received,
                             raw=raw, friction=raw-gain, stops=int(reason=="stop"),
                             worse_gaps=int(reason=="stop" and factor < .85))
                rows.append(dict(decision=m.when(t), symbol=selected, entry=m.when(bought),
                                 exit=m.when(through), reason=reason, stake=principal,
                                 ratio=round(factor,12), paid=paid, received=received,
                                 raw=raw, friction=raw-gain, net=gain, cash=cash,
                                 renewals=applied, held=through-bought))
        if unpriced and t+6 > through:
            break
    # A gap freezes a path. The just-completed review before the gap remains observable.
    gain = sum(r["net"] for r in rows)
    need(cash == START+gain-(unpriced["open_stake"]+fixed if unpriced else 0))
    tally.update(checks=len(records), requests=sum(x["approved"] for x in records),
                 applied=sum(x["applied"] for x in records))
    return dict(cash=cash, net=None if unpriced else gain, closed_net=gain, missing=unpriced,
                counts=tally, sales=rows, records=records)


def attribution(m, r, scenario):
    bp, fee = FEES[scenario]
    sales = r["sales"]
    net = r["net"]
    per_asset, per_month = Counter(), Counter()
    change_once = []
    for event in sales:
        per_month[iso(event["exit"])[:7]] += event["net"]
        per_asset[event["symbol"]] += event["net"]
        original = delta = None
        if event["renewals"]:
            t = (event["entry"] - m.epoch)//3600
            op = m.series[event["symbol"]][0]
            need(op[t+96] > 0)
            original = change(event["stake"], op[t+96]/op[t], bp, fee, scenario)
            delta = event["net"] - original
            change_once.append(delta)
        event.update(original_net=original, extension_delta=delta)
    def best(items):
        positive = {k: v for k, v in items.items() if v > 0}
        top = max(positive.values(), default=0)
        source = max((k for k, v in positive.items() if v == top), default="")
        return dict(amount=top, positive=sum(positive.values()), name=source,
                    without=net-top if net is not None else None)
    r["concentration"] = dict(sale=best({str(e["exit"]):e["net"] for e in sales}),
                              month=best(per_month), asset=best(per_asset))
    r["symbols"] = len(per_asset)
    r["continued"] = len(change_once)
    r["first_difference"] = sum(change_once)
    r["duration"] = sum(e["held"] for e in sales)
    r["max_duration"] = max((e["held"] for e in sales), default=0)
    r["sale100"] = sales[99]["exit"] if len(sales) >= 100 else None
    r["extended100"] = sum(e["renewals"] for e in sales[:100]) if len(sales) >= 100 else None
    r["approved_but_canceled"] = sum(1 for e in r["records"] if e["approved"] and not e["applied"])
    r["active_unpriced"] = bool(r["missing"] and r["missing"]["renewals"])
    r["priced_continued_delta"] = None if r["active_unpriced"] else sum(change_once)
    need(sum(e["renewals"] for e in sales)+(r["missing"] or {}).get("renewals", 0) == r["counts"]["applied"])


def references(m, start, end, r, case):
    first = r["sales"][0] if r["sales"] else r["missing"]
    sol = next(n for n in m.names if n.startswith("SOLUS"))
    items = {"sol": (sol, start+1, 620000)}
    if first:
        s = first["symbol"] if r["sales"] else first["open_symbol"]
        cash = first["stake"] if r["sales"] else first["open_stake"]
        when = first["entry"] if r["sales"] else first["open_entry"]
        items["first"] = s, (when-m.epoch)//3600, cash
    out = {}
    for ref, (s, i, p) in items.items():
        benchmark = passive(m, s, i, end, p, case)
        missing = next((k for k in range(i, end) if m.series[s][0][k] <= 0), None)
        benchmark["stake"] = p
        benchmark["first_gap"] = None if missing is None else m.when(missing)
        benchmark["endpoint_net"] = benchmark["net"]
        if missing is not None:
            benchmark["net"] = None
        out[ref] = benchmark
    return out


def verified():
    need(digest(TEST/"plan.json") == PLAN)
    s = json.loads((TEST/"plan.json").read_bytes())["sealed"]
    need(s["design"] == digest(TEST/"Protocol.md"))
    need(s["seal_code"] == digest(TEST/"freeze.py"))
    for name, h in s["inputs_relative_to_lab"].items():
        need(digest(LAB/name) == h, name)
    seal = json.loads((TEST/"code.json").read_bytes())["sealed"]
    need(seal["plan"] == PLAN and seal["score"] == digest(TEST/"score.py"))
    return digest(TEST/"code.json")


def all_runs():
    for group in EDGES:
        market = Market(group)
        for omitted in ("",) + market.names:
            signals = nominations(market, omitted)
            for window, (a,b) in windows(group).items():
                left, right = market.index(a), market.index(b)
                for case in FEES:
                    for rule in (("renew",) if omitted else ("fixed", "renew")):
                        result = replay(market, left, right, signals, rule, case, omitted)
                        attribution(market, result, case)
                        if rule=="renew" and not omitted:
                            result["passive"] = references(market, left, right, result, case)
                        key = "|".join((group,window,rule,case,omitted))
                        yield key, result
        del market


def compressed(r):
    agg = {k:v for k,v in r.items() if k not in ("records","sales")}
    for field in ("sales","records"):
        agg[field + "_digest"] = sha256(bytestring(r[field])).hexdigest()
    return agg


if __name__ == "__main__":
    need(sys.version_info[:2] == (3,12))
    source = verified()
    rows = {k:compressed(r) for k, r in all_runs()}
    need(len(rows) == 360)
    data = bytestring(dict(plan=PLAN, reader=READER, code=digest(HERE/"independent.py"),
                           source=source, runs=rows))
    save("independent.json", data)
    print("Independent ledger hashes recorded", len(rows), sha256(data).hexdigest())
