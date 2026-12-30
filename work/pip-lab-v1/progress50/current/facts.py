"""Read the existing reconciliations and handoffs as one current decision view. No strategy simulation."""
from pathlib import Path
import csv,hashlib,io,sys,json
from collections import Counter,defaultdict
from datetime import datetime
from decimal import Decimal as D,ROUND_HALF_UP
if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)):
    raise RuntimeError('Use Python 3.12 -B -I -S')
HERE=Path(__file__).resolve().parent
P=HERE.parent
DEST=P.parents[2]/'outputs/Pip-Strategies'
traces={}
keys={'plurality':('Nine methods','Choose the most popular coin among nine methods. Require at least two to name it. Skip ties.'),
      'weekly':('Weekly strength','Keep the original pick only if the week still gained after its strongest hour was removed.'),
      'original':('Original','Follow the strongest eligible daily move in a rising market, or a deeply depressed coin in a falling market.'),
      'confirmed':('Second opinion','Require at least one other selection method to agree with the weekly pick.'),
      'impulse':('Six-hour rise','Keep the original pick only after a rise greater than 0.5% over six hours.'),
      'rotate':('Alternate coins','Apply the weekly test after excluding the coin sold most recently.'),
      'size':('Check size first','Skip coins that would not fit the budget at the previous close, then apply the weekly test.'),
      'both':('Size and rotation','Apply both the budget check and the last-coin exclusion, then the weekly test.')}
PERIODS={'early':('Earlier','8 Jul 2024','24 Jul 2025',11),'later':('Later','1 Aug 2025','27 Dec 2026',16),
         'recent':('Restart','1 Aug 2026','27 Dec 2026',4)}
FEES=('0','200','310','3100')
PINS={'Agreement.json':'3181271b92f44e4d6397708c9d88c4ef3ac3e1e2587c0c00ad4bf245f183fd70',
      'transfer/Receipt.json':'4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315',
      'affordable/Agreement.json':'cd066df113e49e0ca83a446bb04c6f1569ded1e688869cc6cafcaa34f01a44b1',
      'support/Agreement.json':'07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5',
      'preflight/Verified.json':'513153f500d53973a617d41c8560e2dff784fb615470891e5050bfdbc691953f',
      'support/Extension.json':'4bbbd14559abdaa3f0593d9dd361572ad51abaa068b1a43e2c4ab92c5fcb822d'}
def sha(x):return hashlib.sha256(x).hexdigest()
def read(n):
    p=P/n
    assert p==p.resolve() and p.is_relative_to(P) and p.is_file()
    raw=p.read_bytes()
    assert traces.setdefault(n,sha(raw))==sha(raw)
    if n in PINS:assert traces[n]==PINS[n]
    return raw
