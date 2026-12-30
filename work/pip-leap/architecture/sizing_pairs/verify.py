"""Audit the paired Raydium calculations locally. Does not access live markets."""
from pathlib import Path
import json,hashlib,sys
from types import ModuleType
from fractions import Fraction as F
from statistics import median
from collections import Counter
HERE=Path(__file__).resolve().parent
METHOD='38e9c5e2f49c9c51eaa8f5e5f36c20571ba7ff4aa8869235c1283bcafbbfc050'
RECEIPT='20f0535d6e76e2eb5f2f306730e0a84de05f6e5ce33199ac9926b5246a2a42bb'
def ok(x,msg='different evidence'):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def get(f):
    ok(f.resolve()==f and not f.is_symlink() and f.is_file()and f.stat().st_size<=10_000_000)
    return f.read_bytes()
def manifest(d):return ''.join(sha(v)+'  '+k+'\n'for k,v in sorted(d.items())).encode()
FILES=('Method.md','Inputs.json','measure.py','Depth-kit.zip','Range-kit.zip','Results.json','Replay.md','verify.py','Cases.csv')
def check_files(p):
    f={k:get(p/k)for k in FILES}
    ok(manifest(f)==get(p/'SHA256SUMS'))
    ok(sha(f['Inputs.json'])==METHOD and sha(f['Results.json'])==RECEIPT)
    old=json.loads(f['Inputs.json'])
    for key,h in (old['studies']|old['files']).items():ok(sha(f[key])==h,key)
    return f
def engine(f):
    ok(sha(f['Inputs.json'])==METHOD)
    code=f['measure.py']
    ok(sha(code)==json.loads(f['Inputs.json'])['files']['measure.py'])
    m=ModuleType('pinned_measure');m.__file__=str(HERE/'measure.py')
    exec(compile(code,m.__file__,'exec'),m.__dict__)
    return m
