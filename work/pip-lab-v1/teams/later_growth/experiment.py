"""PIP-201 sealed chronological extension. New prices require explicit manifest and lock digests."""
from collections import Counter
import csv
from io import StringIO
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import (HERE, LAB, PRIOR, PLAN, STUDY, CLOSED, GROUP, EXTENSION, MONTHS, LEFT, RIGHT,
                    SYMBOLS, LOOKBACK, HOUR, stamp, shift, old, policy, encoded, previous,
                    require, read, save, sha, decode, MemoryTape, slice_of, original, extension)

FIXTURE = "b4b54cf5a768c26baf929cd34059338551f5334039a59bfa7fb7ba4dcc59aa0f"
ROLES = policy.ROLES
CASES = old.RATES
PERIODS = {"explore":("2024-08","2025-08"),"validation":("2025-08","2026-02"),
           "later":("2026-02","2026-08"),"extension":(LEFT,RIGHT)}
PRECEDING = {"validation":"explore","later":"validation","extension":"later"}


def features(history,tape):
    block = b"".join(history["features"].features(tape,history["mood"]))
    data = [decode(row) for row in block.splitlines()]
    require([i for i,_,_ in data]==list(range(LOOKBACK,tape.n,6)))
    for i,mood,values in data:
        t = tape.start+i*HOUR
        require(mood==history["mood"].get(t//86400*86400-86400) and len(values)==7)
        require(all(x is not None for x in values),"incomplete features")
    return data,sha(block)


def instrument(tape,phase):
    left,right = PERIODS[phase]
    j = SYMBOLS.index("SOLUSDT")
    a = (stamp(left)-tape.start)//HOUR + 1
    b = (stamp(right)-tape.start)//HOUR - 1
    entry,exit_price = tape.col(j,a,0),tape.col(j,b,0)
    require(a<b and all(tape.col(j,i,0)>0 for i in range(a,b+1)),"SOL coverage")
    return dict(left=left,right=right,symbol=SYMBOLS[j],first=entry,last=exit_price,ratio=exit_price/entry)


def diagnostic(history,tape,frames,phase):
    """PIP-200 signal clock only, before any account budget screen."""
    left,right = map(stamp,PERIODS[phase])
    through = -1
    frozen = False
    reviews,events = [],[]
    for i,mood,values in frames:
        decision = tape.start+i*HOUR
        if not left<=decision<right:
            continue
        pick = history["rules"].pick(11,values,SYMBOLS,mood)
        n_available = sum(x is not None for x in values)
        positive = sum(x is not None and x[2]>0 for x in values)
        name = None if pick is None else SYMBOLS[pick]
        state = ("frozen" if frozen else "quiet" if pick is None else "busy" if decision<=through
                 else "late" if decision+25*HOUR>=right else "ordered")
        reviews.append([decision,n_available,positive,name,state])
        if state!="ordered":
            continue
        outcome,end,ratio = history["sim"].outcome(tape,pick,i,24)
        observed = tape.start+end*HOUR
        if outcome=="unpriced":
            frozen = True
            outcome = "exit_missing" if observed==decision+25*HOUR else "held_missing"
        if outcome in ("time","stop"):
            through = observed
        events.append([decision,name,decision+HOUR,observed,outcome,ratio.hex() if ratio>0 else None])
    require(len(reviews)==(right-left)//(6*HOUR))
    return dict(reviews=reviews,events=events,sol_ratio=instrument(tape,phase)["ratio"].hex())


def calendars(history,tape,frames,phases,reference=None):
    """The standard shadow account is always built with original R1 funding and exit rules."""
    schedules = {}
    controls = {GROUP+"/"+p:instrument(tape,p) for p in phases}
    total = Counter()
    sim, rules = history["sim"],history["rules"]
    for r in ROLES:
        decisions = [(i,rules.pick(r,values,SYMBOLS,mood)) for i,mood,values in frames]
        duration = rules.HOLD[r-1]
        raw = history["native"][r][GROUP]
        known = {(q["phase"],q["scenario"]):q for q in raw["outcomes"]}
        for p in phases:
            left,right = PERIODS[p]
            key = f"{GROUP}/{p}/{r:02}"
            if reference:
                for rates in sim.CASES:
                    benchmark = sim.part(tape,GROUP,r,decisions,left,right,p,rates)
                    require(benchmark==known[p,rates[0]],"native account "+key+"/"+rates[0])
                    total["native_accounts"]+=1
                    total["native_sales"]+=len(benchmark["trades"])
                standard = known[p,"standard"]
            else:
                rates = ("standard",*CASES["standard"])
                standard = sim.part(tape,GROUP,r,decisions,left,right,p,rates)
            schedule = old.recreate(tape,decisions,r,duration,standard,sim)
            if reference:
                require(schedule==reference["calendars"][key],"original schedule "+key)
                require(controls[GROUP+"/"+p]==reference["controls"][GROUP+"/"+p])
            schedules[key] = schedule
            total["standard_calendars"]+=1
            total["standard_starts"]+=len(schedule["events"])
            total["standard_closed"]+=len(standard["trades"])
            total["standard_no_entry"]+=standard["audit"].get("no_entry",0)
            total["standard_unknown"]+=int(standard["unresolved"] is not None)
    return dict(labels=list(rules.LABELS),calendars=schedules,controls=controls,checks=dict(total))


def choose(books,phase,ym):
    """No target-month outcomes participate. July scores use the actual preceding phase."""
    previous_month = shift(ym,-1)
    source = PRECEDING[phase] if PERIODS[phase][0]==ym else phase
    scores = {}
    for role in ROLES:
        book = books["calendars"][f"{GROUP}/{source}/{role:02}"]
        scores[role] = policy.score(book,stamp(previous_month),stamp(ym))
        require(scores[role]["status"]!="outside")
        require((scores[role]["latest_known"] or 0)<stamp(ym))
    selection = policy.winner(scores)
    rows = [dict(group=GROUP,phase=phase,month=ym,source_phase=source,
                 prior_month=previous_month,role=r,chosen=int(r==selection),**s)
            for r,s in scores.items()]
    return selection,rows


def run_accounts(books,phases):
    controls, tests, bridges, selected = {},{},{},{}
    scores, accounts, months, positions, reviews = [],[],[],[],[]
    for p in phases:
        left, stop = PERIODS[p]
        count = 4 if p==EXTENSION else 6
        require(shift(left,count)==stop)
        schedule = {}
        for j in range(count):
            ym = shift(left,j)
            choice, scoring = choose(books,p,ym)
            schedule[ym] = choice
            scores.extend(scoring)
        selected[GROUP+"/"+p]=schedule
        for case in CASES:
            key = f"{GROUP}/{p}/{case}"
            bundles = {}
            for model in policy.POLICIES:
                for sizing in policy.SIZES:
                    record = policy.simulate(books,GROUP,p,schedule,model,sizing,case)
                    bundles[model,sizing] = record
                    balance,trades,clock = record
                    accounts.append(balance)
                    months.extend(balance["months"])
                    positions.extend(trades)
                    reviews.extend(clock)
                    require(len(balance["months"])==count)
                    require(len(clock)==(stamp(stop)-stamp(left))//(6*HOUR))
                    require(sum(o["net"] or 0 for o in trades)==balance["booked"])
                    require(all(o["decision"]<o["entry"]<=o["observed"]<stamp(stop) for o in trades))
            controls[key] = policy.controls(books,GROUP,p,case)
            bridges[key] = policy.effects(bundles)
            tests[key] = policy.gates(bundles,controls[key],"later" if p==EXTENSION else p,case)
    checks = dict(accounts=len(accounts),scored_role_months=len(scores),account_months=len(months),
        reviews=len(reviews),positions=len(positions),closed=sum(o["net"] is not None for o in positions),
        missing_purchases=sum(a["missing"] for a in accounts),missing_schedules=sum(a["source_censored"] for a in accounts),
        roles=books["labels"],tested=tests,passed=all(x["passed"] for x in tests.values() if not x["sensitivity_only"]))
    return dict(Choices=selected,Scores=scores,Accounts=accounts,Months=months,Positions=positions,
                Reviews=reviews,Controls=controls,Attribution=bridges,Tests=checks)


def compare_prior(books,results):
    """Compares only already published broad histories ending at the July boundary."""
    for name in ("Choices","Controls","Attribution"):
        old_file = decode(previous(name+".json"))
        expected = {k:v for k,v in old_file.items() if k.startswith(GROUP+"/")}
        require(expected==results[name],"prior "+name)
    for name in ("Scores","Months","Positions","Reviews"):
        original_rows = csv.DictReader(StringIO(previous(name+".csv").decode()))
        saved = [row for row in original_rows if row["group"]==GROUP]
        require(old.table(results[name])==old.table(saved),"prior "+name)
    accounts = [a for a in decode(previous("Accounts.json")) if a["group"]==GROUP]
    require(accounts==results["Accounts"],"prior book values")
    tests = decode(previous("Tests.json"))["tested"]
    require(results["Tests"]["tested"]=={k:v for k,v in tests.items() if k.startswith(GROUP+"/")})
    require(len(accounts)==36 and len(results["Scores"])==144)
    for p in ("validation","later"):
        decisions,scores = policy.selection(books,GROUP,p)
        require(decisions==results["Choices"][GROUP+"/"+p])
        require(scores==[r for r in results["Scores"] if r["phase"]==p])


def seam_check(history,frames):
    """Apply the four-month reader to a previously observed April–July slice, without scoring it."""
    old_tape = history["tape"]
    begin,end = stamp("2026-04"),stamp("2026-08")
    left = begin-LOOKBACK*HOUR
    tape = MemoryTape(left,end,{s:slice_of(old_tape,s,left,end) for s in SYMBOLS})
    test,digest = features(history,tape)
    saved = {old_tape.start+i*HOUR:[mood,values] for i,mood,values in frames}
    require(len(test)==488)
    for i,mood,values in test:
        require([mood,values]==saved[left+i*HOUR],"warm-up transfer")
    return dict(first_review=begin,reviews=len(test),feature_hash=digest)


def preflight():
    history = original()
    reference = decode(previous("Calendars.json"))
    frames,digest = features(history,history["tape"])
    require(digest==history["protocol"]["sources"][GROUP]["jsonl"])
    books = calendars(history,history["tape"],frames,old.PHASES,reference=reference)
    prior = run_accounts(books,("validation","later"))
    compare_prior(books,prior)
    fixture = diagnostic(history,history["tape"],frames,"validation")
    shared = decode(read(HERE.parent/"later_prices/FixtureCalendar.json",FIXTURE))
    require(fixture==shared,"PIP-200 role 11 reference")
    choice, rows = choose(books,EXTENSION,LEFT)
    require(all(x["source_phase"]=="later" and x["prior_month"]=="2026-07" for x in rows))
    require(all(r["observed"]<stamp(LEFT) for b in books["calendars"].values() for r in b["events"]))
    proof = dict(plan=PLAN,study=STUDY,official=old.ORIGINAL,receipt=old.RECEIPT,features=len(frames),
        raw_features=digest,prior=books["checks"],prior_portfolios=prior["Tests"],
        preflight_hashes={key:sha(encoded(result)) for key,result in prior.items()},
        july_zips=history["july"],july_hours=sum(x["rows"] for x in history["july"].values()),
        july_168h_first=stamp(LEFT)-LOOKBACK*HOUR,july_168h_last=stamp(LEFT)-HOUR,
        august_role=choice,july_standard_scores=rows,old_seam=seam_check(history,frames),
        old_absent_mood_review_hours=[history["tape"].start+i*HOUR for i,m,_ in frames if m is None],
        fixed_role11_fixture=FIXTURE,fixture_decisions=len(fixture["reviews"]),
        fixture_starts=len(fixture["events"]),sentiment_rows=len(history["mood"]),
        prior_day_coverage=(stamp(RIGHT)-stamp(LEFT))//86400)
    return history,books,proof,fixture
