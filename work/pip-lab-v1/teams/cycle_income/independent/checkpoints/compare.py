"""Supplementary prefix comparison after both result archives were locked."""
from pathlib import Path
from fractions import Fraction
import io,csv,collections,json,sys
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT.parent))
from tape import check,sig,need,blob
FIRST='1ffe65fb72364212799a002966044f9e4256ca6c5eb291d8f29f833366fd40cd'
SECOND='c53e0a89723379f1d10056bf48b9c039c98f45791c70b30ca6f4151b54be3813'
HERE=OUT.parent.parent
pins=json.loads(check(OUT/'Receipt.json',FIRST))['record']['files']
theirs=json.loads(check(HERE/'HighResults.json',SECOND))['files']
def read(n,other=False):
    f=n+'.csv'
    b=check((HERE if other else OUT)/f,(theirs if other else pins)[f])
    return list(csv.DictReader(io.StringIO(b.decode('ascii'))))
def table(rows,cols):
    z={tuple(r[c] for c in cols.split()):r for r in rows}
    need(len(z)==len(rows))
    return z

starts=read('Starts')
checks=read('Checkpoints')
for n,m in (('Checkpoints','Checkpoints'),('Starts','Ceilings')):
    need(pins[n+'.csv']==theirs[m+'.csv'] and read(n)==read(m,True))
x=table(read('Inputs'),'period month coin')
y=table(read('Highest',True),'period month symbol')
u=table(read('Exact'),'period month')
v=table(read('Exact',True),'period month')
z=table(checks,'period month')
need(u.keys()==v.keys()==z.keys() and x.keys()==y.keys())
recreated=collections.defaultdict(Fraction)
for key,r in x.items():
    s=y[key]
    need((r['first'],r['day_of_high'],r['open_e8'],r['high_e8'])==(s['buy'],s['max_day'],s['entry_e8'],s['high_e8']))
    need(r['first']<=r['day_of_high'] and r['day_of_high'][:7]<=r['month'])
    ratio=3_100_000_000*(Fraction(int(s['high_e8']),int(s['entry_e8']))-1)
    need(ratio==Fraction(int(r['gain_n']),int(r['gain_d'])))
    recreated[key[:2]]+=ratio
for key,r in u.items():
    exact=Fraction(int(r['combined_gain_n']),int(r['combined_gain_d']))
    need(exact==Fraction(int(v[key]['numerator']),int(v[key]['denominator']))==recreated[key])
    item=z[key]
    need(exact//1==int(item['upper']) and (exact<int(item['required']))==bool(int(item['deficit'])))
periods=collections.defaultdict(list)
for r in checks:periods[r['period']].append(r)
fresh=[s for s in starts if len(s['period'])==7]
need(len(fresh)==72)
fails=collections.Counter()
survive=[]
last=0
for s in starts:
    m=periods[s['period']]
    need(int(s['months'])==len(m))
    need(all(int(q['k'])==i+1 and int(q['required'])==4_000_000_000*(i+1) for i,q in enumerate(m)))
    need(all(int(l['upper'])<=int(r['upper']) for l,r in zip(m,m[1:])))
    flag=next((row for row in m if row['deficit']=='1'),None)
    need((flag['month'] if flag else '')==s['first_failure'])
    need((flag is None)==bool(int(s['through_all'])))
    if s in fresh:
        if flag:fails[flag['k']]+=1
        else:survive.append(s['period'])
        last+=m[-1]['deficit']=='0'
report=dict(script=sig(blob(OUT/'compare.py')),ours=FIRST,lead=SECOND,accounts=len(starts),prefixes=len(checks),maxima=len(x),signed_exact=len(u),
            first_failure=fails,remaining=survive,also_ten_priors=[r['period'] for r in fresh if '2020-03'<=r['period']<='2020-12' and r['through12']=='1'],
            terminal_only=last,starts_outside_fresh=starts[:3])
b=(json.dumps(report,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
f=OUT/'Match.json'
if not f.exists():
    with f.open('xb') as a:a.write(b)
need(blob(f)==b)
print('match',sig(b),report['first_failure'],survive,last)
