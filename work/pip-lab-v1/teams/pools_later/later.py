"""PIP-180. Shift both selection clocks by 1,380 seconds. All source identities stay in RAM."""
from collections import Counter,defaultdict
from datetime import UTC,datetime
from pathlib import Path
import json, sys, hashlib

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/"creative_pools"
LAB=HERE.parents[1]
PROTOCOL="13a45beca3fdf57e208e0f0696798fa0e2a21dab66a9338a27f120f0d5e8ee6a"
PRIOR="1f1653dfdc63f9d03d7647e1f539dab3539ea8c5c6947fed1299e1e9bcf9c24f"
SHIFT=1380
SOURCES={"opening":1792022700,"late":1792106100}

def offline(event,args):
    if event in ("socket.connect","socket.getaddrinfo","socket.sendto","urllib.Request","subprocess.Popen"):
        raise PermissionError("offline calculations only")
    if event=="open" and isinstance(args[1],str) and any(ch in args[1] for ch in "awx+"):
        if not isinstance(args[0],str) or Path(args[0]).resolve().parent!=HERE:
            raise PermissionError("study-local output only")
sys.addaudithook(offline)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):
    return json.loads(path.read_bytes())
def put(name,results):
    path=HERE/name
    assert path==path.resolve() and path.parent==HERE
    payload=(json.dumps(results,indent=2,sort_keys=True,allow_nan=False)+"\n").encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(payload)
    assert payload==path.read_bytes(), "saved outcome differs"
    return sha(path)

def check_sources():
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sha(OLD/"Handoff.json")==PRIOR
    for fn,h in read(OLD/"Handoff.json")["files"].items():
        assert sha(OLD/fn)==h,fn
    old=read(OLD/"Seal.json")["manifest"]
    for fn,h in old["verified"].items():
        assert sha(LAB/fn)==h,fn
    for fn,h in read(OLD/"Supplement_seal.json")["manifest"]["frozen"].items():
        assert sha(OLD/fn)==h,fn
    assert sha(LAB.parents[1]/"tmp/pip63-sample/SOLUSDC-1m-2026-10-15.zip")==old["conversion"]
    one=read(LAB/"pump_trial/Design.json")
    two=read(LAB/"opening_trial/Design-2.json")
    assert sha(LAB/"opening_trial/Design.json")==two["original"]
    for folder,collection in (("pump_trial",one["sources"]),("pump_sample",one["frozen_inputs"]),
                               ("opening_trial",two["correction"]),("opening_trial",read(LAB/"opening_trial/Design.json")["method"]),
                               ("pilot_rules",read(LAB/"pilot_rules/Design-2.json")["implementation"])):
        assert all(sha(LAB/folder/k)==v for k,v in collection.items())
    assert sha(HERE/"Plan.md")==PROTOCOL
    assert sha(HERE/"inherited.py")=="1d7a419dd0a9032c9bc4ac1007fde5e9959290e92a320dbe63971802fdc56fa5"
    original=(OLD/"study.py").read_text(encoding="utf-8")
    subset=(HERE/"inherited.py").read_text(encoding="utf-8")
    assert subset[subset.index("def inputs("):]==original[original.index("def inputs("):original.index("def retrieve(")]+original[original.index("def settle("):original.index("def run(")]
check_sources()
sys.path.insert(0,str(HERE))
from inherited import inputs,leaders,settle,p
assert Path(p.__file__)==OLD/"policy.py"

def clock(sample):
    base=SOURCES[sample]
    start=base+SHIFT
    boundary=start+300
    prior_end=base+305+16*60
    last_end=start+305+16*60
    old_minutes={base+300+60*i for i in range(16)}
    later_minutes=[boundary+60*i for i in range(16)]
    assert base%60==0 and start-prior_end==115 and (base+2700)-last_end==55
    assert not (old_minutes&set(later_minutes)) and min(later_minutes)-60>=start
    assert len(set(later_minutes))==16 and max(later_minutes)+65==last_end
    assert datetime.fromtimestamp(start,UTC).strftime("%H:%M")=={"opening":"00:28","late":"23:38"}[sample]
    return start,boundary,last_end,later_minutes

