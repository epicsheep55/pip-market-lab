"""PIP-103. Public review cadence only. Identities never leave the process."""
from collections import defaultdict, Counter
from pathlib import Path
from hashlib import sha256
import sys,time,json,importlib.util,math

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DAY='76d7c7c056d39e135261ecd6106d9db5ef40d53f5d6743f130377cd7d6f9af6e'
METRICS='starts pools wait wait3 returning first strict any history other veto pattern approval any_approval other_approval'.split()
def need(expr,why='count mismatch'):
    if not expr:raise ValueError(why)
def strong_unapproved(row):
    return row['strong'] and not row['approved']
def slot(book,pool,t):
    if t<book[pool]:return False
    book[pool]=t+1200
    return True
def count(records,start,end):
    need(end-start==7200)
    groups=defaultdict(list)
    pools={x:set() for x in ('original','strong','added')}
    out={x:dict.fromkeys(METRICS,0) for x in pools}
    summary=dict(eligible=len(records),potential=0,shared=0,displaced=0)
    before=defaultdict(lambda:-math.inf)
    selected=defaultdict(lambda:-math.inf)
    keys=set()
    for x in sorted(records,key=lambda row:(row['at'],row['cycle'])):
        k=(x['cycle'],x['pool'])
        need(k not in keys and start<=x['at']<end)
        need(isinstance(x['pool'],tuple)and type(x['at'])in (int,float) and type(x['cycle'])is int)
        need(type(x['observed'])in(int,float)and math.isfinite(x['observed']))
        need(all(type(x[i])is bool for i in ('approved','strong','veto','pattern','history')))
        need(not x['approved']or x['pattern'])
        need(not x['pattern']or (x['strong']and not x['veto']))
        need(not x['strong']or not x['veto'])
        need(0<=x['waits']<=3 and (not x['waits'] or not x['history']))
        groups[x['pool']].append(x)
        keys.add(k)
    for pool,rows in groups.items():
        for j,x in enumerate(rows):
            t=x['at']
            if t>=end-1200:break
            b=slot(before,pool,t)
            if not strong_unapproved(x):continue
            s=slot(selected,pool,t)
            summary['potential']+=1
            summary['shared']+=int(b and s)
            summary['displaced']+=int(b and not s)
            if not (s or b):continue
            after=[z for z in rows[j+1:] if t<z['at']<=t+1200 and z['cycle']>x['cycle']]
            def follows(u,v):
                return u['at']<v['at'] and u['cycle']<v['cycle'] and 300<=v['observed']-u['observed']<=600
            first=[u for u in after if follows(x,u)]
            ends=[v for v in after if first and follows(first[0],v)]
            pick=ends[0] if ends else {}
            any_approved=any(v['approved'] for v in after)
            counter=dict(starts=1,wait=int(x['waits']>0),wait3=int(x['waits']==3),
                returning=int(bool(after)),first=int(bool(first)),strict=int(bool(pick)),
                any=int(any(follows(u,v) for u in first for v in after)),
                any_approval=int(any_approved),other_approval=int(any_approved and not pick.get('approved')))
            for field,name in (('other','strong'),('history','history'),('veto','veto'),('pattern','pattern'),('approval','approved')):
                counter[field]=int(bool(pick.get(name)))
            for g,keep in (('original',b),('strong',s),('added',s and not b)):
                if keep:
                    pools[g].add(pool)
                    for field,n in counter.items():out[g][field]+=n
    for g,names in pools.items():out[g]['pools']=len(names)
    return dict(summary,**out)

ORIGINAL='b613c9bf82db783e38825038e8ef40b7cabac04609a8276fcc260023704165fd'
FILE_REVIEW=LAB/'teams/strong_return_review/compare.py'
def sha(b):return sha256(b).hexdigest()
def file(p):
    need(p.is_relative_to(LAB) and p.resolve()==p and p.is_file() and 0<p.stat().st_size<2_000_000)
    return p.read_bytes()
def exact(p,h):
    data=file(p)
    need(sha(data)==h,'changed input')
    return json.loads(data)
