"""Audit PIP-103 publications against parent period digests without raw journal reads."""
import json,sys,hashlib
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DESIGN='b6e34aa74d2adcc1b8ad3a3cf43021393c54f9ef81d9c01c8d56fd57a83d1f5e'
DAY='76d7c7c056d39e135261ecd6106d9db5ef40d53f5d6743f130377cd7d6f9af6e'
def check(b):
    if not b:raise ValueError("mismatched publication")
def hashof(b):return hashlib.sha256(b).hexdigest()
def get(p,h):
    check(p.resolve()==p and p.is_relative_to(LAB) and p.is_file() and p.stat().st_size<2000000)
    b=p.read_bytes();check(hashof(b)==h)
    return json.loads(b)
def match(n,h,items):
    init=get(HERE/'Design.json',DESIGN)
    check(init['files']['day']==DAY and init['utc']<1798435800)
    for name,k in init['files']['sources'].items():
        check(hashof((HERE/name).read_bytes())==k)
    check(hashof((LAB/'teams/strong_return_review/compare.py').read_bytes())==init['files']['independent'])
    summary=get(HERE/f'Summary-{n}.json',h)
    check(summary['pin']==DESIGN and len(items)==n and n in (4,8))
    check(len(summary['parts'])==len(summary['day'])==n)
    z=summary['data']
    missing=[];periods=[];sums=Counter();counts={key:Counter() for key in ['added','strong','original']}
    for j,receipt in enumerate(items):
        i=5+j
        part,day=receipt.split('/')
        check(part==summary['parts'][j])
        if part=='missing':
            check(summary['day'][j]is None and not (HERE/f'Period-{i}.json').exists())
            missing.append(i)
            continue
        p=get(HERE/f'Period-{i}.json',part)
        check(p['day']==day==summary['day'][j]and p['period']==i and p['pin']==DESIGN)
        v=get(LAB/'day'/f'reviews-{i:02}.json',day)
        a=1798435800+j*7200
        check(v['period']==i and v['pin']==DAY and v['visits']['start']==a and v['visits']['end']==a+7200)
        r=p['data'];m=r['new'];prev=r['reference']
        row=z['windows'][len(periods)]
        check(row['i']==i and row['incomplete']==r['excluded_history_or_time']==prev['unverified_or_no_time'])
        check(prev['checked']==m['eligible']==v['visits']['all']['rows']-row['incomplete'])
        for key in ('potential','eligible','displaced','shared'):
            check(m[key]==row[key] and type(m[key])is int and m[key]>=0)
            sums[key]+=m[key]
        check(m['potential']<=prev['focus']['starts']+prev['focus']['overlap']<=m['eligible'])
        check(m['original']['starts']<=prev['focus']['starts'])
        check(m['original']['starts']==m['displaced']+m['shared'] and m['shared']+m['added']['starts']==m['strong']['starts'])
        check(m['potential']==m['strong']['starts']+row['overlap'] and row['hypothetical_slots']==2*m['strong']['starts'])
        for key,label in (('strong','focus'),('original','before'),('added','extra')):
            t=m[key]
            check(t==row[label] and all(type(v)is int and v>=0 for v in t.values()))
            check(t['starts']>=t['returning']>=t['first']>=t['any']>=t['strict']>=t['pattern']>=t['approval'])
            check(t['starts']>=t['wait']>=t['wait3'] and t['strict']>=t['veto']+t['other'])
            check(t['any_approval']==t['approval']+t['other_approval'])
            check(t['any_approval']<=v['visits']['all']['stored_approvals'])
            counts[key].update(t)
        check(m['original']['approval']<=prev['focus']['approval'] and m['original']['strict']<=prev['focus']['strict_chain'])
        periods.append(i)
    check(len(z['windows'])==len(periods) and z['missing']==missing)
    expected=({**sums,**{k:dict(v)for k,v in counts.items()}}if periods else None)
    check(z['arithmetic_sums']==expected)
    return dict(expected=n,periods=periods,missing=missing,sha256=h,method=DESIGN,sources=items,
                checker=hashof(Path(__file__).read_bytes()))
if __name__=='__main__':
    n=int(sys.argv[1]);h=sys.argv[2]
    v=match(n,h,sys.argv[3:])
    target=HERE/f'Verified-{n}.json'
    check(target.resolve()==target)
    body=(json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
    if not target.exists():
        with target.open('xb')as f:f.write(body)
    check(target.read_bytes()==body)
    print(n,hashof(body),v['periods'],v['missing'])