def freeze(mode):
    check_sources()
    clocks={}
    for sample in SOURCES:
        begin,rank_done,finish,minutes=clock(sample)
        clocks[sample]=dict(shift_seconds=SHIFT,prior_gap=115,padding=55,
                            selection_seconds=rank_done-begin,windows=len(minutes),
                            check_seconds=finish-rank_done-5,disjoint=True)
    manifest=dict(previous=PRIOR,files={f:sha(HERE/f) for f in ("later.py","inherited.py","Plan.md","checks.py")},
                  policy=sha(OLD/"policy.py"),clock=clocks)
    if mode=="freeze" and not (HERE/"Seal.json").exists():
        put("Seal.json",dict(utc=datetime.now(UTC).isoformat(),manifest=manifest))
    assert manifest==read(HERE/"Seal.json")["manifest"]
    return sha(HERE/"Seal.json")

class Ranking:
    def __init__(self,start):
        self.start=start
        self.by_minute=defaultdict(lambda:[set() for _ in range(5)])
        self.trades=defaultdict(set)
        self.identity={}
        self.modern={}
    def add(self,t):
        index=(t.ts-self.start)//60
        assert 0<=index<5 and self.identity.get(t.pool,t.mint)==t.mint and type(t.token_2022) is bool
        self.identity[t.pool]=t.mint
        self.modern[t.pool]=t.token_2022
        self.by_minute[t.pool][index].add(t.slot)
        self.trades[t.pool].add((t.slot,t.idx))
    def finish(self):
        for buckets in self.by_minute.values():
            assert len(set().union(*buckets))==sum(map(len,buckets))
        chosen,eligible=leaders(self.by_minute,self.identity)
        assert len(set(chosen))==len({self.identity[k] for k in chosen})==len(chosen)
        assert len(chosen)<=3
        busiest=min(self.by_minute,key=lambda k:(-sum(map(len,self.by_minute[k])),-len(self.trades[k]),k),default=None)
        counts=dict(visible=len(self.by_minute),all_five=eligible,chosen=len(chosen),
                    old_rank=chosen.index(busiest)+1 if busiest in chosen else None)
        return chosen,counts

def collect(sample):
    start,boundary,finish,minutes=clock(sample)
    stream,counters,parse,archive,base,_,reader=inputs(sample)
    assert base==SOURCES[sample]
    import track_v2
    minute_data=track_v2.bars()
    marks=[minute_data[t] for t in minutes]
    assert all(x>0 for x in marks)
    rank=Ranking(start)
    labels,filters=Counter(),Counter()
    previous={}
    selected=None
    windows={}
    matched_prior=0
    local_events=0
    for t,d in stream:
        assert base<=t.ts<base+2700
        tag=reader.past.canon(t,d)
        filters[tag]+=1
        if tag!="kept":
            continue
        event=parse(t,d)
        labels[event["tag"]]+=1
        if not start<=t.ts<finish:
            continue
        local_events+=1
        if t.ts<boundary:
            rank.add(t)
            previous[t.pool]=(t.ts,event)
            continue
        if selected is None:
            selected,context=rank.finish()
            windows={k:{} for k in selected}
        if t.pool not in windows:
            continue
        assert rank.identity[t.pool]==t.mint
        prior_sec,prior=previous[t.pool]
        assert start<=prior_sec<=t.ts
        j=(t.ts-boundary-5)//60
        if 0<=j<=15 and j not in windows[t.pool]:
            assert boundary+5+60*j<=t.ts<boundary+5+60*(j+1)
            windows[t.pool][j]=(t.ts,reader.observation(prior,event))
            matched_prior+=1
        previous[t.pool]=(t.ts,event)
    assert selected is not None and dict(labels)==archive["summary"]["all_labels"]
    if sample=="opening":
        assert archive["events"]==dict(counters) and archive["filters"]==dict(filters)
    else:
        assert counters["attempts"]==sum(filters.values())
    rows=[]
    health=Counter()
    for r,key in enumerate(selected,1):
        values=[windows[key].get(j,(None,"absent")) for j in range(16)]
        rows.append(dict(rank=r,modern=rank.modern[key],records=values))
        health.update("usable" if isinstance(v,reader.m.Snapshot) else v for _,v in values)
    while len(rows)<3:
        rows.append(dict(rank=len(rows)+1,modern=False,records=[(None,"not_selected")]*16))
        health["not_selected"]+=16
    assert sum(health.values())==48 and matched_prior==48-health["absent"]-health["not_selected"]
    context.update(quality=dict(health),prior_event_tallies_matched=True,eligible_events=local_events,
                   checks_with_in_period_predecessor=matched_prior,archive_events=sum(labels.values()))
    return rows,marks,context,reader.m

