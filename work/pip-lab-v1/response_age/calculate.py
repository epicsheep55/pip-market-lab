"""PIP-109. Clock arithmetic on synthetic data. No market, order or wallet interfaces."""
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime,format_datetime
from pathlib import Path
from itertools import product
from collections import Counter
from hashlib import sha256
import re,sys,time,json
ROOT=Path(__file__).resolve().parent
START=1_700_000_000_000
TTL=10000
KEYS='already_outside at_header at_end later within'.split()

def require(c):
    if not c:raise ValueError('inconclusive time')
def stamp(w):
    return format_datetime(datetime.fromtimestamp(w//1000,timezone.utc),usegmt=True)
def parse(dates,ages):
    require(type(dates)is list and type(ages)is list and len(dates)==1 and len(ages)<=1)
    s=dates[0];age=ages[0]if ages else '0'
    require(type(s)is str and len(s)==29 and s.isascii() and type(age)is str and re.fullmatch('[0-9]{1,16}',age))
    dt=parsedate_to_datetime(s)
    require(dt.tzinfo is not None and dt.utcoffset().total_seconds()==0 and format_datetime(dt,usegmt=True)==s)
    return int(dt.timestamp())*1000,int(age)*1000
def corrected(wall,elapsed,dates,ages):
    for series in (wall,elapsed):
        require(type(series)is tuple and len(series)==4 and all(type(t)is int and t>=0 for t in series))
        require(list(series)==sorted(series))
    require(len({x-y for x,y in zip(wall,elapsed,strict=True)})==1)
    date,age=parse(dates,ages)
    require(date<=wall[1])
    apparent=wall[1]-date
    baseline=max(apparent,age)
    header=max(apparent,age+elapsed[1]-elapsed[0])
    body=header+elapsed[2]-elapsed[1]
    later=body+elapsed[3]-elapsed[2]
    return baseline,header,body,later
def first_failure(kind):
    return next((KEYS[i]for i,n in enumerate(kind)if n>TTL),KEYS[-1])
def reference(d,a,x,y,z):
    # Closed form at each instant from the original request.
    server_deadline=TTL-1000*d
    age_deadline=TTL-1000*(a or 0)
    latest=min(server_deadline,age_deadline)
    if x>server_deadline or age_deadline<0:return 'already_outside'
    if x>latest:return 'at_header'
    if x+y>latest:return 'at_end'
    if x+y+z>latest:return 'later'
    return 'within'
def sample(d,a,x,y,z):
    ticks=0,x,x+y,x+y+z
    seq=tuple(START+i for i in ticks)
    ages=[]if a is None else [str(a)]
    answer=corrected(seq,ticks,[stamp(START-d*1000)],ages)
    require(tuple(sorted(answer))==answer)
    require(answer[1:]==tuple(max(1000*d+t,1000*(a or 0)+t) for t in ticks[1:]))
    result=first_failure(answer)
    require(result==reference(d,a,x,y,z))
    return result,answer
def run():
    sizes=range(11),[None,*range(11)],(0,1,250,500,999,1000),(0,1,250,750,1250),(0,1,450,750,1500)
    all_cases=Counter();counts=Counter()
    for params in product(*sizes):
        k,series=sample(*params)
        all_cases[k]+=1
        for stage,ms in enumerate(series):
            if ms==TTL:counts[stage]+=1
    require(set(all_cases)==set(KEYS) and sum(all_cases.values())==19800)
    return dict(illustrative=True,failed_first=dict(all_cases),cases=sum(all_cases.values()),
        exact_boundary=[counts[i]for i in range(4)],
        timelines=[dict(offset_ms=d*1000,age_header_s=a,request_to_header_ms=x,header_to_body_ms=y,
            after_body_ms=z,ages=sample(d,a,x,y,z)[1],category=sample(d,a,x,y,z)[0])
            for d,a,x,y,z in ((0,0,250,750,450),(9,0,250,750,450),(9,0,250,751,0),(0,10,1,0,0),(10,None,0,0,0))])
def sha(b):return sha256(b).hexdigest()
def read(p):
    require(p==p.resolve()and p.parent==ROOT and p.stat().st_size<120000 and p.is_file())
    return p.read_bytes()
def commit(k,d):
    p=ROOT/k
    require(p==p.resolve()and p.parent==ROOT)
    b=(json.dumps(d,sort_keys=True,indent=2)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    require(read(p)==b);return sha(b)
def design():return {n:sha(read(ROOT/n))for n in ('Plan.md','calculate.py','tests.py')}
def main(k):
    require(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    if k=='seal':
        require(not(ROOT/'Design.json').exists())
        print('frozen',commit('Design.json',dict(at=int(time.time()),method=design())));return
    info=read(ROOT/'Design.json')
    require(sha(info)==k and json.loads(info)['method']==design())
    d=run();require(json.loads(info)['method']==design())
    print('verified',commit('Counts.json',dict(proof=k,counts=d)),d['failed_first'],d['exact_boundary'])
if __name__=='__main__':main(sys.argv[1])
