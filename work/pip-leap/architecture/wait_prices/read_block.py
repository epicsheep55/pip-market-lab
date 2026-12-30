"""A manual read of a closed block. Only anonymous transition labels and returns are saved."""
from logic import *
from pathlib import Path
from types import SimpleNamespace
import hashlib,json,time,sys,os
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
APP=HERE.parents[2]/'pip-marks'
LIVE=HERE.parents[3]/'outputs/crypto_consensus/runtime/mainnet'
SEAL=HERE/'Rules.json'
OUT=HERE/'observations'
OUTPUT=HERE/'released'
CODE=('Plan.md','logic.py','read_block.py','test_wait.py')
MODULES=('route_review/review.py','route_review/breakout.py','route_review/support.py','warmup/readiness.py',
  'vetoes/audit.py','ticket/screen.py','ticket/boundary.py','ticket/Ticket.json','warmup/study.json','warmup/Readiness.md')
def binary(z):return json.dumps(z,allow_nan=False,ensure_ascii=True,separators=(',',':'),sort_keys=True).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(p,limit=4000000):
    need(p.resolve()==p and p.is_file() and p.stat().st_size<=limit,'file')
    b=p.read_bytes();need(len(b)<=limit,'overflow')
    return b
def once(f,v):
    f.parent.mkdir(exist_ok=True)
    need(f.parent.resolve()==f.parent and f.resolve()==f and not f.is_symlink(),'file')
    b=binary(v)
    with f.open('xb')as w:
        w.write(b);w.flush();os.fsync(w.fileno())
    need(raw(f)==b,'write')
    return sha(b)
def design():
    codes={k:sha(raw(HERE/k))for k in CODE}
    mods={k:sha(raw(ROOT/k))for k in MODULES}
    source=json.loads(raw(ROOT/'warmup/study.json'))['app']
    files={n:sha(raw(APP/n))for n in set(source)|{'agents/proof.py','core/limits.py'}}
    need(all(v==files[k]for k,v in source.items()),'app inputs')
    return dict(files=codes,modules=mods,app=files,windows=[list(window(i))for i in range(1,7)])
def connect():
    sys.path.insert(0,str(ROOT/'ticket'))
    import screen as old
    from agents.proof import quote_problem,route_risk
    need(Path(old.__file__).resolve()==ROOT/'ticket/screen.py' and old.ref.APP==APP,'imports')
    need(sha(raw(ROOT/'ticket/Ticket.json'))=='9dbf2adaab5e4dc67db77022bc576e35d9d1ee9f3676179be171d861dbff883c','ticket')
    need(old.inputs()==json.loads(raw(ROOT/'ticket/Ticket.json'))['files'],'sizing')
    old.ref.design()
    return old,quote_problem,route_risk
def freeze():
    plan=design();connect()
    need(time.time()<BEGIN and all(not p.exists()for p in (SEAL,OUT,OUTPUT)),'late')
    print('fixed',once(SEAL,dict(terms=plan,at=time.time())))
def verified(pin):
    b=raw(SEAL)
    need(sha(b)==pin,'rules')
    z=json.loads(b)
    need(z['terms']==design()and z['at']<BEGIN,'changed')
def price_event(row,details,ctx):
    old,issue,risk=ctx
    c=row.coin
    try:
        orig=old.dollars(details.get('amount'))
        desired,_=old.amounts(c)
        expected={420000:500000,620000:750000,820000:820000}[desired]
        if orig!=expected or type(details['amount'])not in (int,float):return None,None,'size unknown'
    except (KeyError,ArithmeticError,ValueError,TypeError):return None,None,'size unknown'
    plan=SimpleNamespace(amount=details['amount'],gas_usd=.0031)
    if c.quote_full is not True:
        category=old.main.label(c)
        return orig,None,('impact'if category.startswith('impact')else
             'unsupported'if category.startswith('unsupported')else
             'skipped'if category.startswith('skip_')else'missing')
    if issue(c,plan,row.at)or c.quote_at>row.at or c.exit_quote_at>row.at:
        return orig,None,'invalid quote'
    rate=F(1)if c.quote_usdc_price is None else F(str(c.quote_usdc_price))
    tag=gate(orig,c.return_quote_raw,F(str(c.impact_pct)),rate)
    real=risk(c,plan,row.at)
    need((not real)==(tag=='possible')and (tag!='cost'or real==old.v.IMMEDIATE),'recheck')
    return orig,c.tokens_quote_raw,tag
