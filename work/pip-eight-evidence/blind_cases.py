"""Blinded case sheets and frozen evaluation. No instructions can leave the simulation."""
from pathlib import Path
from statistics import pstdev
from math import log,sqrt,isfinite,floor
from random import Random
import csv,io,itertools,sys,json,time
import weekly,native as n
from native import ok,S,H,D,T,ROOT,L,U
BOARD=ROOT/'blind'
ROLE=('trail','pivot','guard')
IDS=[x+'_'+y for y in ('a','b')for x in ROLE]
def features(q,t):
    rate=q[t-S][3]
    def change(h):return 100*(rate/q[t-h*H-S][3]-1)
    def turn(i):return sum(q[j][4]for j in range(t-(i+1)*6*H,t-i*6*H,S))
    highs=[q[k][1] for k in range(t-7*D,t,S)]
    lows=[q[k][2] for k in range(t-7*D,t,S)]
    h,l=max(highs),min(lows)
    marks=[q[k-S][3]for k in range(t-7*D,t+1,H)]
    swings=[log(b/a)for a,b in zip(marks,marks[1:])]
    qty=floor((.80-rate*804475/L)*100+1e-9)/100
    ok(qty>=.42 and h>l,'range')
    costs=(1-.999**2+rate*.0001/qty)*100
    out=(costs,change(1),change(6),change(24),change(168),change(720),
        (rate-l)*100/(h-l),(rate/h-1)*100,turn(0)*28/sum(turn(k)for k in range(1,29)),
        pstdev(swings)*sqrt(24)*100)
    ok(all(map(isfinite,out))and 0<=out[6]<=100,'missing feature')
    return tuple(round(k,2)for k in out)
def signature():return n.hashes(['Prompts.md','blind_cases.py','native.py','weekly.py','Protocol.md','weekly-prespec.json'])
def sheet(q):
    times=weekly.schedule(*weekly.calendar('recent'));Random(190036).shuffle(times)
    ok(len(times)==103,'weekly clock')
    fh=io.StringIO(newline='');wr=csv.writer(fh,lineterminator='\n')
    wr.writerow('id c r1h r6h r1d r7d r30d pos7 gap7 v6 swing'.split())
    for j,t in enumerate(times,1):wr.writerow([j,*features(q,t)])
    return fh.getvalue().encode('ascii'),times
def start():
    q=weekly.data('recent')
    raw,times=sheet(q)
    ok(not BOARD.exists(),'closed registration')
    BOARD.mkdir()
    with (BOARD/'cases.csv').open('xb')as f:f.write(raw)
    print(n.write('masked.json',dict(at=time.time(),times=times,features=n.sha(raw),files=signature())))
def parse(letters):
    x=''.join(letters.split())
    ok(len(x)==103 and set(x)<={'Y','N'},'label vector')
    return x
def masks(answers,i):
    ok(set(answers)==set(IDS),'need six')
    a,b,c,d,e,f=[answers[k][i]=='Y'for k in IDS]
    return {'A':(a or b)and c,'B':(d or e)and f,'Every week':True,
            'A proposals B risk':(a or b)and f,'B proposals A risk':(d or e)and c,
            'Trend A risk A':a and c,'Trend B risk A':d and c,
            'Reversal A risk A':b and c,'Reversal B risk A':e and c,
            'Trend A risk B':a and f,'Trend B risk B':d and f,
            'Reversal A risk B':b and f,'Reversal B risk B':e and f}
def check():
    q=weekly.data('recent');raw,times=sheet(q)
    data=n.read('masked.json')
    ok(signature()==data['files']and times==data['times']and raw==(BOARD/'cases.csv').read_bytes()and n.sha(raw)==data['features'],'unblinding integrity')
    labels={r:parse((BOARD/(r+'.txt')).read_text('ascii'))for r in IDS}
    mask={t:masks(labels,i)for i,t in enumerate(times)}
    return q,labels,mask
def describe(cases,pairs):
    for k,v in cases.items():
        if k!='primary':v.pop('trades')
    return dict(cases=cases,interval=n.ci(cases['primary']['trades'],*pairs))
def run():
    q,labels,mask=check()
    spec=n.sha(n.dump(labels))
    n.write('blind-commit.json',dict(labels=labels,sha=spec))
    allr=dict(answers=spec,votes={i:labels[i].count('Y')for i in IDS},periods={})
    for p,dates in (('dev',weekly.calendar('2025')),('2026',weekly.calendar('2026')),('a',n.bounds('a')),('b',n.bounds('b')),('ab',n.bounds('ab')),('combined',weekly.calendar('recent'))):
        lo,hi=dates
        clocks=weekly.schedule(lo,hi);ok(all(t in mask for t in clocks),'schedule')
        allowed=[t for t in clocks if q[t-S][4]>=500]
        groups={};cats={}
        for k in masks(labels,0):
            ticks=[t for t in allowed if mask[t][k]]
            obj={key:n.path(q,ticks,lo,hi,v)for key,v in n.CASES.items()}
            groups[k]=describe(obj,dates);groups[k]['count']=len(ticks)
        for code,(a,b)in enumerate(itertools.product([False,True],repeat=2)):
            cats[str(code)]=sum((mask[t]['A'],mask[t]['B'])==(a,b)for t in allowed)
        delta=[]
        x=groups['A']['cases']['primary']['trades'];y=groups['B']['cases']['primary']['trades']
        delta=[{'sell':z['sell'],'net':z['net']*sign}for f,sign in [(x,-1),(y,1)]for z in f]
        res=dict(dates=dates,clocks=len(clocks),eligible=len(allowed),switches=cats,
                 groups=groups,interval_diff=n.ci(delta,lo,hi))
        allr['periods'][p]=res
        print(p,len(allowed),[(k,groups[k]['count'],groups[k]['cases']['primary']['n'],
             round(groups[k]['cases']['primary']['net'],5))for k in ['A','B','Every week']])
    print(n.write('blind-results.json',allr))
if __name__=='__main__':
    if sys.argv[1]=='start':start()
    else:run()

