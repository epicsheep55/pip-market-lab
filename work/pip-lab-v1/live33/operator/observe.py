"""One finite read-only acceptance run. Only the first 12 cycles, including gaps."""
from pathlib import Path
import sys,time,json,hashlib,runpy,math,re
from collections import Counter
HERE=Path(__file__).resolve().parent
state=HERE.parents[3]/'outputs/crypto_consensus/runtime/mainnet'
sys.path.insert(0,str(state.parents[1]))
from core.health import health
from core.storage import read,fingerprint
from core.quote_monitor import validated_monitor
from dashboard.server import _status
assert hashlib.sha256((HERE.parent/'route_class/classify.py').read_bytes()).hexdigest()=="bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36"
classify=runpy.run_path(str(HERE.parent/'route_class/classify.py'))['classify']
assess=runpy.run_path(str(HERE.parent/'evidence_gate/gate.py'))['assess']
def flags(s):
    v=s.get("portfolio",{})
    return (s.get('paper') is False and s.get('mode')=='live' and v.get('armed')is False and
            v.get('authorized')is False and v.get("connected") is False and
            v.get('positions')==[] and v.get('pending') is False and
            (state/'DISARM').is_file() and not (state/'STOP').exists())
def stamp(x,t):
    return type(x) in (int,float) and x>0 and 0<=t-x<=90
def collect(s):
    m=validated_monitor(s)
    assert m
    projected=_status(s)
    h=health(state)
    sig=read(state/'signals.json')
    check=read(state/'status.json')
    assert (check['cycle']==sig['cycle']==s['cycle'] and check['at']==s['at']
            and check['run_id']==sig['run_id']==s['run_id'] and flags(check))
    rows=s['scans']
    assert len(rows)==len(sig['candidates']) and len(rows)<=3
    t=time.time()
    result=Counter()
    labels=Counter()
    n=len(rows)
    for r,c in zip(rows,sig["candidates"],strict=True):
        labels[classify(r.get("quote_status"))]+=1
        result['ballots']+=len(r.get("votes",[]))
        result['approved']+=int(r.get("approved")is True)
        result['entered']+=int(r.get("entered")is True)
        result['maximum_yes']=max(result['maximum_yes'],r['yes'])
        if r.get("reference_only")is True:result['reference']+=1
        if r.get('evidence_hash')!=fingerprint(c) or r.get('mint')!=c.get('mint'):
            result['unmatched']+=1
            continue
        result['matched']+=1
        v={x["agent"]:x["vote"] for x in r["votes"]}
        for key in ("MIGRATION","RUG_GUARD","MACRO_CHIEF"):
            result[key]+=int(v.get(key)=="YES")
        if len(v)==12 and not r["vetoes"] and r.get("faults")==[] and all(v.get(x)=="YES" for x in ("RUG_GUARD","MACRO_CHIEF")):
            result["risk_yes"]+=1
            if (v.get('MIGRATION')=='YES' and c.get('dex_id')=='pumpswap' and c.get('mint') and c.get('pair')
                 and c['mint']!=c['pair'] and all(stamp(c.get(k),at) for k in ('observed_at','migration_at') for at in (r['at'],t))):
                result["preliminary"]+=1
        for vote in r["votes"]:
            if vote["agent"]=="MACRO_CHIEF" and vote.get("vote")=="NO" and "5% before rent" in str(vote.get("reason","")):
                result["cost_veto"]+=1
        if r.get("quote_coverage") is True:
            result['pair_50']+=int(c.get("entry_quote_raw")==500000)
            result['pair_82']+=int(c.get("entry_quote_raw")==820000)
            if c["quote_at"]<=c["exit_quote_at"]<=t<=c["quote_at"]+60:result['fresh_rows']+=1
    name=h.get("jupiter_quote_state")
    assert name in ("safety_skipped","skipped","no_candidates","failed","recent","expired","invalid","pending","stale")
    rpt=re.fullmatch(r"([0-6])/([1-6]) reports?",str(s.get("sources",{}).get('RugCheck','')))
    reported=int(rpt[1]) if rpt and int(rpt[2])==n else None if n else 0
    holds=sum(bool(x) for x in (s.get('feed_outages'),s.get('fault_streak'),not h.get('connected'),
                  m!=projected.get("quote_monitor"),result["unmatched"],result["ballots"]!=12*n))
    counts=dict(candidates=n,reports=reported,omissions=n-reported if reported is not None else None,
                requested=m['requested'],complete=m['complete'],now_ms=math.ceil(t*1000),
                fresh_until_ms=math.floor(m['fresh_until']*1000),workers=min(h["workers_online"],h["workers_with_recent_ballots"]),
                risk_outage=s.get("risk_outage"),holds=holds)
    a=assess(counts)
    return dict(cycle=s["cycle"],at=s["at"],counts=counts,skipped=m["skipped"],failed=m["failed"],
                label_totals=dict(labels),row_counts=dict(result),projected=m==projected.get('quote_monitor'),
                price_marks=h.get("jupiter_recent_prices"),quote_health=h["jupiter_recent_quotes"],
                state=name,gate=a["state"],technical_pass=a["technical_pass"])
def save(path,d):
    b=(json.dumps(d,sort_keys=True,indent=2)+"\n").encode()
    with path.open("xb") as f:f.write(b)
    assert path.read_bytes()==b
def run():
    src=read(HERE/"installed.json")
    assert (src.get('manifest')==hashlib.sha256((HERE/'trial02.json').read_bytes()).hexdigest()
            and src.get('disarmed')is True)
    start=src['before_cycle']+1
    end=start+11
    folder=HERE/'screens'
    folder.mkdir(exist_ok=True)
    stop=time.monotonic()+510
    generation=None
    while time.monotonic()<stop:
        s=read(state/'status.json')
        if not s:
            time.sleep(.55)
            continue
        cycle=s.get('cycle',0)
        if cycle>end or not flags(s):break
        if cycle>=start and s.get('phase')=='watching':
            if generation is None:generation=s.get('run_id')
            if s.get('run_id')!=generation:break
            path=folder/f'{cycle}.json'
            if not path.exists():
                try:r=collect(s)
                except (AssertionError,KeyError,ValueError,IndexError,TypeError):
                    time.sleep(.45)
                    continue
                save(path,r)
                print(cycle,r["state"],r["counts"]["requested"],r["counts"]["complete"],flush=True)
            if cycle==end:break
        time.sleep(.8)
    taken=[i for i in range(start,end+1) if (folder/f'{i}.json').is_file()]
    print("first twelve cycles beginning",start,"observed",len(taken))
if __name__=="__main__":run()