def obj(n):return json.loads(read(n))
def pack(d):return (json.dumps(d,default=str,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def keep(p,blob,save):
    assert p==p.resolve() and p.parent in (HERE,DEST)
    if save and not p.exists():
        with p.open('xb')as f:f.write(blob)
    assert p.read_bytes()==blob
    return sha(blob)
def files():
    for n in PINS:read(n)
    base=obj('Agreement.json')
    assert base['fields']==4200 and sha(read('Screen.json'))==base['sha']['Screen.json']
    assert obj('transfer/Agreement.json')['own']==PINS['transfer/Receipt.json']
    for name in ('affordable/','support/'):
        v=obj(name+'Agreement.json')
        assert (v.get('match')or v.get('aligned')) and sha(read(name+'Receipt.json'))==(v.get('receipt')or v.get('ledger'))
    for name in ('transfer/','affordable/','support/',''):
        for n,col in (('Accounts.csv','accounts'),('Sales.csv','trades')):
            assert sha(read(name+n))==(obj(name+'Receipt.json')['files'][n] if name else obj('Screen.json')[col])
    h=obj('preflight/Verified.json')
    assert all(sha(read(n))==value for n,value in h['fingerprints'].items())
    assert len(h['leads'])==5 and h['workers']==45 and len(h['share_review'])==1
    ext=obj('support/Extension.json')
    assert ext['all_earlier_upper_bounds_apply'] and len(ext['checks'])==8
    assert sha(read('mix/Result.json'))==ext['bounds']
    assert sha(read('support/Choices.json'))=='7bdaf5692e663f6916ecd00ddd54e6e339e4dc4dec0a7c1f9578b4bd63147098'
    return h
def rows(name):
    labels={'original':'original','robustness/omit_jump':'weekly','costs/impulse':'impulse'}
    for source in ('','transfer/','affordable/','support/'):
        for r in csv.DictReader(io.StringIO(read(source+name).decode('ascii')),strict=True):
            if source in ('','transfer/'):
                if r['rule']not in labels:continue
                if source and r['period']!='early':continue
                period='early' if source else {'all':'later','recent':'recent'}[r['span']]
                method=labels[r['rule']]
            else:
                period=r['period']
                method=r['strategy']
                if method in ('weekly','usual'):continue
            assert period in PERIODS and method in keys and r['micro'] in FEES
            yield (method,period,r['micro']),r
def parse():
    accounts={}
    tx=defaultdict(list)
    for key,r in rows('Accounts.csv'):
        assert key not in accounts and int(r['missing'])==int(r['unresolved'])==0
        accounts[key]=r
    for k,row in rows('Sales.csv'):
        tx[k].append(row)
    assert len(accounts)==96 and set(accounts)==set(tx)
    return accounts,tx
def percent(start,end):
    if start<=8:return D(0)
    if end>=8:return D(100)
    return min(D('99.9'),(100*(start-8)/(start-end)).quantize(D('.1'),rounding=ROUND_HALF_UP))
def summarize(k,r,ledger):
    name,period,cost=k
    m=Counter()
    t=Counter()
    wins=0
    high=cash=D(8)
    largest=draw=gross=D(0)
    last=None
    data=[]
    for row in ledger:
        when=row['exit']
        assert (not last or last<row['decision']) and row['decision']<row['entry']<=when
        last=when
        net=D(row['credit'])-D(row['debit'])
        assert net==D(row['net'])
        cash+=net
        assert cash==D(row.get('closed',row.get('settled')))
        high=max(cash,high)
        draw=max(draw,high-cash)
        largest=max(largest,net)
        m[when[:7]]+=net
        t[row['symbol']]+=net
        wins+=int(net>0)
        gross+=D(row['gross'])
        if cost=='0':
            data.append([int(datetime.fromisoformat(when).timestamp()),row['symbol'],str(net),str(cash)])
    assert int(r['sales'])==len(ledger) and int(r['positive'])==wins and cash==D(r['cash']) and draw==D(r['drawdown'])
    assert cash-largest==D(r['no_best']) and cash-max(D(0),*t.values())==D(r['no_asset'])
    assert D(r['cost'])==gross-(cash-8)
    full=[k for k in m if k not in ('2024-07','2025-07','2026-12')]
    leader=max(t,key=t.get)
    rec=dict(cash=cash,trades=len(ledger),best=cash-largest,asset=D(r['no_asset']),passive=D(r['passive']),
             top=leader if t[leader]>0 else '',contribution=max(D(0),t[leader]),fees=D(r['cost']),
             draw=draw,gross=gross,wins=wins,months=sum(m[u]>0 for u in full),allMonths=PERIODS[period][3])
    if data:rec['plot']=data
    return rec
def facts():
    proof=files()
    accounts,tx=parse()
    result={}
    for name,(label,how)in keys.items():
        result[name]=dict(label=label,how=how)
        for p in PERIODS:
            settings={f:summarize((name,p,f),accounts[name,p,f],tx[name,p,f])for f in FEES}
            base=settings['0']
            tests=[settings['200']['cash'],base['best'],base['asset']]
            assert base['cash']-base['asset']==base['contribution']
            assert all(settings[q]['trades']>0 for q in FEES)
            result[name][p]=dict(settings=settings,covers=[percent(base['cash'],end)for end in tests],
                passes=sum(n>8 for n in (base['cash'],*tests[:2])))
    original=obj('evidence/Steps.json')
    revised=obj('evidence/round3/Steps.json')['candidates']
    for n,file in (('original',original),('weekly',revised['robustness/omit_jump']),('impulse',revised['costs/impulse'])):
        item=result[n]['later']
        assert item['passes']==file['goals']['passed']
        for calc,b in zip(item['covers'][:2],file['bars'],strict=True):
            assert abs(calc-D(str(b['fill_percent'])))<D('.051')
    dispatch=obj(proof['queue'])
    assert len(dispatch)==5 and [q['team']+'/'+q['owner']for q in dispatch]==[h['owner'] for h in proof['handoff']]
    checks=obj('support/Choices.json')['counts']['later']['inherited']
    evidence=dict(teams=len(proof['leads']),assignments=proof['assignments'],overlap=proof['overlap']['overlap'][0],
        screen=checks,sample=obj('evidence/round3/Queue.json')[0])
    assert evidence['sample']['done']==0 and evidence['sample']['total']==100
    return dict(methods=result,dates=PERIODS,queue=dispatch,evidence=evidence)
if __name__=='__main__':
    mode,=sys.argv[1:]
    assert mode in ('save','verify')
    report=facts()
    pin=keep(HERE/'Evidence.json',pack(report),mode=='save')
    proof=keep(HERE/'Inputs.json',pack(dict(sources=traces,output=pin,code=sha(Path(__file__).read_bytes()))),mode=='save')
    print(pin,proof)
    print(len(traces),sum(len(v[p]['settings']['0']['plot'])for v in report['methods'].values()for p in PERIODS))
    for n,s in report['methods'].items():print(n,s['later']['covers'],[s[p]['passes'] for p in PERIODS])
