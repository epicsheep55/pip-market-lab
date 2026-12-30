"""Aggregate public market quote comparisons. No order, account or HTTP access."""
import sys,json,time,hashlib,re
from pathlib import Path
from collections import Counter
BASE=Path(__file__).resolve().parent
LAB=BASE.parent
sys.path.insert(0,str(BASE))
import quantities as lot
sys.path.insert(0,str(LAB/'day'))
import collect as day
check=day.check
PERIODS=[(1798421400+i*7200,1798428600+i*7200)for i in range(10)]
GROUPS='approved risk quoted'.split()
def source():
    day.guard()
    return dict(parser=day.ORIGINAL,validation=day.CLASS,clock=PERIODS,
        inputs={p:day.sha(day.blob(BASE/p))for p in ['Plan.md','quantities.py','record.py','test.py']},
        guard=day.sha(day.blob(LAB/'day/collect.py')))
def put(name,body):
    p=BASE/name
    check(p==p.resolve()and p.parent==BASE)
    packet=day.reader.enc(body)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(packet)
    check(day.blob(p)==packet)
    return day.sha(packet)
def permit(pin):
    p=day.confirmed(BASE/'Design.json',pin)
    check(day.reader.enc(p['design'])==day.reader.enc(source())and p['at']<PERIODS[0][0])
LOST={'anchor_history','anchor_quote','anchor_tie','later_tie','later_history','later_quote','cycle','absent','scale_mismatch','unordered'}
PEERS={'larger','same_outside','smaller_outside'}|{f'{k}_{n}_{v}' for k in ('same','smaller') for n in ('assumed','bound')for v in ('covers','unproven')}
def validate(q,group=None):
    n=q['anchors']
    check(n>=q['approved'] and n>=q['history'])
    for w in (q['profiles'],q['proposed']):
        check(sum(w.get(k,0)for k in ('small','range','large','missing'))==n)
        check(sum(s for k,s in w.items()if k.startswith('within_'))==w.get('range',0))
    check(all(s<=q['proposed'].get(k,0) for k,s in q['profiles'].items()if k!='missing'))
    check(set(q['negative'])<=set(day.reader.NAMES)and all(x<=n for x in q['negative'].values()))
    if group=='approved':
        check(q['approved']==n and all(q['negative'].get(k,0)==0 for k in day.reader.MINIMUM)and sum(q['negative'].values())<=2*n)
    if group=='risk':check(all(q['negative'].get(k,0)==0 for k in day.reader.VETOES)and sum(q['negative'].values())<=5*n)
    if group=='quoted':check(q['profiles'].get('missing',0)==0)
    check(set(q['checks'])=={'quarter','late'})
    for label,(lo,hi)in [('quarter',(900,1800)),('late',(2700,3300))]:
        z=q['checks'][label]
        check(sum(z['counts'].values())==z['attempts']==n)
        check(set(z['counts'])<=LOST|PEERS)
        check(z['counts'].get('anchor_history',0)==n-q['history'])
        check(z['counts'].get('anchor_quote',0)<=q['profiles'].get('missing',0))
        ok=sum(v for k,v in z['counts'].items()if k in PEERS)
        for k in ['since_record','since_request']:
            d=z[k]
            check(d['count']==ok)
            if ok:check(lo-60<=d['minimum']<=d['maximum']<=hi+(60 if k=='since_request' else 0) and d['minimum']*ok<=d['seconds']<=d['maximum']*ok)
            else:check(d['minimum']==d['maximum']==None and d['seconds']==0)
        check(0<=z['since_request']['seconds']-z['since_record']['seconds']<=60*ok)
        if ok:
            for stat in ('minimum','maximum'):check(0<=z['since_request'][stat]-z['since_record'][stat]<=60)
    for field in ('anchor_history','anchor_tie','anchor_quote'):
        check(q['checks']['quarter']['counts'].get(field,0)==q['checks']['late']['counts'].get(field,0))
    day.fixed_only(q)
