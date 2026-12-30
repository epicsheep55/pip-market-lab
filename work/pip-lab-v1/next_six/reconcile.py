"""Independent output reconciliation. Only synthetic panels before the cut-off."""
import csv, io, json, random, sys
from datetime import datetime, timezone
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
ALT=HERE.parent/'teams/next_six_verify'
ACTIVE=('Separate','Joint','Fixed')
KEYS=ACTIVE+('Hold','SOL','Cash')
COSTS=('standard','stress','low')
REASONS={'hold':'end','time':'scheduled','low_stop':'stop','opening_stop':'gap','profit':'profit signal'}
SEAL='c53ea2daaf7a8938699077ef085857c787e37ac96a66de9873ba87496f385da4'
OTHER='c8082391dd491ab4f12835d12fc7b6dec8fd61fd7c9e8119901bc9de920c8ec2'
def need(v,detail='reconciliation mismatch'):
    if not v:raise ValueError(detail)
def sha(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def rows(p):return list(csv.DictReader(io.StringIO(p.read_text(encoding='utf8'))))
def write(name,info):
    b=(json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    p=HERE/name
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(p.read_bytes()==b,name)
    print(name,sha(p))
def frozen():
    need(sha(HERE/'Code.json')==SEAL and sha(ALT/'Freeze.json')==OTHER,'execution seals')
    for base,files in ((HERE,read(HERE/'Code.json')),(ALT,read(ALT/'Freeze.json')['implementation'])):
        for k,v in files.items():need(sha(base/k)==v,k)
def normsig(t):
    return None if t is None or t=='' else int(t)
def compare(a,ledger,windows,upper,b,rep,bounds):
    if not a['primary_available']:
        need(b['missing_primary'] and not ledger and not windows and not upper and not bounds,'partial')
        return dict(complete=False,reason='primary missing',primary_missing=len(b['missing_primary']))
    need(not b['missing_primary']and b['known_decision_count']==6,'roster')
    full={}
    for r in ledger:
        key=(r['cost'],r['mode'],r['name'],int(r['entry']))
        need(key not in full,'repeated leg')
        full[key]=(int(r['exit']),normsig(r['signal']),r['reason'],int(r['gross']),int(r['fees']),int(r['net']))
    need(len(full)==len(rep),'sale count')
    used=set()
    for r in rep:
        key=(r['cost'],r['rule'],r['name'],int(r['entry']))
        need(key in full and key not in used,'rep leg')
        used.add(key)
        need(full[key]==(int(r['exit']),normsig(r['signal']),REASONS[r['reason']],int(r['gross'])-620000,int(r['costs']),int(r['net'])),str(key))
    choices={d['t']:(d['rising'],d['selected'])for d in b['decisions']}
    need(len(choices)==6 and set(choices)==set(range(20,121,20)),'six clocks')
    trial={(r['cost'],r['mode'],int(r['window'])):r for r in windows}
    need(len(trial)==len(windows)==54,'windows')
    matched=0
    for cost in COSTS:
        y=a['cases'][cost]
        ref=b['comparisons'][cost]
        need(y['beat']==ref['separate_beats_active_and_cash'] and y['positive_upper_bounds']==ref['positive_bounds'] and
               y['possible_windows']==ref['positive_windows'] and y['max_upper_net']==ref['largest_bound'][cost],'optimism')
        for mode in KEYS:
            t=y[mode];v=b['reports'][cost][mode]
            if t is None:
                need(mode=='SOL' and v['status']=='unknown','missing sol')
                continue
            for key,refkey in [('sales','sales'),('wins','wins'),('final','ending_cash'),('net','net'),('gross','gross_change'),('fees','costs')]:
                need(t[key]==v[refkey],mode+' '+key)
            need(t['less_top']==(v['net_without_best_sale'] if v['sales'] else 0),'top')
            need(t['reasons']=={REASONS[k]:n for k,n in v['exit_types'].items()},'reasons')
            if mode in ACTIVE:
                parts=v['by_clock']
                need(len(parts)==6 and {w['t']for w in parts}==set(choices),'window count')
                for w in parts:
                    z=trial[cost,mode,w['t']]
                    need(choices[w['t']]==(int(z['positive']),z['selected'].split()),'rank')
                    need((w['bought'],w['rejected'],w['net'],w['cash'])==
                       (int(z['buys']),len(z['blocked'].split()),int(z['change']),int(z['balance'])),'funding')
            matched+=1
    cap={(x['cost'],int(x['window']),x['name']):(int(x['entry']),int(x['exit']),int(x['gross']),int(x['net']))for x in upper}
    need(len(cap)==len(upper)==216 and len(bounds)==len({(z['t'],z['name'])for z in bounds})==72,'bound count')
    for r in bounds:
        for cost in COSTS:
            need(cap[cost,int(r['t']),r['name']]==(int(r['entry']),int(r['exit']),int(r['gross'])-620000,int(r[cost])),'bounds')
    return dict(complete=True,matched_accounts=matched,decision_clocks=len(choices),funded_path_windows=54,
           sale_records=len(full),bounds=72,priced_bound_cases=len(cap),sol_missing=b['missing_SOL'])
def simulate():
    sys.path[:0]=[str(HERE),str(ALT)]
    import ledger as l, verify_six as v
    def pair(d):
        a=l.aggregate(d)
        b=v.evaluate({m:tuple(v.Candle(*row)for row in d[m])for m in d})
        return a,b
    out=[];denials=0;rejected=0
    rng=random.Random(179028)
    for i in range(15):
        d={}
        for sym in l.MARKETS+['SOL']:
            xs=[]
            for j in range(141):
                p=10000 if i==0 else rng.randint(9200,10800)
                lo=p if i==0 else (p*81//100 if 4<=i<=6 else p-rng.randint(0,1700))
                hi=p if i==0 else p+rng.randint(0,1700)
                last=lo if i in (1,2) else rng.randint(lo,hi)
                xs.append(l.Bar(*map(F,(p,hi,lo,last))))
            d[sym]=xs
        if i==12:d.pop('SOL')
        if i==13:d.pop('BTC')
        if i==14:d={}
        a,b=pair(d)
        proof=compare(*a,*b)
        out.append(proof)
        if not proof['complete']:continue
        for t in l.CLOCKS:
            baseline=l.decision(d,t)
            other=v.decision({k:[v.Candle(*r)for r in rows[:t]]for k,rows in d.items()},t)
            need(baseline==(other['rising'],other['selected']),'history only')
        denials+=sum(len(w['blocked'].split())for w in a[2])
        for sub,key in [(1,'net'),(2,'balance'),(3,'exit')]:
            if not a[sub]:continue
            a[sub][0][key]+=1
            try:compare(*a,*b)
            except ValueError:rejected+=1
            else:raise ValueError('corruption accepted')
            a[sub][0][key]-=1
    write('JointControls.json',dict(kind='synthetic only',operator=SEAL,second=OTHER,matcher=sha(Path(__file__)),
        experiments=out,denials=denials,rejected_corruptions=rejected))
    print('synthetic controls',len(out),sum(x.get('sale_records',0)for x in out),denials,rejected)
def observed():
    need(datetime.now(timezone.utc)>=datetime(2026,12,28,22,26,tzinfo=timezone.utc),'too early')
    method=sha(Path(__file__))
    need(read(HERE/'JointControls.json')['matcher']==method,'checker changed')
    a=read(HERE/'Results.json');p=read(ALT/'Receipt.json')
    need(sha(HERE/'Received.json')==a['requests'],'input manifest')
    for folder,group in [(HERE,a['files']),(ALT,p['sha256'])]:
        for k,h in group.items():need(sha(folder/k)==h,k)
    if a['primary_available']:
        need(a['sources']=={k:v['sha256'] for k,v in p['prices'].items()if v.get('validated_bars')==141},'input tape')
        for k,h in a['sources'].items():need(sha(HERE/'prices'/(k+'.csv'))==h,'input digest')
    proof=compare(a,rows(HERE/'Sales.csv'),rows(HERE/'Windows.csv'),rows(HERE/'Upper.csv'),
                   read(ALT/'Summary.json'),rows(ALT/'Sales.csv'),rows(ALT/'Bounds.csv'))
    print(proof)
    write('Match.json',dict(kind='public price observations only',designs=[SEAL,OTHER],checker=method,
      controls=sha(HERE/'JointControls.json'),operator=sha(HERE/'Results.json'),independent=sha(ALT/'Receipt.json'),
      time_flags=p['file_clock_flags'],comparison=proof))
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'python flags')
    frozen()
    {'practice':simulate,'compare':observed}[sys.argv[1]]()
