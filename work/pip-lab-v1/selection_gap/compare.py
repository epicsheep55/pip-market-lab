"""Recheck the same-SOL diagnostic, boundaries and independent review."""
from pathlib import Path
from fractions import Fraction as F
import json,hashlib,sys,subprocess

HERE=Path(__file__).resolve().parent
TEAM=HERE.parent/'teams/selection_gap_review'
H=lambda b:hashlib.sha256(b).hexdigest()
RESULT='ed71d46e828851112ae7492f88608187ba7f3615a6bee1e6eed165f022db144a'
R='5763533e7b793d08c4d92e40ce423bc81ad43572e8cd5e6db4f8e8127405bb71'


def check(x):
    if not x:raise ValueError('ledger disagreement')


def pin(p,h):
    check(p==p.resolve())
    b=p.read_bytes()
    check(H(b)==h)
    return b


def main():
    a=json.loads(pin(HERE/'Results.json',RESULT))
    b=json.loads(pin(TEAM/'Check.json',R))
    pin(HERE/'attribute.py',a['method'])
    pin(HERE/'Plan.md',a['design'])
    pin(TEAM/'verify.py',b['code_sha256'])
    pin(TEAM/'Challenge.json','0558458706c5bcf5f0f5cdd9e310eb6895b3083cca55f39db8a8627d701fdc5c')
    check(b['receipt']==a['source'] and b['protocol']==a['plan'])
    result=subprocess.run([sys.executable,'-B','-I','-S',str(TEAM/'verify.py')],capture_output=True,timeout=75,check=True)
    check(json.loads(result.stdout)==b)
    overlap=0
    votes=[]
    for k,t in a['paths'].items():
        g,i=k.split('-')
        v=b['paths'][g][i]
        overlap+=v['coverage']['overlapping_entries']
        check(v['rule']==t['label'] and v['hours']==t['hours'])
        check(v['coverage']['sol_selected']==t['self_sol'])
        for name,y in [('actual','ledger'),('actual_timed','timed')]:
            c,d=v[name],t[y]
            check(c['trades']==d['count']and c['charges']==d['cost']and c['variable_and_floor']==d['variable'])
            check(all(c[key]==d[key]for key in ['gross','fixed','net']))
            check(d['principal']==d['count']*620000)
        check(t['stopped']['count']==v['actual']['stops'] and t['stopped']['net']==v['actual']['stopped_net'])
        check(t['sol_stop_count']==v['sol']['stops'])
        for f,m in [('sol','actual'),('sol_timed','actual_timed')]:
            x=t[f]
            check(not x['gaps'] and x['compared']==x['count']==v[f]['trades'])
            for z in ['gross','net']:
                check(F(x[z]['control'])==v[f][z] and x[z]['selected']==v[m][z] and
                      F(x[z]['gap'])==v[m][z]-v[f][z])
        votes.append((t['ledger']['net'],v['sol']['net']))
    check(len(votes)==19)
    base=620000
    fixed=6200
    rate=F(998,1000)**2
    flat=F(base+fixed,base)/rate-1
    check(int(base*(1+flat)*rate)==base+fixed)
    low=F(140,10000)
    high=F(141,10000)
    check(base*(1+low)*rate<base+fixed<base*(1+high)*rate)
    info=dict(checked=len(votes),profitable_selected=sum(x>0 for x,y in votes),
           profitable_sol=sum(y>0 for x,y in votes),better=sum(x>y for x,y in votes),worse=sum(x<y for x,y in votes),
           tied=sum(x==y for x,y in votes),better_but_negative=sum(0>x>y for x,y in votes),
           sol_overlaps=overlap,level=str(flat),level_pct=round(float(flat)*100,9),
           operator=RESULT,review=R,method=H(Path(__file__).read_bytes()))
    p=HERE/'Match.json'
    raw=(json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(raw)
    check(p.read_bytes()==raw)
    print(info)


if __name__=='__main__':main()
