"""Compare two separately implemented, sealed entry tests with exact integer checks."""
import sys,json,hashlib,datetime
from pathlib import Path
from fractions import Fraction
from collections import Counter
from itertools import chain
from datetime import timezone,timedelta
D=Path(__file__).resolve().parent
B=D.parents[1]/'director'
U=100000
EXPECTED='f0dbbdeb04447da8d5f2ad74af24085bc2a4dc22bfddcbbb5a6af11e2074f884'
ALT='be70408f8f53e64c8b55c64d36850d0d9e64e9046fbf5b01575612915baa5aa9'
COUNTS=Counter()
RATES={'primary':Fraction(499,500)**2,'stress':Fraction(199,200)**2,
    'forward':Fraction(9680325452380952,10**16),'raw':Fraction(1)}
def check(x,label):
    if not x:raise ValueError(label)
    COUNTS[label]+=1
def dig(p):
    check(p.is_file()and p.resolve()==p,'regular')
    return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p,k):
    check(dig(p)==k,'digest')
    return json.loads(p.read_bytes())
def aligned(a,b):
    return Fraction(a)==Fraction(b)*U
def test_fills(row,other):
    check(row['missing']==other['missing']==[],'calendar')
    check(datetime.datetime.fromisoformat(other['at'])==datetime.datetime(2025,2,1,tzinfo=timezone.utc)+timedelta(days=30*row['b']),'start')
    baseline=other['anchor']
    check(len(other['closes'])==len(other['opens'])==30 and other['closes'][0]==baseline,'grid')
    when=next((j for j,c in enumerate(other['closes'])if j and c*205766000000<=baseline*180192561662),None)
    check(row['ix']==when==other['day'],'day')
    if when is None:
        check(row['hit']==other['signal_entry_gap']==other['still_below']==None,'hold')

    else:
        h=row['hit'];x=other['opens'][when];se=other['closes'][when]
        check(h['day']==when and baseline==h['initial']*10**6 and h['buy']*10**6==x and h['trigger']*10**6==se,'prices')
        check(other['signal_entry_gap']==x-se and other['still_below']==h['holds']==(x*205766000000<=baseline*180192561662),'entry gap')
    check(row['values'].keys()==RATES.keys()==other['sales'].keys()and other['gains'].keys()==set(RATES)|{'gap_open','locked_at_par'},'models')
    for flavor,factor in RATES.items():
        grid=row['values'][flavor]; sales=other['sales'][flavor];pnl=other['gains'][flavor]
        check(len(grid)==len(sales)==len(pnl)==30,'sale count')
        f,e=(0,723662*U)if flavor=='raw'else(306450000,81999915425)
        for d,(ours,detail,gain)in enumerate(zip(grid,sales,pnl,strict=True)):
            hour,kind,mark,got,opening,minute=detail
            check(type(hour)==int and d*24+2<=hour<=719,'exit hour')
            check(type(minute)==int and 0<=minute<60,'minute')
            x=other['opens'][d]
            def gross(n):return 723662*factor.numerator*n//(factor.denominator*x)
            check(gross(mark)==got and gain==got*U-e-f,'floor')
            cut=hour<719
            check((cut and (got*U-f)*100<=85*e and mark<=opening) or (hour==719 and mark==opening),'threshold')
            flagged=(gross(opening)*U-f)*100<=85*e
            label=('gap' if flagged else 'low') if cut else ('terminal_gap' if flagged else 'terminal')
            check(kind==label,'exit kind')
            expected=[gain,hour,int(cut),int(cut and flagged),int(not cut and flagged),
                      gross(opening)*U-e-f if flagged and cut else gain,got]
            check(ours==expected,'exit')
            if flavor=='primary':
                check(other['gains']['locked_at_par'][d]==gain+9327265425,'restored')
                check(other['gains']['gap_open'][d]==ours[5],'open')

