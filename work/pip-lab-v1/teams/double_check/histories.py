"""Read fixed choices, verify supported prices and reproduce standard cash movements."""
from collections import defaultdict, Counter
import csv
from dataclasses import replace
from datetime import datetime, UTC
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from freeze import LAB, load, require
from settled import START, HOUR, FIXED, Bars, Lot, measure, ym, instant, original_ratio, price_net, ticket

BOOK = LAB / "teams/growing_book"
SEASONS = ("validation", "later")
ROLES = range(1,13)


def check_csv(record, **fields):
    for field, value in fields.items():
        expected = "" if value is None else str(value)
        require(record[field] == expected, (field, expected, record[field]))


def selected(item):
    return item["cost"]=="standard" and item["policy"]=="Monthly" and item["sizing"]=="Growth"


def records(name, test):
    by_window = defaultdict(list)
    with (BOOK/name).open(newline="",encoding="utf-8-sig") as fp:
        for row in csv.DictReader(fp):
            if test(row):
                by_window[row["group"],row["phase"]].append(row)
    return by_window


def validate_choices(archive, group, phase, choices, recorded, start, right):
    # The first selection may use earlier evidence but never earlier profits.
    previous = {"validation":"explore", "later":"validation"}[phase]
    require(len(choices)==6 and len(recorded)==72, "selector count")
    records_by_key = {(r["month"],int(r["role"])):r for r in recorded}
    require(len(records_by_key)==len(recorded), "duplicate score")
    for month in sorted(choices):
        cutoff = instant(month)
        month_before = ym(cutoff - 1)
        begin = instant(month_before)
        source = previous if cutoff==start else phase
        require(start <= cutoff < right, "selector month")
        eligible = []
        for role in ROLES:
            book = archive[f"{group}/{source}/{role:02}"]
            known = [ev for ev in book["events"] if ev["observed"]+HOUR < cutoff]
            earlier = [ev for ev in known if ev["net"] is not None and ev["observed"] >= begin]
            missing = any(ev["kind"]=="unpriced" for ev in known)
            complete = book["earliest"] <= begin and book["right"] >= cutoff and not missing
            known_net = sum(ev["net"] for ev in earlier)
            score = known_net if complete else None
            if score is not None and score > 0:
                eligible.append((-score, role))
            check_csv(records_by_key[month,role], source_phase=source, prior_month=month_before, chosen=int(choices[month]==role),
                      known_net=known_net, score=score, closed=len(earlier),
                      latest_known=max((e["observed"]+HOUR for e in earlier), default=None))
        require(choices[month] == (min(eligible)[1] if eligible else 0), "prior-month role")


def native_path(prices, group, phase, role, plan, base, prior, account, start, right, sol):
    duration = plan["hours"][role-1]
    require((base["duration"],base["id"],base["label"])==(duration,role,plan["arms"][role-1]), "original ID")
    original, = (x for x in base["outcomes"] if x["scenario"]=="standard" and x["phase"]==phase)
    require((original["id"],original["group"],original["bps"],original["fee"])==(role,group,20,FIXED),"original terms")
    require((instant(original["start"]),instant(original["end"]))==(start,right), "original window")
    require(original["hold_sol"] is None and sol is None or original["hold_sol"] + START == sol,"SOL")
    lots, settled_rows = [], []
    balance = START
    interruption = None
    for ev, record in zip(account["events"], prior["rows"], strict=True):
        decision, symbol = ev["decision"], ev["symbol"]
        require(decision % (6*HOUR) == 0 and start<=decision and decision+(1+duration)*HOUR < right, "clock")
        require(ev["entry"]==decision+HOUR, "delay")
        size, status = ticket(balance, False)
        require(size==ev["native"] and status=="allow", "stake")
        kind, observed, ratio = original_ratio(prices, symbol, decision, duration)
        net = None if ratio is None else price_net(size,ratio)
        require((ev["kind"],ev["observed"],ev["ratio"],ev["net"])==(kind,observed,ratio,net),"price verification")
        code = {"no_entry":"canceled","unpriced":"unresolved"}.get(kind,kind)
        require(record[:6]==[decision,symbol,size,code,observed,net], "prior bound entries")
        lot = Lot(decision,symbol,size,role,observed,kind,ratio,net)
        lots.append(lot)
        if lot.closed:
            balance += net
            settled_rows.append([decision,symbol,decision+HOUR,observed,kind,size,round(ratio,12),net,balance])
        elif kind=="unpriced":
            interruption = dict(decision=decision,asset=symbol,entry=decision+HOUR,unknown=observed,size=size)
    require(original["trades"]==settled_rows and original["unresolved"]==interruption, "full ledger")
    stats, detail = measure(start,right,lots,sol)
    require(stats["n"]==original["n"]==prior["closed"] and stats["draw"]==original["draw"],"native totals")
    require(stats["prefix"]==START+original["closed_net"], "known total")
    require(stats["end"]==(None if original["net"] is None else START+original["net"]),"final net")
    require(stats["canceled"]==prior["canceled"]==original["audit"].get("no_entry",0), "canceled")
    require(prior["unresolved"]==int(interruption is not None) and prior["prefix"]==detail["strict"]["n"],"prefix")
    require((prior["status"]=="COMPLETE")==(detail["gap"] is None),"strict coverage")
    detail["name"] = base["label"]
    detail["too_small"] = original["audit"].get("too_small",0)
    return stats, detail, lots


