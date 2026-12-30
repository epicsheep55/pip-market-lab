"""Skip recorded opportunities only when the original settled evidence says to."""
from pathlib import Path
import hashlib, sys, json
from collections import Counter

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
D='ce786e2f0505741e62d7211623d17e0f9896af580df3ccfe157f6fb8698faf89'
R='d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
CASH=8000000
PERIODS=('explore','validation','later')
H=lambda b:hashlib.sha256(b).hexdigest()
def check(c):
    if not c:raise ValueError("mismatch")

def read(p,h):
    check(p.resolve()==p)
    b=p.read_bytes()
    check(H(b)==h)
    return b

def once(name,x):
    p=HERE/name
    b=(json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
    check(p.resolve()==p and p.parent==HERE)
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)
    return H(b)

def books():
    read(HERE/'Plan.md',D)
    receipt=json.loads(read(LAB/'run01/receipt.json',R))
    for tag in sorted(receipt['records'],key=lambda s:s['worker']):
        i=tag['worker']
        arms=json.loads(read(LAB/f'run01/arm-{i:02}.json',tag['sha']))
        check(arms['arm']==i and arms['plan']==receipt['plan'])
        for group in ('majors','solana'):
            trial=arms['books'][group]
            yield f'{group}/{i:02}',{(t['phase'],t['scenario']):t for t in trial['outcomes']}

def mark(history,decision,symbol,size):
    v=[value for when,s,amount,value in history if s==symbol and size==amount and when<decision]
    if None in v:return 'unknown'
    if len(v)<2:return 'insufficient'
    return 'keep'if sum(v)-max(0,max(v))>0 else 'margin'

def boundary():
    a=(3,'X',620000,200)
    b=(5,'X',620000,1)
    u=(8,'X',620000,None)
    fixtures=[
        ([],7,'insufficient'),([a],7,'insufficient'),([a,b],5,'insufficient'),
        ([a,b],6,'keep'),([a,b,u],8,'keep'),([a,b,u],9,'unknown'),
        ([a,b,(6,'X',620000,-1)],7,'margin'),([a,b,(6,'X',620000,-2)],7,'margin'),
        ([a,b,(6,'X',420000,None)],7,'keep'),([a,b,(6,'Y',620000,None)],7,'keep'),
        ([a,(2,'Y',620000,200)],7,'insufficient'),([a,(2,'X',420000,200)],7,'insufficient'),
        ([(1,'X',620000,-8),(2,'X',620000,-3)],7,'margin'),
        ([a,b,(999,'X',620000,-900000)],7,'keep')]
    for rows,at,x in fixtures:
        check(mark(rows,at,'X',620000)==x)
        check(mark(list(reversed(rows)),at,'X',620000)==x)
    return len(fixtures)*2

def assign():
    choices={}
    for name,d in books():
        history=[]
        for phase in PERIODS:
            r=d[phase,'standard']
            check((r['fee'],r['bps'])==(3100,20))
            t=r['trades']
            check(len(t)==r['n'] and sum(x[7] for x in t)==r['closed_net'])
            eligible=[]
            for x in t:
                check(x[0]<x[2]<=x[3] and (not history or x[0]>history[-1][0]))
                state=mark(history,x[0],x[1],x[5])
                eligible.append(state)
                history.append((x[3],x[1],x[5],x[7]))
            gap=r['unresolved']
            missing=None
            if gap:
                missing=mark(history,gap['decision'],gap['asset'],gap['size'])
                history.append((gap['unknown'],gap['asset'],gap['size'],None))
            if phase=='explore':continue
            tally=Counter(eligible)
            details={k:tally[k]for k in ('keep','margin','insufficient','unknown')}
            check(sum(details.values())==len(t))
            choices[name+'/'+phase]=dict(recorded=len(t),unresolved=bool(gap),final_decision=missing,counts=details,
                 admissions=eligible)
    check(len(choices)==48)
    summary={}
    for phase in PERIODS[1:]:
        view=[v for k,v in choices.items()if k.endswith(phase)]
        done=[v for v in view if not v['unresolved']]
        s=dict(total=len(view),sales=sum(t['recorded']for t in view),finished=len(done),
               completed_mixed=sum(0<t['counts']['keep']<t['recorded'] for t in done),
               no_sales=sum(t['counts']['keep']==0 for t in done),hundred=sum(t['counts']['keep']>=100 for t in done),
               retained_complete=sum(t['counts']['keep'] for t in done),all_counts=dict(sum((Counter(t['counts'])for t in view),Counter())))
        summary[phase]=s
    return dict(method=H(Path(__file__).read_bytes()),design=D,inputs=R,checks=boundary(),paths=choices,summary=summary)

if __name__=='__main__':
    check(sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    x=assign()
    print('coverage',once('Counts.json',x),x['summary'])