def compare(reader,rows,bad,a,b):
    src=reader.aggregate(rows,bad.copy(),a,b)
    visits,excluded=lot.prepare(reader,rows,bad,a,b)
    all_rows=[q for rr in visits.values()for q in rr]
    check(src['excluded']==dict(excluded) and len(all_rows)==src['all']['rows'])
    check(src['all']['history_consistent']==sum(q['clean']for q in all_rows))
    scan=Counter(q['grade']for q in all_rows)
    entries=[q for q in all_rows if q['at']<a+3600]
    tag=dict(rows=len(all_rows),first_hour=len(entries),pools=len(visits),
        history=src['all']['history_consistent'],approved=sum(q['approved']for q in all_rows),
        first_approved=sum(q['approved']for q in entries),grades=dict(scan),excluded=dict(excluded),
        period_gap=src['largest_absence_seconds'])
    body={g:lot.measure(reader,visits,g,a)for g in GROUPS}
    for k,q in body.items():
        validate(q,k)
        check(q['anchors']<=len(visits))
    check(body['approved']['approved']==body['approved']['anchors']<=tag['first_approved'])
    check(body['quoted']['anchors']<=tag['grades'].get('usable',0))
    day.fixed_only(tag)
    return dict(scan=tag,groups=body)
def take(pin,i):
    check(0<=i<10)
    a,b=PERIODS[i]
    name='Pair-%d.json'%i
    check(time.time()>=b+30 and not(BASE/name).exists())
    permit(pin)
    reader=day.gate.visits()
    parse=reader.parse
    reader.parse=lambda v:lot.item(parse,v)
    rows,bad=reader.source(a,b)
    outcome=compare(reader,rows,bad,a,b)
    permit(pin)
    h=put(name,dict(pin=pin,index=i,start=a,end=b,outcome=outcome))
    print(i,h,outcome['scan'])
    print({g:[q['anchors'],q['checks']['quarter']['counts']]for g,q in outcome['groups'].items()})
def merge(sources):
    check(len(sources)>0)
    if all(type(d)is int for d in sources):return sum(sources)
    if all(type(d)is dict for d in sources):
        keys=set.union(*(set(s)for s in sources))
        if keys=={'minimum','maximum','count','seconds'}:
            return dict(minimum=min((d['minimum']for d in sources if d['count']),default=None),
                        maximum=max((d['maximum']for d in sources if d['count']),default=None),
                        count=sum(d['count']for d in sources),seconds=sum(d['seconds']for d in sources))
        return {k:merge([s[k]for s in sources if k in s])for k in sorted(keys)}
    raise ValueError('aggregate structure')
def report(pin,ids):
    check(len(ids)in (5,10))
    permit(pin)
    check(time.time()>=PERIODS[len(ids)-1][1]+30)
    rows=[];missing=[]
    for i,k in enumerate(ids):
        p=BASE/f'Pair-{i}.json'
        if k=='missing':
            check(not p.exists())
            missing.append(i)
            continue
        value=day.confirmed(p,k)
        check(value['index']==i and value['pin']==pin and(value['start'],value['end'])==PERIODS[i])
        rows.append(value['outcome'])
    if rows:
        gaps=[v['scan'].pop('period_gap')for v in rows]
        out=merge(rows)
        out['scan']['max_period_gap']=max(gaps)
        for g,z in out['groups'].items():validate(z,g)
    else:out=None
    result=dict(periods=len(ids),recorded=len(rows),ids=ids,pin=pin,missing=missing,available=out)
    print('report',len(ids),put(f'Total-{len(ids)}.json',result))
    if out:
        print(out['scan'])
        for k,v in out['groups'].items():print(k,v['anchors'],[z['counts']for z in v['checks'].values()])
def main(args):
    check(sys.version_info[:2]==(3,12) and __debug__)
    if args==['freeze']:
        check(time.time()<PERIODS[0][0] and not(BASE/'Design.json').exists())
        print(put('Design.json',dict(design=source(),at=time.time())))
    elif len(args)==3 and args[0]=='take':take(args[1],int(args[2]))
    elif args[0]=='report':report(args[1],args[2:])
    else:raise ValueError('usage')
if __name__=='__main__':main(sys.argv[1:])
