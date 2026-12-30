"""A single chronological Growth account. One open position, six prior-month choices."""
from collections import Counter
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import (HERE, PHASES, GROUPS, TICKET, HOUR, START, RATES, PLAN, encoded, file,
                     month, month_shift, require, runtime, save, sha, table, timestamp, value, lock)

CALENDARS = "690b3c02b6f29062dd7b21a43bf9bf4eb3b7ec60dc5c88ab891c22322e32d51d"
COVERAGE = "d5158b30f1cdb761d2b6777c26f77239483fb3690de8cbc686e5ee57c15b93fa"
POLICIES = ("Monthly", "Role11", "Matched11")
SIZES = ("Growth", "Flat")
ROLES = tuple(range(1,13))


def score(book, left, cutoff):
    """Use only reported outcomes. First available hour must be strictly earlier than cutoff."""
    require(left < cutoff)
    observed = []
    pending = boundary = no_entry = earlier_opens = 0
    gap = None
    for e in book["events"]:
        if e["decision"] >= cutoff:
            continue
        available = e["observed"] + HOUR
        if available >= cutoff:
            pending += 1
            boundary += int(available == cutoff)
            continue
        if e["kind"] == "unpriced":
            gap = e["observed"]
            continue
        if e["observed"] < left:
            continue
        if e["kind"] == "no_entry":
            no_entry += 1
            continue
        require(e["kind"] in ("time", "stop") and type(e["net"]) is int)
        observed.append(e)
        earlier_opens += int(e["decision"] < left)
    total = sum(r["net"] for r in observed)
    reason = ("outside" if book["earliest"] > left or book["right"] < cutoff else
              "missing" if gap is not None else "idle" if not observed else
              "positive" if total > 0 else "nonpositive")
    return dict(status=reason, score=None if reason in ("outside","missing") else total,
                known_net=total, closed=len(observed), pending=pending, boundary=boundary,
                earlier_opens=earlier_opens, no_entry=no_entry, gap=gap,
                latest_known=max((r["observed"]+HOUR for r in observed),default=None))


def winner(scores):
    available = [r for r in scores if scores[r]["score"] is not None and scores[r]["score"] > 0]
    return min(available,key=lambda i:(-scores[i]["score"],i),default=0)


def selection(archive, group, phase):
    clock = archive["controls"][group+"/"+phase]
    require(month_shift(clock["left"],6) == clock["right"])
    roles, scores = {}, []
    for i in range(6):
        current = month_shift(clock["left"],i)
        previous = month_shift(current,-1)
        source = PHASES[PHASES.index(phase)-1] if i == 0 else phase
        by_role = {}
        for role in ROLES:
            paper = archive["calendars"][f"{group}/{source}/{role:02}"]
            by_role[role] = score(paper,timestamp(previous),timestamp(current))
        roles[current] = winner(by_role)
        for r, v in by_role.items():
            scores.append(dict(group=group,phase=phase,month=current,source_phase=source,
                               prior_month=previous,role=r,chosen=int(r==roles[current]),**v))
    return roles,scores