def dated(rows,m,mark,cut,rate):
    sys.path.insert(0,str(LAB/"rate_cases"))
    import dated as costs
    need=True
    reserved=0
    attempts=[]
    for item in sorted(rows,key=lambda row:(row["records"][0][0] or 10**12,row["rank"])):
        modern=item["modern"]
        value=item["records"][0][1]
        status=m.entry(value,p.FACE,mark,cut)[0] if isinstance(value,m.Snapshot) else value
        target=costs.held("target",modern,mark,rate)
        bridge=costs.held("target_bridge",modern,mark,rate)-target
        assert bridge==p.charge(mark,rate*293) and target==p.charge(mark,rate*(298 if modern else 293))
        if status=="not_selected":
            attempts.append(dict(rank=item["rank"],estimate_fits=False,bought=False,entry=status))
            continue
        charge=p.FACE+2*p.charge(mark)+target
        total=charge+bridge*need
        fits=total<=p.CAP and reserved+total<=p.CASH
        bought=fits and status=="priced"
        attempts.append(dict(rank=item["rank"],target=target,bridge_if_new=bridge,bridge_needed=need,
                             target_only_reserve=charge,reserve=total,estimate_fits=fits,bought=bought,entry=status))
        if bought:
            need=False
            reserved+=total
    return dict(rate=rate,haircut_bps=cut,attempts=attempts,hypothetical_fits=sum(x["estimate_fits"] for x in attempts),
                bought=sum(x["bought"] for x in attempts),provisional_admitted=0)

def immediate(item,m,mark,cut,profiles):
    entry=item["records"][0][1]
    state,units=m.entry(entry,p.FACE,mark,cut) if isinstance(entry,m.Snapshot) else (entry,0)
    fee=p.charge(mark)
    rank=item["rank"]
    decisions={q["setup"]:q["cases"][0]["separate"]["rows"][rank-1] for q in profiles if q["haircut_bps"]==cut}
    threshold=95*p.FACE//100+2*fee
    rounded=95*p.FACE//100+2*(-(-fee//100)*100)
    out=dict(rank=rank,haircut_bps=cut,entry=state,minimum=threshold,rounded_screen=rounded,
             delayed_december=decisions["new"].get("change"),delayed_reuse=decisions["reuse"].get("change"))
    if state!="priced":
        return dict(out,unchanged=dict(state="no_entry"),post_buy=dict(state="no_entry"))
    converted=p.FACE*p.LAMPORTS*(10000-cut)//(mark*10000)
    gross,fees=m.pay(converted,entry.rates)
    increase=gross+fees[0]
    after=m.Snapshot(entry.x-units,entry.y+increase,entry.physical+increase,entry.rates)
    basis=decisions["new"].get("paid")
    for name,market in (("unchanged",entry),("post_buy",after)):
        grade,amount=m.liquidation(market,units,mark,cut)
        out[name]=dict(state=grade)
        if grade=="priced":
            out[name].update(receipt=amount,meets_floor=amount>=threshold,meets_rounded=amount>=rounded,
                             reuse_change=amount-2*fee-p.FACE,december_change=amount-fee-basis if basis is not None else None)
    return out

