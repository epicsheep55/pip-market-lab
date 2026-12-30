"""Independent event-by-event verification of funded hindsight counts, never selections for trading."""
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay import (ROOT, WINDOWS, CASES, START, TICKET, DAY, checked_file, dates, digest,
                    eligible, encoded, load_prices, plan_decision, require, save)


def calendar(panel, window, mode):
    left, right = WINDOWS[window]
    reviews = {t: plan_decision(panel, t, mode) for t in dates(left, right) if eligible(t, right)}
    events = []
    for opened, review in reviews.items():
        for symbol in review["entrants"]:
            history = panel[symbol]
            entry = history[opened].o
            barrier = Fraction(entry*17, 20)
            today = opened
            while True:
                b = history[today]
                full = today in reviews and symbol not in reviews[today]["keep"]
                if today > opened and (full or b.o <= barrier):
                    value, at_open = b.o, True
                    break
                if b.l <= barrier:
                    value, at_open = barrier, False
                    break
                if today == right:
                    value, at_open = b.c, False
                    break
                today += DAY
            ratio = Fraction(value, entry)
            amounts = {k: int(TICKET * ratio * Fraction(10000-bp, 10000)**2)-TICKET-2*fee
                       for k,(bp,fee) in CASES.items()}
            amounts["relaxed"] = 0
            events.append((opened,symbol,today,at_open,amounts))
    return events


def simplify(front):
    # For equal occupancy and blocks, remove histories weakly worse in both coordinates.
    reduced = {}
    for state, possibilities in front.items():
        best = -1
        kept = []
        for n, settled in sorted(possibilities, reverse=True):
            if settled > best:
                kept.append((n,settled))
                best = settled
        reduced[state] = kept
    return reduced


def solve(events, case, certificate=None):
    debit = 0 if case == "relaxed" else TICKET + 2*CASES[case][1]
    first = {((), ()): [(0,START)]}
    last_day = None
    selected = []
    peak = 1
    for i,(day,ticker,_,_,_) in enumerate(events):
        if day != last_day:
            after = defaultdict(list)
            for (open_ids, _), pairs in first.items():
                held = []
                forbidden = []
                delta = 0
                for item in open_ids:
                    _, name, exit_date, at_open, net = events[item]
                    if exit_date < day or (exit_date == day and at_open):
                        delta += net[case]
                        if exit_date == day:
                            forbidden.append(name)
                    else:
                        held.append(item)
                        forbidden.append(name)
                key = tuple(held),tuple(sorted(forbidden))
                after[key].extend((count, money+delta) for count,money in pairs)
            first = simplify(after)
            last_day = day
        required = certificate is not None and (str(day),ticker) in certificate
        if certificate is not None and not required:
            continue
        if required:
            selected.append((str(day),ticker))
        result = defaultdict(list)
        for (live, forbidden), pairs in first.items():
            if not required:
                result[live,forbidden].extend(pairs)
            if len(live) == 3 or ticker in forbidden:
                continue
            on_buy = (live+(i,),tuple(sorted((*forbidden,ticker))))
            for count,money in pairs:
                free = money - len(live)*debit
                if debit <= min(free,820000,money//10):
                    result[on_buy].append((count+1,money))
        first = simplify(result)
        require(bool(first), "No feasible state for a required purchase")
        peak = max(peak,sum(map(len,first.values())))
    if certificate is not None:
        require(selected == certificate)
    answer = max(count for pairs in first.values() for count,_ in pairs)
    return answer, peak


def run():
    base = ROOT/"counterexample"
    primary = "ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb"
    outputs = json.loads(checked_file(ROOT/"Computed.json",primary))
    freeze = json.loads(checked_file(ROOT/"Freeze.json", outputs["freeze"]))
    checked_file(ROOT/"replay.py", freeze["method"])
    bounds = json.loads((base/"Bounds.json").read_bytes())
    witness = json.loads((base/"Funded.json").read_bytes())
    panel = load_prices()
    receipt = dict(primary=primary, method=digest(Path(__file__).read_bytes()),
                   scope=digest((ROOT/"Capacity.md").read_bytes()), results={},
                   earlier_checks={x:digest((base/x).read_bytes()) for x in ("Bounds.json","Funded.json")})
    for window in WINDOWS:
        for mode in ("Absolute","Relative","Keep"):
            key = ("earlier" if window == "early" else "later") + "/" + mode
            possible = calendar(panel,window,mode)
            for case in ("relaxed","standard","stress"):
                result, peak = solve(possible,case)
                check = bounds["capacity"][key]["max_sales"]
                if case != "relaxed":
                    claim = witness["limits"][key+"/"+case]
                    check = claim["count"]
                    chosen = [tuple(pair) for pair in claim["evidence"]]
                    require(len(chosen) == check == solve(possible,case,chosen)[0])
                require(result == check, "Different maxima "+key+"/"+case)
                entry = dict(ceiling=result, proposed=len(possible), peak_states=peak,
                             certificate_verified=case != "relaxed")
                receipt["results"][window+"/"+case+"/"+mode] = entry
                print(window,case,mode,result,flush=True)
    print(save("Capacity.json",encoded(receipt)))


if __name__ == "__main__":
    require(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    run()
