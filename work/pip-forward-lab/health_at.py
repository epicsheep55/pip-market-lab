"""Snapshot public decision counters for one review period. No wallet access or raw output."""
from collect import LIVE,open_state
from forward import ROOT,START,MID,END,STOPS,digest,check,verify,time,sys,json,Counter,save,utc,math
from core.models import AGENTS
from core.storage import fingerprint
from dashboard.observations import _segment,_unique,_MAX_LINE
from dashboard.health import market_screen,current_roles

def recent(directory):
    for i in ('.3','.2','.1',''):
        try:
            data,cut=_segment(directory/('decisions'+i+'.jsonl'))
        except FileNotFoundError:continue
        if cut:yield None
        for line in data.splitlines():
            try:
                if not 1<=len(line)<=_MAX_LINE:raise ValueError()
                val=json.loads(line,object_pairs_hook=_unique)
                if not isinstance(val,dict):raise ValueError()
                yield val
            except (ValueError,TypeError,RecursionError,OverflowError):
                yield None
        del data
def aggregate(items,left,right):
    trouble=Counter()
    votes=Counter()
    totals=Counter()
    cycles={}
    mints=set()
    seen=set()
    first=None
    last=None
    previous=None
    peak=0
    lowmark=None
    highmark=None
    for r in items:
        if r is None:trouble['torn_segment_or_line']+=1;continue
        at=r.get('at')
        if type(at)not in(float,int)or not math.isfinite(at):continue
        if r.get('mode')!='live' or r.get('source')!='live':continue
        if r.get('event') not in ('skip','approval'):continue
        lowmark=at if lowmark is None else min(at,lowmark)
        highmark=at if highmark is None else max(at,highmark)
        if not left<=at<right:continue
        c=r.get('cycle');who=r.get('mint')
        if type(c)is not int or c<0 or not isinstance(who,str):
            trouble['invalid_cycle']+=1;continue
        if (c,who) in seen:
            trouble['duplicate_cycle_mint']+=1;continue
        seen.add((c,who))
        if previous is not None and previous>c:trouble['cycle_went_back']+=1
        previous=c
        cycles[c]=min(at,cycles.get(c,at))
        if first is None or at<first:first=at
        if last is None or at>last:last=at
        totals['reviews']+=1
        mints.add(who)
        totals['reference']+=int(r.get('reference_only')is True)
        totals['approved']+=int(r.get('approved')is True)
        totals['entered']+=int(r.get('entered')is True)
        totals['vetoed']+=int(bool(r.get('vetoes')))
        ev=r.get('evidence')
        batch=r.get('votes')
        if (not isinstance(ev,dict)or ev.get('source')!='live'or ev.get('mint')!=who or
            fingerprint(ev)!=r.get('evidence_hash') or not current_roles(r) or r.get('faults')!=[] or 
            not isinstance(batch,list) or len(batch)!=12 or 
            not all(isinstance(v,dict)and v.get('agent')in AGENTS and v.get('vote')in ('YES','NO')for v in batch)
            or len(set(v['agent']for v in batch))!=12
            or type(r.get('yes'))is not int or sum(v['vote']=='YES'for v in batch)!=r['yes']):
            trouble['incomplete_record']+=1;continue
        totals['full_ballots']+=1
        for v in batch:votes[v['agent']]+=int(v['vote']=='YES')
        peak=max(peak,r['yes'])
        totals['screen']+=int(market_screen(r)['met'])
        notices=[z.lower() for z in ev.get('notes',[]) if isinstance(z,str) and z.startswith('GeckoTerminal:')]
        totals['local_limit']+=int(any('local request limit' in z for z in notices))
        totals['http429']+=int(any('429' in z for z in notices))
    dates=sorted(cycles.values())
    gaps=[b-a for a,b in zip(dates,dates[1:])]
    ids=sorted(cycles)
    return dict(start=left,end=right,scan_cycles=len(cycles),unique_mints=len(mints),
          first=first,last=last,pre_window_seen=lowmark is not None and lowmark<left,
          post_window_seen=highmark is not None and highmark>=right,peak_yes=peak,agent_yes=dict(votes),
          max_cycle_interval=round(max(gaps,default=0),2),over_90_seconds=sum(g>90 for g in gaps),
          skipped_cycle_ids=sum(max(y-x-1,0) for x,y in zip(ids,ids[1:])),
          trouble={k:v for k,v in trouble.items()if v},counts=dict(totals))
def main(arg):
    s=verify()
    check(open_state(s['when']),'Not in watch-only mode.')
    if arg=='preview':
        a=int(time.time())-600;b=int(time.time())
    else:
        a=START if arg=='a'else MID;b=STOPS[arg]
        check(time.time()>b)
    result=aggregate(recent(LIVE),a,b)
    check(open_state(s['when']))
    print(json.dumps({k:v for k,v in result.items()if k!='agent_yes'}))
    if arg!='preview' and result.get('counts',{}).get('reviews',0)>0:
        print(save(ROOT/('scan-'+arg+'.json'),result))
if __name__=='__main__':main(sys.argv[1])
