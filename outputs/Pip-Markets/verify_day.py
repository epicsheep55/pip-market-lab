"""Offline secondary check of saved public market arithmetic. Never connects to an app."""
from decimal import Decimal as D
from fractions import Fraction as Q
from statistics import mean,median
from hashlib import sha256
from datetime import datetime,timezone
from pathlib import Path
import csv,json,io,sys,zipfile,math
ROOT=Path(__file__).resolve().parent
RELEASE='c3828c200831b3bb004cf6b696b9d9c24e351b41153ee65ac00252d08a05b0a8'
ARCHIVE='a562b71e5e02afac0e2831b99afe9bb9a4b8b6d4a007125e445eb7502ddd19e2'
INITIAL='4adad32c548605870b61f83fb3a0129f5c80955ebbdff0b656d3a56a59dc5dcf'
def need(x,msg='Evidence inconsistent'):
    if not x:raise ValueError(msg)
def sha(b):return sha256(b).hexdigest()
def read(f):
    need(f.resolve()==f and f.is_file() and f.stat().st_size<16000000,'input')
    return f.read_bytes()
def flag(value):
    need(value in ('True','False'))
    return value=='True'
def same(left,right):
    need(type(right)in (float,int)and math.isfinite(right))
    return abs(float(left)-right)<=1e-7
def utc(s):return datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def interpret(r,l,rgt):
    need(l-86400-.01<=utc(r['decision_utc'])<=l-86400+.01)
    a=Q(r['ask'])
    green=flag(r['prior_up_070']);rated=flag(r['rated'])
    need(green==(Q(r['prior_pct'])>=Q(7,10)) and a>0)
    if rated:need(0<=int(r['yes'])<=12 and 0<=int(r['pending'])<=12-int(r['yes']))
    else:need(r['yes']==r['pending']=='')
    base=dict(rated=rated,green=green,symbol=r['symbol'],minimum=Q(r['minimum']))
    if r['bid']=='':
        need(all(not r[k]for k in ('later_utc','gross_pct','modeled_net_pct','worse_net_pct','new_up_070')))
        return dict(base,net=None)
    need(l-.01<=utc(r['later_utc'])<=rgt+.01)
    ratio=Q(r['bid'])/a;need(ratio>0)
    need((ratio>=Q(1007,1000))==flag(r['new_up_070']))
    for k,bps in [('gross_pct',0),('modeled_net_pct',20),('worse_net_pct',50)]:
        v=100*(ratio*Q(10000-bps,10000)-1)
        need(abs(v-Q(r[k]))<=Q(501,10**12),'return precision')
    return dict(base,raw=float(r['gross_pct']),net=float(r['modeled_net_pct']),stress=float(r['worse_net_pct']),repeat=flag(r['new_up_070']))
def compare(selected,total):
    used=[x for x in selected if x['net']is not None]
    n=len(selected);k=len(used);wins=sum(x['net']>0 for x in used)
    x=sorted(v['net']for v in used);q=x[:-1] if x and x[-1]>0 else x
    expected=dict(listed=n,measured=k,positive=wins,missing=n-k,repeat=sum(t['repeat']for t in used),
        minima_over_cap=sum(v['minimum']>Q(82,100) for v in selected))
    for key,v in expected.items():need(type(total[key])is int and v==total[key],key)
    for key in ('raw','net','stress','median','without_largest_positive'):
        v=(mean(q)if q else None)if key=='without_largest_positive'else (median(x)if key=='median'else mean(r[key]for r in used))if k else None
        need(total[key] is None if v is None else same(v,total[key]),key)
    for key,score in [('min_positive_pct',wins),('max_positive_pct',wins+n-k)]:
        need(total[key] is None if not n else abs(total[key]-100*score/n)<=5.01e-7)
def day(report,table,plan):
    need(sha(plan)==INITIAL,'plan')
    bounds=json.loads(plan)['plan']['boundaries']
    src=json.loads(report)
    rows=list(csv.DictReader(io.StringIO(table.decode('utf-8-sig'))));need(len(rows)==511)
    for name,num,rated in [('screen',503,326),('pilot',8,8)]:
        x=[interpret(r,*bounds[name])for r in rows if r['source']==name]
        need(len(x)==len({r['symbol']for r in x})==num and sum(r['rated']for r in x)==rated)
        need(all(v['minimum']>Q(82,100)for v in x))
        for key in ('all','judged'):
            pool=[r for r in x if key=='all' or r['rated']]
            for label in ('all','green','others'):
                g=[r for r in pool if label=='all' or r['green']==(label=='green')]
                compare(g,src[name]['totals'][key][label])
        print(name,num,'rows,',sum(v['net']is not None for v in x),'later prices,',rated,'rated.')
def release(path):
    files=json.loads(read(path/'Source-files.json'))
    need(sha(read(path/'Source-files.json'))==RELEASE and len(files)==329)
    code=read(path/'Pip-source.zip')
    need(sha(code)==ARCHIVE)
    with zipfile.ZipFile(io.BytesIO(code))as f:
        need(f.testzip()is None and len(f.namelist())==len(files))
        for fn,h in files.items():
            name='Pip/'+fn
            need(name in f.namelist() and sha(f.read(name))==h)
    x=json.loads(read(path/'Checks.json'))
    need(x['manifest']==RELEASE and x['watch_only']is x['same_wallet_snapshot']is True)
    need(x['full']==2171 and x['focused']==x['checked_after_install']==918 and set(x['ballot_lengths'])=={12})
    print('Installed release verified against',len(files),'source files and the watch-only receipt.')
def verify(p):
    hashes={}
    for line in read(p/'SHA256SUMS.txt').decode().splitlines():
        h,f=line.split('  ',1)
        need(f not in hashes and (p/f).resolve().is_relative_to(p)and sha(read(p/f))==h)
        hashes[f]=h
    need({'verify_day.py','DayLater.json','DayLater.csv','Reliability/Pip-source.zip','AfterTheVote.html','tomorrow-lock.json'}<=set(hashes))
    day(read(p/'DayLater.json'),read(p/'DayLater.csv'),read(p/'tomorrow-lock.json'))
    release(p/'Reliability')
    print('Checked',len(hashes),'files. Market estimates only.')
if __name__=='__main__':verify(ROOT)