LABELS={'uniform':'permuted','exposed':'active_permuted','immediate':'immediate','cash':'cash'}
def close_deltas(m,n):
    check(m.keys()==LABELS.keys()and n.keys()==set(LABELS.values()),'control names')
    for k,v in LABELS.items():check(aligned(m[k],n[v]),'contrast')
def check_summary(m,n):
    check(m['support']==n['n']==m['planned']and m['incomplete']==False,'support')
    close_deltas(m['excess'],n['delta_mean'])
    check(aligned(Fraction(m['means']['candidate'])*m['support'],n['paid_sum']),'sum')
    for k,v in LABELS.items():check(aligned(m['means'][k],n['comparator_mean'][v]),'mean')
    counts=m['stats']
    check(counts['trade']==n['triggered']and counts['stop']==n['exits'].get('low',0)+n['exits'].get('gap',0)
        and counts['open']==n['exits'].get('gap',0)and counts['terminal']==n['exits'].get('terminal_gap',0)
        and counts['positive']==n['wins']and counts['gap_above']==n['entry_above'],'counts')
    check(m['pass']==n['pass_test'],'passed')
def compare(a,b,name):
    m=a['panels'][name]
    n=b['panels'][name]
    payload=load(B/('cost-'+name+'.json'),n['ledger'])
    check(payload['seal']==b['code_receipt'] and payload['plan']==a['plan'],'grid seal')
    check(len(m['samples'])==len(payload['rows'])==108,'rows')
    ids={(r['symbol'],r['block']):r for r in payload['rows']}
    check(len(ids)==len({(r['asset'],r['b'])for r in m['samples']})==108,'unique')
    for r in m['samples']:test_fills(r,ids[r['asset'],r['b']])
    for model,record in m['test'].items():
        theirs={'par':'locked_at_par','gap':'gap_open'}.get(model,model)
        check_summary(record['full'],n['whole'][theirs])
        for half,key in enumerate(['early','late']):check_summary(record[key],n['halves'][half][theirs])

    expected={k.replace('.',''):v for cases in n['sensitivity'].values()for k,v in cases.items()}
    check(expected.keys()==m['omissions'].keys(),'exclusions')
    for k,test in m['omissions'].items():
        close_deltas(test['excess'],expected[k])
        check(test['cleared']==all(Fraction(v)>0 for v in test['excess'].values()),'omit')
    check(n['pass_test']==m['qualified'],'pass')
    trig=n['whole']['primary']['triggered']
    check(len(expected)==6+18+trig,'omit count')
    return dict(decisions=108,triggers=trig,omissions=len(expected),comparison_digest=n['ledger'])
def run():
    a=load(D/'result.json',EXPECTED)
    b=load(B/'cost-results.json',ALT)
    alt=load(B/'cost-source.json',b['code_receipt'])
    for path,k in alt['files'].items():check(dig(B/path)==k,'source')
    check(dig(D/'evaluate.py')==a['code']and dig(B/'Cost-anchor.md')==a['plan']==alt['plan']==b['plan'],'protocol')
    check(a['records']['files']==b['archives']==216 and a['records']['rows']==b['rows_verified']==1022112,'archives')
    check(a['price_scale']==10**12,'precision')
    check(set(a['panels'])==set(b['panels'])=={'mixed','ecosystem'},'panels')
    panels={name:compare(a,b,name)for name in a['panels']}
    check(COUNTS['exit']==25920 and COUNTS['passed']==36 and COUNTS['omit']==167,'coverage')
    return dict(counts=dict(COUNTS),total=sum(COUNTS.values()),panels=panels,primary=EXPECTED,other=ALT)
if __name__=='__main__':
    s=run()
    print(s['total'],s['counts'])
    if sys.argv[1:]==['save']:
        p=D/'reconciliation.json'
        data=(json.dumps(s,sort_keys=True)+'\n').encode()
        if p.exists():check(p.read_bytes()==data,'freeze')
        else:
            with p.open('xb')as f:f.write(data)
        print(dig(p))