def resized_path(start,right,roles,events,sol,rows,positions,expected):
    opportunities = {(z.role,z.decision):z for z in events}
    interruptions = {z.role:z.when for z in events if z.kind=="unpriced"}
    seen, complete = [], []
    balance, free, holding = START, START, None
    blocked, unsupported = False, None
    positions_iter = iter(positions)
    actions = Counter()
    for current, row in zip(range(start,right,6*HOUR),rows,strict=True):
        if holding and holding.when < current and not blocked:
            if holding.closed:
                balance += holding.net
                free = balance
                holding = None
            else:
                blocked = True
        active = roles[ym(current)]
        prior = opportunities.get((active,current))
        unavailable = active in interruptions and interruptions[active] + HOUR <= current
        check_csv(row,month=ym(current),decision=current,role=active,scheduled=int(prior is not None),
                  symbol=prior.symbol if prior else None,held_role=holding.role if holding else None,
                  source_unavailable=int(unavailable),prior_settled=None if blocked else balance, free_before=None if blocked else free)
        ask = None
        if blocked:
            action = "halted"
        elif active==0:
            action = "cash"
        elif holding:
            action = "occupied" if prior is None else "overlap"
        elif unavailable:
            action, blocked, unsupported = "censored", True, current
        elif prior is None:
            action = "no_start"
        else:
            ask, action = ticket(balance, True)
            if action == "allow":
                change = price_net(ask,prior.ratio) if prior.closed else None
                event = replace(prior,stake=ask,net=change)
                seen.append(event)
                if event.kind=="no_entry":
                    action = "no_entry"
                else:
                    action = "bought"
                    holding = event
                    free -= ask+FIXED
                    pos = next(positions_iter)
                    check_csv(pos,role=active,decision=current,symbol=event.symbol,entry=current+HOUR,observed=event.when,
                              kind=event.kind,stake=ask,settled_before=balance,fee=FIXED,debit=ask+FIXED,available_open=free,
                              net=change,settled_after=balance+change if event.closed else None)
                    if event.closed:
                        require(float(pos["ratio"])==event.ratio, "growth price")
                        check_csv(pos,credit=ask+change+2*FIXED,receipt=ask+change+FIXED)
                        complete.append(event)
        check_csv(row,action=action,request=ask)
        actions[action] += 1
    require(next(positions_iter,None) is None and dict(actions)==expected["actions"],"Growth reviews")
    stats, detail = measure(start,right,seen,sol,unsupported)
    require(stats["n"]==len(complete)==expected["sales"] and stats["peak"]==expected["peak"],"Growth total")
    require((stats["end"],stats["prefix"],stats["draw"])==(expected["final"],START+expected["booked"],expected["drawdown"]), "Growth endpoint")
    require(stats["unknown"]==(expected["unresolved"]["time"] if expected["unresolved"] else None),"Growth gap")
    require(detail["outside_cash"]==expected["available"] and detail["outside_cash"]-detail["reserved_sale_fee"]==expected["outside_after_reserve"], "Growth outside")
    require(detail["stake_min"]==expected["stake_min"] and detail["stake_max"]==expected["stake_max"],"Growth range")
    detail["name"] = "Monthly Growth"
    detail["too_small"] = expected["rejected"]
    detail["funding_reviews"] = len(rows)
    return stats,detail


def histories():
    plan = load(LAB / "protocol.json")["data"]
    require(plan["start"]==START and plan["scenarios"][0]==["standard",20,FIXED], "money")
    arms = {i:load(LAB / f"run01/arm-{i:02}.json")["books"] for i in ROLES}
    bounds = load(LAB / "teams/skip_ceiling/Bounds.json")
    calendar = load(BOOK / "Calendars.json")["calendars"]
    choices = load(BOOK / "Choices.json")
    controls = load(BOOK / "Controls.json")
    accounts = {(r["group"],r["phase"]):r for r in load(BOOK / "Accounts.json") if selected(r)}
    positions, reviews = (records(n,selected) for n in ("Positions.csv","Reviews.csv"))
    scores = records("Scores.csv",lambda _:True)
    all_stats = {}
    all_info = {}
    for group in ("majors","solana"):
        prices = Bars(group)
        for idx, phase in enumerate(SEASONS,1):
            start,right = map(instant,plan["periods"][group][idx:idx+2])
            sol = prices.buy_hold(start,right)
            require(controls[f"{group}/{phase}/standard"]["sol_final"] == sol, "passive control")
            lots = []
            for role in ROLES:
                key = f"{group}|{role}|{phase}"
                account = calendar[f"{group}/{phase}/{role:02}"]
                stats, detail, events = native_path(prices,group,phase,role,plan,arms[role][group],bounds[key],account,start,right,sol)
                lots.extend(events)
                all_stats[key], all_info[key] = stats,detail
            roles = choices[f"{group}/{phase}"]
            pair = group,phase
            validate_choices(calendar,group,phase,roles,scores[pair],start,right)
            key = f"{group}|growth|{phase}"
            all_stats[key], all_info[key] = resized_path(start,right,roles,lots,sol,reviews[pair],positions[pair],accounts[pair])
    require(len(all_stats)==52 and len(bounds)==48, "family count")
    return all_stats, all_info