def evaluate(sample,proof):
    rows,marks,context,m=collect(sample)
    gate=p.admission(marks[0])
    assert not gate["minimum_fits"] and not gate["ticket_fits"]
    profiles=[settle(rows,marks,m,setup,cut) for cut in (75,150) for setup in ("new","reuse")]
    estimates=[dated(rows,m,marks[0],cut,rate) for cut in (75,150) for rate in (5080,2575)]
    for estimate in estimates:
        if estimate["rate"]==2575:
            ledger=next(row for row in profiles if row["setup"]=="new" and row["haircut_bps"]==estimate["haircut_bps"])
            assert estimate["bought"]==ledger["cases"][0]["clock"]["ledger"]["entries"]
        else:
            assert estimate["bought"]==0
    reversals=[immediate(item,m,marks[0],cut,profiles) for cut in (75,150) for item in rows]
    result=dict(sample=sample,seal=proof,admission=gate,admitted=0,unchanged_cash=p.CASH,
                context=context,conditional=profiles,qualified=False,dated=estimates,immediate=reversals)
    assert freeze("verify")==proof
    print(sample,put(sample+".json",result))

def membership(sample):
    # Counts only. Release both projected batches before the second reader changes its projection.
    stream,_,_,_,base,_,reader=inputs(sample)
    assert base==SOURCES[sample]
    old=Ranking(base)
    new=Ranking(base+SHIFT)
    for t,d in stream:
        if t.ts>=base+SHIFT+300:
            break
        if reader.past.canon(t,d)!="kept":
            continue
        if base<=t.ts<base+300:
            old.add(t)
        elif base+SHIFT<=t.ts<base+SHIFT+300:
            new.add(t)
    stream.close()
    family=[]
    for rank,path in ((old,OLD),(new,HERE)):
        selected,tally=rank.finish()
        receipt=read(path/(sample+".json"))["context"]
        assert all(receipt[k]==v for k,v in tally.items())
        family.append((selected,[rank.identity[x] for x in selected]))
    return family

def describe(rosters,field):
    a,b=(rosters[s][0][field] for s in ("opening","late"))
    c,d=(rosters[s][1][field] for s in ("opening","late"))
    old,new=set(a+b),set(c+d)
    return dict(common=len(set(c)&set(d)), unique=len(new),prior_unique=len(old),
                prior_repeated_distinct=len(new&old),prior_repeated_starts=sum(i in old for i in c+d),
                repeated_opening=sum(i in old for i in c),repeated_late=sum(i in old for i in d),
                opening_vs_same_prior=len(set(a)&set(c)),late_vs_same_prior=len(set(b)&set(d)),
                all_unique=len(new|old),new_only=len(new-old))

def attribution(record,ranks):
    result=[]
    for scenario in record["conditional"]:
        for rule in ("clock","separate"):
            rows=scenario["cases"][0][rule]["rows"]
            def subgroup(repeated):
                selected=[r for r in rows if (r["rank"] in ranks)==repeated and r.get("reason")!="not_selected"]
                sold=[r for r in selected if r["status"]=="sold"]
                return dict(starts=len(selected),closed=len(sold),wins=sum(r["change"]>0 for r in sold),
                            net=sum(r["change"] for r in sold) if sold and len(sold)==len(selected) else None)
            result.append(dict(setup=scenario["setup"],cut=scenario["haircut_bps"],rule=rule,
                               shared=subgroup(True),unique=subgroup(False)))
    return result

def aggregate(proof):
    rosters={name:membership(name) for name in ("late","opening")}
    old_pools=set(rosters["late"][0][0]+rosters["opening"][0][0])
    overlap={label:describe(rosters,i) for i,label in enumerate(("pools","assets"))}
    assert overlap["pools"]["prior_unique"]==overlap["assets"]["prior_unique"]==6
    results=dict(overlap=overlap)
    provenance={}
    for name in ("opening","late"):
        provenance[name]=sha(HERE/(name+".json"))
        record=read(HERE/(name+".json"))
        assert record["seal"]==proof
        repeated={i for i,key in enumerate(rosters[name][1][0],1) if key in old_pools}
        results[name]=dict(immediate=record["immediate"],dated=record["dated"][:2],
                           dated_stress=record["dated"][2:],cohorts=attribution(record,repeated))
    assert freeze("verify")==proof
    print(put("Supplement.json",dict(seal=proof,inputs=provenance,results=results)))

if __name__=="__main__":
    mode,=sys.argv[1:]
    assert mode in ("freeze","opening","late","aggregate")
    fingerprint=freeze(mode)
    if mode=="freeze":
        print(fingerprint)
    elif mode=="aggregate":
        aggregate(fingerprint)
    else:
        evaluate(mode,fingerprint)