def check_value(v):return None if v is None else F(v)
def pair_name(values):return ('neither','larger_only','smaller_only','both')[int(values[0])*2+int(values[1])]
def med(v):return None if not v else str(median(v))
def independent(out):
    cases=set();orig={}
    ok(len(out['sheets'])==2)
    for g,amounts in zip(out['sheets'],((420000,500000),(620000,750000)),strict=True):
        ok(tuple(g['amounts'])==amounts)
        keys=set()
        for m in g['rows']:
            case=m['sample'],m['index'],m['symbol'],m['path']
            ok(case not in keys)
            keys.add(case)
            ok(len(m['comparisons'])==3)
            ok(orig.setdefault(case,(m['opening'],m['ending'],m['sol'],m['linked']))==(m['opening'],m['ending'],m['sol'],m['linked']))
        expected={(c,i,x,v)for c,l in [('Depth',9),('Ranges',2)]for i in range(1,l+1)for x in ('JUP','RAY','PYTH')for v in ('direct','bridge')}
        ok(keys==expected)
        cases.update(keys)
        for k,(q,fee) in enumerate(zip(g['summary'],(50000,5000,0),strict=True)):
            priced=Counter();won=Counter();gaps=[];lift=[];starts=set()
            rr=[[],[]];openings=[[0]*3 for x in rr]
            for m in g['rows']:
                sol=[check_value(v)for v in m['sol']]
                net=[];before=[]
                for j,(name,amt)in enumerate(zip(('small','large'),amounts)):
                    side=m[name]
                    ok(side['amount']==amt and type(side['steps'])is int and side['steps']>=0)
                    cash=F(amt,1000000)
                    sold=side['sale'];lot=side['lot']
                    ok((sold is None)==(side['why']is not None))
                    if sold is not None:
                        ok(type(sold)is int and sold>0 and type(lot)is int and lot>0 and m['linked']is True)
                        ok(900<=m['ending']-m['opening']<=1140 and side['steps']>=(2 if m['path']=='direct'else 4))
                    v=side['tests'][k];ok(v['charge']==fee)
                    hold=767350 if m['path']=='direct'else 1521825
                    ok(side['held']==hold)
                    for pos,(key,count) in enumerate([('fit',0),('with_deposit',hold)],1):
                        within=None if sol[0]is None else cash+sol[0]*F(count+fee,10**9)<=F(82,100)
                        ok(v[key]is within,'opening cap')
                        if within:openings[j][pos]+=1
                    if sol[0]is not None:openings[j][0]+=1
                    gross=ratio=None
                    if None not in sol and sold is not None:
                        proceeds=F(sold,10**6)
                        gross=(proceeds/cash-1)*10_000
                        reserve=sum(sol)*F(fee,10**9)
                        ratio=((proceeds-reserve)/cash-1)*10000
                    ok(check_value(v['bps'])==ratio,'net outcome')
                    before.append(gross);net.append(ratio)
                c=m['comparisons'][k]
                pair=pair_name([v is not None for v in net])
                ok(c['priced']==pair)
                priced[pair]+=1
                if pair!='both':
                    ok(c['delta']is c['fee_delta']is c['win']is None)
                    continue
                starts.add((m['sample'],m['index']))
                wins=pair_name([v>0 for v in net])
                ok(c['win']==wins)
                won[wins]+=1
                for j,v in enumerate(net):rr[j].append(v)
                delta=net[0]-net[1]
                charges=net[0]-before[0]-net[1]+before[1]
                ok(F(c['delta'])==delta and F(c['fee_delta'])==charges)
                gaps.append(delta);lift.append(charges)
            ok(q['fee']==fee and q['planned']==len(keys)and q['windows']==len(starts))
            ok(q['same_prices']==len(gaps)==sum(won.values()))
            ok(q['available']==dict(priced)and q['positive']==dict(won))
            ok([med(b) for b in [*rr,gaps,lift]]==[q[t]for t in ('small','large','middle_delta','middle_charge')])
            ok(q['cap']==[dict(opening_marks=h[0],fit=h[1],with_deposit=h[2])for h in openings])
    return len(cases)
def cases(data):
    import io,csv
    from datetime import datetime,timezone
    f=io.StringIO()
    w=csv.writer(f)
    w.writerow('source window asset path open_utc close_utc fee_lamports_each_side principal_usdc_micros buy_token_atoms sale_usdc_micros hold_lamports fits_open_no_deposit fits_open_with_deposit change_micro_usdc change_pct status'.split())
    def iso(t):return datetime.fromtimestamp(t,timezone.utc).isoformat() if t else ''
    for s in data['sheets']:
        for t in s['rows']:
            for n in ('small','large'):
                h=t[n]
                for u in h['tests']:
                    pct=change=''
                    status='missing'
                    if u['bps']is not None:
                        pct=f"{float(F(u['bps'])/100):.9f}"
                        change=f"{float(F(u['bps'])*h['amount']/10000):.7f}"
                        status='modeled'
                    w.writerow([t['sample'],t['index'],t['symbol'],t['path'],iso(t['opening']),iso(t['ending']),
                        u['charge'],h['amount'],h['lot'],h['sale'],h['held'],u['fit'],u['with_deposit'],change,pct,status])
    return f.getvalue().encode('utf-8-sig')
def verify(f):
    m=engine(f)
    b={name:f[name]for _,name,_,_ in m.BANKS}
    result=m.calculate(b)
    ok(m.encode(result)==f['Results.json'],'repricing changed')
    n=independent(result)
    ok(cases(result)==f['Cases.csv'])
    print(n,'market windows and routes verified across two size pairs and three network charges.')
    for s in result['sheets']:
        print(s['amounts'], 'micro-USDC', [(z['fee'],z['same_prices'],z['positive'])for z in s['summary']])
    return result
if __name__=='__main__':
    ok(len(sys.argv)==1)
    verify(check_files(HERE))