def construct(rows,reasons,ctx):
    old=ctx[0];ref=old.ref
    grouped,clash=old.s.pairs(rows)
    events=[];seen=set();prior=defaultdict(list)
    for row in rows:
        c=row.coin;key=(row.cycle,c.mint)
        if ref.warning(c):seen.add(c.mint)
        pair=ref.identity(c)if ref.usable_time(row)else None
        past=[r for r in prior[pair]if row.at-r.at<=3600 and r.at<row.at and r.cycle<row.cycle] if pair else []
        flags,_,n=ref.signals(row,past,c.mint in seen)
        if pair:prior[pair]=[x for x in prior[pair]if row.at-x.at<=3600]+[row]
        kind=('aligned'if n>=2 else'weaker')if flags['through_holder']else None
        valid=old.s.mark(row)and key not in clash
        size,tokens,quote=price_event(row,reasons[key],ctx)
        obs=c.observed_at if type(c.observed_at)in(float,int)and isfinite(c.observed_at)else None
        events.append(Event(row.at,obs,row.cycle,c.mint,pair,F(str(c.price))if valid else None,valid,
                    old.main.MACRO in row.signals,kind,size,tokens,quote))
    return events
def gate_watch():
    flag=LIVE/'DISARM'
    need(flag.resolve()==flag and flag.is_file()and not(LIVE/'STOP').exists(),'not watching')
    h=json.loads(raw(LIVE/'status.json',8388608))
    q=h['portfolio']
    need(h['mode']=='live' and h['roster']=='flip12-v1' and h['paper']is False and all(q[k]is False for k in ('armed','authorized','connected','pending'))
           and q['positions']==[]and len(h['workers'])==12 and h['fault_streak']==0 and
           0<=time.time()-h['at']<=90 and h['scans'] and all(r['approved']is False and r['entered']is False
           and r['reference_only']is True and len(r['votes'])==12 for r in h['scans']),'unsafe')
def summary(events,left,end,issues):
    bounds=[left]+[v.stamp for v in events]+[end]
    gap=max(b-a for a,b in zip(bounds,bounds[1:]))
    complete=bool(events and events[0].stamp-left<=120 and end-events[-1].stamp<=120 and gap<=180
                    and all(k=='candidate_records'or n==0 for k,n in issues.items())
                    and issues.get('candidate_records',len(events))==len(events))
    kept=list(starts(events,left))
    return dict(complete=complete,checks=len(events),issues=issues,
        originals=sum(e.macro_yes for e in events),max_gap=round(gap,3),
        sizes=dict(Counter(str(e.size) for e in events)),examples=kept,counts={key:describe([q for q in kept if q['group']==key])for key in GROUPS})
def path(j):return OUT/f'measure-{j}.json'
def take(j,pin,mode):
    verified(pin)
    left,end=window(j)
    need(time.time()>=end+30 and mode=='watch'and not path(j).exists(),'observation')
    gate_watch()
    ctx=connect()
    rows,issues,why=ctx[0].main.sample(left,end)
    events=construct(rows,why,ctx)
    gate_watch()
    out=summary(events,left,end,issues)
    out.update(block=j,start=left,end=end,pin=pin,at=time.time())
    print('observed',j,once(path(j),out),out['checks'],out['complete'],out['issues'])
def release(n,pin):
    verified(pin)
    need(time.time()>=window(n)[1]+30,'clock')
    parts=[];files={}
    for j in range(1,n+1):
        p=path(j)
        if p.exists():
            b=raw(p);v=json.loads(b)
            need(binary(v)==b and v['pin']==pin and v['block']==j and (v['start'],v['end'])==window(j)
                 and window(j)[1]+30<=v['at']<=time.time(),'binding')
            for k in GROUPS:need(v['counts'][k]==describe([x for x in v['examples']if x['group']==k]),'counts')
            files[p.name]=sha(b)
        else:
            need(not p.is_symlink(),'file')
            v=dict(block=j,complete=False,examples=[],checks=0);files[p.name]=None
        parts.append(v)
        result=dict(pin=pin,sources=dict(files),study=study(parts))
        target=OUTPUT/f'step-{j}.json'
        if target.exists():need(raw(target)==binary(result),'changed')
        elif j==n:once(target,result)
    z=result['study'];a=z['groups']['aligned'][0]
    print('release',n,sha(binary(result)),z['complete'],a['starts'],a['same'],a['decision'],a['dual']['n'],z['tests'])
if __name__=='__main__':
    cmd=sys.argv[1:]
    if cmd==['freeze']:freeze()
    elif len(cmd)==4 and cmd[0]=='take':take(int(cmd[1]),cmd[2],cmd[3])
    elif len(cmd)==3 and cmd[0]=='release':release(int(cmd[1]),cmd[2])
    else:raise SystemExit(2)