def ticket(balance, sizing):
    require(type(balance) is int and balance >= 0 and sizing in SIZES)
    if sizing == "Flat":
        return TICKET
    return (balance*62//(800*10000))*10000


def admission(balance, free, sizing, cost):
    amount = ticket(balance,sizing)
    total = amount+2*RATES[cost][1]
    if amount < 420_000:
        return "minimum",amount
    if total > min(balance//10,free):
        return "limit",amount
    return "allow",amount


def active_roles(roles, policy):
    require(policy in POLICIES)
    if policy == "Monthly":
        return roles.copy()
    return {m:11 if policy == "Role11" or r else 0 for m,r in roles.items()}


def changes(plan):
    ordered = [plan[m] for m in sorted(plan)]
    pairs = list(zip(ordered,ordered[1:]))
    return dict(switches=sum(a!=b for a,b in pairs),
                direct_switches=sum(a!=0 and b!=0 and a!=b for a,b in pairs),
                to_cash=sum(a!=0 and b==0 for a,b in pairs),
                from_cash=sum(a==0 and b!=0 for a,b in pairs),
                cash_months=ordered.count(0))


def event_index(archive, group, phase, roles):
    events, gaps = {}, {}
    for role in sorted(set(roles.values())-{0}):
        book = archive["calendars"][f"{group}/{phase}/{role:02}"]
        for e in book["events"]:
            key = role,e["decision"]
            require(key not in events and e["decision"] % (6*HOUR) == 0)
            require(e["entry"]==e["decision"]+HOUR and e["entry"]<=e["observed"]<book["right"])
            require(role not in gaps)
            events[key] = e
            if e["kind"] == "unpriced":
                gaps[role] = e["observed"]
    return events,gaps


def overlap_hours(position, left, right):
    # Exposure includes the entry and final priced bins, never a missing bar.
    end = position["observed"] + (0 if position["kind"]=="unpriced" else HOUR)
    return max(0,min(end,right)-max(position["entry"],left))//HOUR


def monthly(key, plan, orders, reviews, loss):
    rows = []
    booked = START
    free = START
    for label in sorted(plan):
        left, right = timestamp(label),timestamp(month_shift(label,1))
        openings = [r for r in orders if left <= r["entry"] < right]
        sales = [r for r in orders if r["net"] is not None and left <= r["observed"] < right]
        before = booked
        paid = sum(r["debit"] for r in openings)
        receipts = sum(r["receipt"] for r in sales)
        delta = sum(r["net"] for r in sales)
        booked += delta
        free += receipts-paid
        unknown = bool(loss and loss["time"] < right)
        ongoing = [o for o in orders if o["entry"] < right and
                   (o["kind"]=="unpriced" or o["observed"] >= right)]
        require(len(ongoing)<=1 and free+sum(o["debit"] for o in ongoing) == booked)
        status = "unknown" if unknown else "loss" if delta<0 else "gain" if delta>0 else "flat"
        rows.append(dict(**key,month=label,role=plan[label],status=status,
            opening_settled=None if loss and loss["time"]<left else before,
            purchases=len(openings),sales=len(sales),known_net=delta,net=None if unknown else delta,
            ending_settled=None if unknown else booked,available=None if unknown else free,
            debits=paid,receipts=receipts,open_at_end=len(ongoing),
            carried_role=ongoing[0]["role"] if ongoing else None,
            from_prior_month=sum(o["entry"] < left for o in sales),
            exposed_hours=sum(overlap_hours(o,left,right) for o in orders),
            blocked=sum(r["action"] in ("minimum","limit") for r in reviews if r["month"]==label)))
    return rows


def simulate(archives, group, phase, roles, policy, sizing, cost):
    plan = active_roles(roles,policy)
    key = dict(group=group,phase=phase,policy=policy,sizing=sizing,cost=cost)
    ctl = archives["controls"][group+"/"+phase]
    start, right = timestamp(ctl["left"]), timestamp(ctl["right"])
    tape, gaps = event_index(archives,group,phase,plan)
    fee = RATES[cost][1]
    settled = free = peak = START
    worst = pct = 0
    holding = None
    loss = None
    reviews, orders = [], []

    def settle_before(now):
        nonlocal holding, loss, settled, free, peak, worst, pct
        if holding is None or loss:
            return
        event, record = holding
        # No information from an exit at the current decision hour may free its slot.
        if event["observed"] >= now:
            return
        record["kind"] = event["kind"]
        record["observed"] = event["observed"]
        if event["kind"] == "unpriced":
            loss = dict(kind="open_position",time=event["observed"],role=record["role"],
                        symbol=event["symbol"],entry=event["entry"],stake=record["stake"])
            return
        gross,credit,net = value(record["stake"],event["ratio"],cost)
        free += credit-fee
        settled += net
        require(free==settled and free>=0)
        record.update(ratio=event["ratio"],gross=gross,fees=gross-net,credit=credit,receipt=credit-fee,
                      net=net,settled_after=settled)
        peak = max(peak,settled)
        worst = max(worst,peak-settled)
        pct = max(pct,100*(peak-settled)/peak)
        holding = None

    for decision in range(start,right,6*HOUR):
        settle_before(decision)
        label = month(decision)
        role = plan[label]
        event = tape.get((role,decision))
        open_role = holding[1]["role"] if holding else None
        busy = bool(holding)
        missing_source = role in gaps and gaps[role]+HOUR <= decision
        request = None
        review = dict(**key,month=label,decision=decision,role=role,
                      scheduled=int(event is not None),symbol=event["symbol"] if event else None,
                      held_role=open_role,source_unavailable=int(missing_source),
                      prior_settled=settled if not loss else None,free_before=free if not loss else None)
        if loss:
            action = "halted"
        elif role == 0:
            action = "cash"
        elif busy:
            action = "overlap" if event else "occupied"
        elif missing_source:
            loss = dict(kind="source_censored",time=decision,role=role,original_gap=gaps[role])
            action = "censored"
        elif event is None:
            action = "no_start"
        else:
            status, request = admission(settled,free,sizing,cost)
            if status != "allow":
                action = status
            elif event["kind"] == "no_entry":
                action = "no_entry"
            else:
                action = "bought"
                before = free
                free -= request+fee
                require(settled==before and free>=fee)
                order = dict(**key,role=role,decision=decision,symbol=event["symbol"],
                             entry=event["entry"],observed=None,kind=None,stake=request,
                             settled_before=settled,fee=fee,debit=request+fee,available_open=free,
                             ratio=None,gross=None,fees=None,credit=None,receipt=None,
                             net=None,settled_after=None)
                holding = (event,order)
                orders.append(order)
        reviews.append(dict(**review,request=request,action=action))
    settle_before(right)
    require((not holding) or (loss and loss["kind"] == "open_position"))
    require(all(o["observed"] is not None for o in orders))
    require(all(a["observed"]<b["decision"] for a,b in zip(orders,orders[1:])))
    require(len({o["decision"] for o in orders}) == len(orders))
    closed = [o for o in orders if o["net"] is not None]
    debits = sum(o["debit"] for o in orders)
    receipts = sum(o["receipt"] for o in closed)
    require(START+receipts-debits == free)
    net = sum(o["net"] for o in closed)
    require(START+net == settled and (loss or free==settled))
    names = Counter()
    for o in closed:
        names[o["symbol"]] += o["net"]
    months = monthly(key,plan,orders,reviews,loss)
    require(sum(m["known_net"] for m in months) == net)
    actions = Counter(v["action"] for v in reviews)
    summary = dict(**key,complete=loss is None,final=settled if not loss else None,
        net=net if not loss else None,booked=net,available=free,unresolved=loss,
        missing=len(orders)-len(closed),source_censored=actions["censored"],
        outside_after_reserve=free-(fee if holding else 0),paid=debits,closed_credits=receipts,
        gross=sum(o["gross"] for o in closed),fees=sum(o["fees"] for o in closed),
        purchases=len(orders),sales=len(closed),wins=sum(o["net"]>0 for o in closed),
        stop_sales=sum(o["kind"]=="stop" for o in closed),
        stake_min=min((o["stake"] for o in orders),default=None),
        stake_max=max((o["stake"] for o in orders),default=None),
        stakes_above_62=sum(o["stake"]>TICKET for o in orders),
        stakes_below_62=sum(o["stake"]<TICKET for o in orders),
        stake_total=sum(o["stake"] for o in orders),count_by_asset=dict(Counter(o["symbol"] for o in closed)),
        per_asset=dict(names),distinct=len(names),reviews=len(reviews),actions=dict(actions),
        scheduled=sum(r["scheduled"] for r in reviews),rejected=actions["minimum"]+actions["limit"],
        peak=peak,drawdown=worst,drawdown_pct=round(pct,9),
        without_best=None if loss else net-max([0]+[o["net"] for o in closed]),
        without_asset=None if loss else net-max([0]+list(names.values())),
        without_month=None if loss else net-max([0]+[m["known_net"] for m in months]),
        winning_months=sum(m["status"]=="gain" for m in months),
        losing_months=sum(m["status"]=="loss" for m in months),
        flat_months=sum(m["status"]=="flat" for m in months),
        unknown_months=sum(m["status"]=="unknown" for m in months),
        exposed_hours=sum(m["exposed_hours"] for m in months),
        span_hours=(right-start)//HOUR,cross_month_sales=sum(m["from_prior_month"] for m in months),
        months=months,**changes(plan))
    require(summary["gross"]-summary["fees"] == net)
    require(summary["switches"] == summary["to_cash"]+summary["from_cash"]+summary["direct_switches"])
    require(summary["winning_months"]+summary["losing_months"]+summary["flat_months"]+summary["unknown_months"]==len(plan))
    return summary,orders,reviews


def pairing(bigger, baseline):
    """Partition a complete observed difference by matching dated opportunities."""
    a,left,_ = bigger
    b,right,_ = baseline
    if not a["complete"] or not b["complete"]:
        return None
    def index(positions):
        keyed = {(x["symbol"],x["decision"],x["entry"],x["observed"],x["kind"]):x for x in positions}
        require(len(keyed)==len(positions))
        return keyed
    growth,flat = index(left),index(right)
    both = growth.keys() & flat.keys()
    x = growth.keys() - flat.keys()
    y = flat.keys() - growth.keys()
    common = sum(growth[k]["net"]-flat[k]["net"] for k in both)
    plus = sum(growth[k]["net"] for k in x)
    less = -sum(flat[k]["net"] for k in y)
    require(common+plus+less == a["net"]-b["net"])
    return dict(net=common+plus+less,shared=len(both),left_only=len(x),right_only=len(y),
                shared_net=common,left_net=plus,avoided_right_net=less,
                shared_larger=sum(growth[k]["stake"]>flat[k]["stake"] for k in both),
                shared_smaller=sum(growth[k]["stake"]<flat[k]["stake"] for k in both))


def effects(results):
    sizing = {p:pairing(results[p,"Growth"],results[p,"Flat"]) for p in POLICIES}
    role = {s:pairing(results["Monthly",s],results["Matched11",s]) for s in SIZES}
    timing = {s:pairing(results["Matched11",s],results["Role11",s]) for s in SIZES}
    total = pairing(results["Monthly","Growth"],results["Role11","Flat"])
    pieces = (sizing["Monthly"],role["Flat"],timing["Flat"])
    full = None
    if total is not None and None not in pieces:
        require(sum(p["net"] for p in pieces) == total["net"])
        full = dict(total=total["net"],sizing=pieces[0]["net"],roles=pieces[1]["net"],timing=pieces[2]["net"])
    return dict(sizing=sizing,role_change=role,active_months=timing,
                monthly_growth_less_always_flat=total,bridge=full)


def controls(source, group, phase, cost):
    s = source["controls"][group+"/"+phase]
    ratio = s["ratio"]
    gross, _, net = value(TICKET,ratio,cost) if ratio is not None else (None,None,None)
    return dict(cash=START,sol_net=net,sol_final=None if net is None else START+net,
                sol_gross=gross,sol_costs=None if net is None else gross-net,
                entry=timestamp(s["left"])+HOUR, exit=timestamp(s["right"])-HOUR,
                entry_price=s["first"], exit_price=s["last"], symbol=s["symbol"], stake=TICKET)


def gates(results, passive, phase, cost):
    a = results["Monthly","Growth"][0]
    bases = dict(cash=0,sol=passive["sol_net"],flat=results["Monthly","Flat"][0]["net"],
                 matched11=results["Matched11","Growth"][0]["net"],
                 role11=results["Role11","Growth"][0]["net"])
    diffs = {k:(None if n is None or a["net"] is None else a["net"]-n) for k,n in bases.items()}
    failed = [k for k,v in diffs.items() if v is not None and v <= 0]
    unknown = [k for k,v in diffs.items() if v is None]
    if not a["complete"]:
        unknown.append("monthly")
    for k in ("without_best","without_asset"):
        if a[k] is None:
            unknown.append(k)
        elif a[k]<=0:
            failed.append(k)
    if phase == "later" and a["sales"] < 100:
        failed.append("sales")
    return dict(differences=diffs,failed=failed,unknown=unknown,
                passed=not(failed or unknown),sensitivity_only=cost=="lower")


def overlap(rows):
    exposure, starts = {},{}
    for r in rows:
        if r["symbol"][:-4] != "SOL":
            continue
        key = r["policy"],r["sizing"],r["cost"],r["group"],r["phase"]
        paid = starts.setdefault(key,set())
        paid.add(r["decision"])
        end = r["observed"] if r["kind"]=="unpriced" else r["observed"]+HOUR
        exposure.setdefault(key,set()).update(range(r["entry"],end,HOUR))
    found = {}
    for policy in POLICIES:
        for size in SIZES:
            for case in RATES:
                for a in PHASES[1:]:
                    for b in PHASES[1:]:
                        k1 = (policy,size,case,"majors",a)
                        k2 = (policy,size,case,"solana",b)
                        bins = exposure.get(k1,set()) & exposure.get(k2,set())
                        shared = starts.get(k1,set()) & starts.get(k2,set())
                        found["/".join((policy,size,case,a,b))] = dict(common_priced_hours=len(bins),
                                                                      same_starts=sorted(shared))
    return found


def run():
    raw = json.loads(file(HERE/"Calendars.json",CALENDARS))
    require(raw["plan"] == PLAN)
    scores, accounts, positions, reviews, months = [],[],[],[],[]
    selections, passive, data, tests = {},{},{},{}
    for group in GROUPS:
        for phase in PHASES[1:]:
            w = group+"/"+phase
            roles, points = selection(raw,group,phase)
            selections[w] = roles
            scores.extend(points)
            for cost in RATES:
                k = w+"/"+cost
                results = {}
                for policy in POLICIES:
                    for size in SIZES:
                        book = simulate(raw,group,phase,roles,policy,size,cost)
                        results[policy,size] = book
                        summary, orders, daily = book
                        accounts.append(summary)
                        months.extend(summary["months"])
                        positions.extend(orders)
                        reviews.extend(daily)
                passive[k] = controls(raw,group,phase,cost)
                data[k] = effects(results)
                tests[k] = gates(results,passive[k],phase,cost)
    require(len(scores)==288 and len(accounts)==72 and len(months)==432)
    details = dict(accounts=len(accounts), scored_role_months=len(scores), account_months=len(months),
                   reviews=len(reviews), positions=len(positions),
                   closed=sum(r["net"] is not None for r in positions),
                   missing_purchases=sum(x["missing"] for x in accounts),
                   missing_schedules=sum(x["source_censored"] for x in accounts),
                   roles=raw["labels"], tested=tests,
                   passed=all(x["passed"] for x in tests.values() if not x["sensitivity_only"]))
    return {"Scores.csv":table(scores),"Choices.json":encoded(selections),
            "Accounts.json":encoded(accounts),"Positions.csv":table(positions),
            "Reviews.csv":table(reviews),"Months.csv":table(months),
            "Controls.json":encoded(passive),"Attribution.json":encoded(data),
            "Overlap.json":encoded(overlap(positions)),"Tests.json":encoded(details)}


def freeze():
    file(HERE/"Plan.md",PLAN)
    file(HERE/"Coverage.md",COVERAGE)
    file(HERE/"SourceLock.json",sha(lock()))
    file(HERE/"Calendars.json",CALENDARS)
    return encoded(dict(plan=PLAN,coverage=COVERAGE,source_lock=sha(lock()),
                        calendars=CALENDARS,method=sha(Path(__file__).read_bytes())))


if __name__ == "__main__":
    runtime()
    require(sys.argv[1:] in (["lock"],["run"]))
    if sys.argv[1] == "lock":
        print(save("Freeze.json",freeze()))
    else:
        file(HERE/"Freeze.json",sha(freeze()))
        artifacts = run()
        files = {k:save(k,v) for k,v in artifacts.items()}
        print(save("Computed.json",encoded(dict(freeze=sha(freeze()),files=files))))
        print(json.loads(artifacts["Choices.json"]))
        for item in json.loads(artifacts["Accounts.json"]):
            if item["policy"]=="Monthly":
                print(*(item[k] for k in ("group","phase","cost","sizing","sales","net",
                      "gross","fees","stake_min","stake_max","losing_months","cross_month_sales")))