def module(name,p):
    spec=importlib.util.spec_from_file_location(name,p)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
def encode(d):return (json.dumps(d,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def write(p,x):
    need(p.resolve()==p and p.parent==HERE)
    body=encode(x)
    if not p.exists():
        with p.open('xb')as f:f.write(body)
    need(file(p)==body)
    return sha(body)
def methods():
    d=exact(LAB/'day/Design.json',DAY)
    e=exact(LAB/'return_path/Code.json',ORIGINAL)
    need(sha(file(LAB/'day/collect.py'))==d['method']['files']['collect.py'])
    need(sha(file(LAB/'return_path/measure.py'))==e['files']['code']['measure.py'])
    day=module('daily103',LAB/'day/collect.py')
    ref=module('ref103',LAB/'return_path/measure.py')
    day.design_ok(DAY);day.guard()
    need(e['files']==ref.digest_inputs())
    return day,ref
def version():
    return dict(day=DAY,reference=ORIGINAL,independent=sha(file(FILE_REVIEW)),
        sources={n:sha(file(HERE/n))for n in ('Plan.md','run.py','test_run.py')})
def normalize(rows,start,end,r):
    dup=Counter((q['cycle'],q['pool'][0])for q in rows)
    histories=defaultdict(list)
    valid=[];rejected=0
    for x in sorted(rows,key=lambda q:(q['at'],q['cycle'])):
        if dup[x['cycle'],x['pool'][0]]!=1:continue
        old=histories[x['pool']]
        if start<=x['at']<end and x['market']:
            obs=r.observe(x,old)
            t=x['cur']['observed_at']
            if obs['history_consistent']and r.num(t):
                y=x['yes']
                valid.append(dict(at=x['at'],cycle=x['cycle'],pool=x['pool'],observed=t,
                    strong=len(y)>=7 and r.MINIMUM-{'DEV_WATCHER'}<=y,approved=x['approved'],
                    veto=not obs['both_veto_yes'],pattern=obs['actual_pattern'],history=set(r.WAIT)<=y,waits=len(x['waiting'])))
            else:rejected+=1
        old.append(x['observed'])
    return valid,rejected
def validate(summary):
    need(set(summary)==set('eligible potential shared displaced original strong added'.split()))
    def n(v):return type(v)is int and 0<=v<=1000000
    for k in ('eligible','potential','shared','displaced'):need(n(summary[k]))
    for k in ('original','strong','added'):
        a=summary[k]
        need(set(a)==set(METRICS) and all(map(n,a.values())))
        need(a['pools']<=a['starts']<=summary['potential']<=summary['eligible'])
        need(a['approval']<=a['pattern']<=a['other']<=a['strict']<=a['any']<=a['first']<=a['returning']<=a['starts'])
        need(a['wait3']<=a['wait']<=a['starts'] and a['history']<=a['strict'] and a['veto']+a['other']<=a['strict'])
        need(a['approval']+a['other_approval']==a['any_approval']<=a['returning'])
    need(summary['strong']['starts']==summary['shared']+summary['added']['starts'])
    need(summary['original']['starts']==summary['shared']+summary['displaced'])
    need(summary['added']['starts']>=summary['displaced'])
    need(all(summary['added'][k]<=summary['strong'][k]for k in METRICS))

def assess(rows,day,ref,verify,start,end):
    valid,rejected=normalize(rows,start,end,day.reader)
    old=ref.summarize(rows,start,end)
    need(old['checked']==len(valid) and old['unverified_or_no_time']==rejected)
    summary=count(valid,start,end)
    validate(summary)
    result=verify([dict(q)for q in valid],start,end)
    need(encode(result)==encode(summary),'independent comparison')
    # Rebuild all strong/other baseline starts independent of approval.
    freeze={};groups=Counter()
    for row in valid:
        if row['at']>=end-1200:break
        k=row['pool']
        role='focus'if row['strong']else'others'
        if freeze.get(k,-math.inf)>row['at']:
            groups[role,'overlap']+=1
            continue
        freeze[k]=row['at']+1200
        groups[role,'starts']+=1
        if row['strong']and not row['approved']:groups['reference']+=1
    for g in ('focus','others'):
        for n in ('overlap','starts'):need(groups[g,n]==old[g][n])
    need(groups['reference']==summary['original']['starts'])
    return dict(reference=old,new=summary,excluded_history_or_time=rejected)
def take(i,pin,source,day,ref):
    need(5<=i<=12)
    a,b=day.periods[i]
    name=HERE/f'Period-{i}.json'
    need(not name.exists() and time.time()>=b+30,'unavailable')
    original=day.confirmed(day.DAY/f'reviews-{i:02}.json',source)
    r=day.gate.visits()
    parse=r.parse
    r.parse=lambda row:day.gate.decorate(parse,row)
    raw,issues=r.source(a,b)
    votes,risk=day.compute(i,raw,issues)
    need(encode(original)==encode(dict(period=i,pin=DAY,visits=votes,counts=risk)),'parent discrepancy')
    checker=module('independent',FILE_REVIEW).compare
    measured=assess(raw,day,ref,checker,a,b)
    need(measured['reference']['checked']+measured['excluded_history_or_time']==votes['all']['rows'])
    day.guard()
    need(exact(HERE/'Design.json',pin)['files']==version())
    out=dict(period=i,day=source,pin=pin,data=measured)
    print('released',i,write(name,out))
    print(measured['new'])

def summarize(pairs):
    missing=[];periods=[];total=None
    def combine(a,b):
        if type(b)is dict:
            if a is None:a={}
            need(not a or a.keys()==b.keys())
            return {k:combine(a.get(k),v)for k,v in b.items()}
        need(type(b)is int and b>=0)
        return (a or 0)+b
    for i,data in pairs:
        if data is None:missing.append(i);continue
        d=data['new']
        validate(d)
        total=combine(total,d)
        periods.append(dict(i=i,eligible=d['eligible'],potential=d['potential'],
            overlap=d['potential']-d['strong']['starts'],shared=d['shared'],displaced=d['displaced'],
            before=d['original'],focus=d['strong'],extra=d['added'],
            incomplete=data['excluded_history_or_time'],hypothetical_slots=2*d['strong']['starts']))
    if total:validate(total)
    return dict(missing=missing,windows=periods,arithmetic_sums=total)
def aggregate(pin,parts,day):
    need(len(parts)in(4,8))
    previous=[];pairs=[]
    for i,part in enumerate(parts,5):
        b=day.periods[i][1];p=HERE/f'Period-{i}.json'
        need(time.time()>=b+30)
        if part=='missing':
            need(not p.exists())
            pairs.append((i,None))
            previous.append(None)
            continue
        x=exact(p,part)
        need(x['pin']==pin and x['period']==i)
        v=day.confirmed(day.DAY/f'reviews-{i:02}.json',x['day'])
        d=x['data']
        need(d['new']['eligible']+d['excluded_history_or_time']==v['visits']['all']['rows'])
        pairs.append((i,d));previous.append(x['day'])
    result=summarize(pairs)
    save=write(HERE/f'Summary-{len(parts)}.json',dict(pin=pin,parts=parts,day=previous,data=result))
    print('summary',len(parts),save,result['missing'])
    print(result['arithmetic_sums'])
def main(args):
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__)
    day,ref=methods()
    lock=HERE/'Design.json'
    if args==['seal']:
        need(not lock.exists()and time.time()<day.periods[5][0])
        files=version()
        need(files['independent']=='602fc5b4c187f25b5a25d6553151b3f36c2c6c7a987999099ccca4a1017ad584')
        print('sealed',write(lock,dict(utc=int(time.time()),files=files)))
        return
    action,pin,*rest=args
    design=exact(lock,pin)
    need(design['files']==version() and design['utc']<day.periods[5][0])
    if action=='take'and len(rest)==2:take(int(rest[0]),pin,rest[1],day,ref)
    elif action=='summary':aggregate(pin,rest,day)
    else:raise ValueError('arguments')
if __name__=='__main__':main(sys.argv[1:])
