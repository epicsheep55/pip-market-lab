"""Reconciled figures for one $8 study. Use checked ledgers. No simulation, I/O outside the study or live feed."""
from pathlib import Path
import hashlib,sys
BOX=Path(__file__).resolve().parent
CUR=BOX.parent/'current'
for script,expected in [('build.py','544207d2eea45e11b08f4ab1a48c4024b2be4356147c44ebd328fa020dad1468'),
        ('facts.py','f1c3c1c1ca0f2fd20402c4fa9b05addb867b2be768cdb18c57001346c9992423')]:
    assert hashlib.sha256((CUR/script).read_bytes()).hexdigest()==expected
sys.path.insert(0,str(CUR))
from build import *
from collections import deque
SOURCE={
    'current/Record-682c62eae87c.json':'682c62eae87cef2836ca51c6c56d3ee8aaa877b07c710a4d21ec52fba9fadfaf',
    'continuation/Agreement.json':'4352f1fad4c9fa19863d510790f8ad9ba70ee2d7384eaa03c4cd6319b698b7d6',
    'continuation/Missing-agreement.json':'4ededfd75edc1cf47b7312b2c9037189c600852a5ad6f5a5079fcedb87b861c5',
    'ideas/round17/Summary.csv':'c08b78d4ada1ed3b30cafeb74a751a204c99475736fda228529bc3cc352627db',
    'ideas/round17/Monthly.csv':'8cd53b7818fb5341eb188ef7e778e89710e1266b6d3092d3695b86d130a9faaa',
    'ideas/round17/Agreement.json':'a60ee9853aee74fc4b0c4c0adf53c682362160416aea71a2b14833b32c8df46d',
    'robustness/round17/Windows.csv':'d4c4c3410d777f65f6d1bd60aff7be5de8d121d499e9cdc94b1c606fbef7c1a8',
    'robustness/round17/Bounds.md':'845b5c44abd314df8d1bf7b10ac1d64e09ddadc91495d972b85131a9d0645d02',
    'costs/round16/Costs.csv':'88a31cb76dbb5a0b92f5d77bfdc57c5c1653eb1b3d336a5aa06cab02fea330d6',
    'timing/Agreement.json':'9e79d83db732aeb56612865ec1b79cb31ba66a8ed747a76cd9a2d0cfda5cc3f9'}
def records(k):return list(csv.DictReader(io.StringIO(read(k).decode('ascii')),strict=True))
def save_doc(path,blob,save):
    assert path==path.resolve() and path.parent in (BOX,DEST)
    if save and not path.exists():
        with path.open('xb')as f:f.write(blob)
    assert path.read_bytes()==blob
    return sha(blob)
def valid():
    for k,h in SOURCE.items():assert sha(read(k))==h
    for k,h in obj('current/Record-682c62eae87c.json')['sources'].items():assert sha(read(k))==h,k
    for ok,receipt,item in [('Agreement.json','Receipt.json','operator'),('Missing-agreement.json','Missing-receipt.json','first')]:
        a='continuation/'+receipt
        assert sha(read(a))==obj('continuation/'+ok)[item]
        for k,h in obj(a)['files'].items():assert sha(read('continuation/'+k))==h
    for k,h in obj('timing/Agreement.json')['source'].items():assert sha(read(k))==h
    prior=existing()
    files()
    ac,tx=parse()
    def key(r):return ('continuation',r['period'],r['micro'])
    for r in records('continuation/Accounts.csv'):
        k=key(r)
        assert k not in ac and not int(r['unresolved'])
        ac[k]=r
    for r in records('continuation/Sales.csv'):tx[key(r)].append(r)
    assert len(ac)==len(tx)==108 and ac.keys()==tx.keys()
    return prior,ac,tx
def by_month(p,series,cash):
    dates=PERIODS[p]
    first=datetime.strptime(dates[1],'%d %b %Y').strftime('%Y-%m')
    final=datetime.strptime(dates[2],'%d %b %Y').strftime('%Y-%m')
    line={}
    month=first
    while month<=final:
        partial=month in ('2024-07','2025-07','2026-12')
        line[month]=dict(month=month,partial=partial,net=D(0),sales=0)
        n=int(month[:4])*12+int(month[-2:])
        month=f'{n//12:04d}-{n%12+1:02d}'
    for r in series:
        a=line[r['exit'][:7]]
        a['net']+=D(r['net'])
        a['sales']+=1
    assert D(8)+sum(z['net']for z in line.values())==D(cash)
    full=[x for x in line.values()if not x['partial']]
    assert len(full)==dates[3]
    leader=max((x for x in full if x['net']>0),key=lambda r:r['net'],default={'month':'','net':D(0)})
    return dict(months=list(line.values()),count=len(full),wins=sum(z['net']>0 for z in full),total=sum(x['net']for x in full),
       bestMonth=leader['month'],bestNet=leader['net'],excluding=D(cash)-leader['net'])
def hundred(series):
    window=deque()
    tokens=Counter()
    gain=D(0)
    stats=[[],[],[]]
    for item in series:
        k=item['symbol'];x=D(item['net'])
        window.append((k,x))
        tokens[k]+=x
        gain+=x
        if len(window)>100:
            old,amount=window.popleft()
            gain-=amount
            tokens[old]-=amount
        if len(window)==100:
            stats[0].append(gain)
            stats[1].append(gain-max([D(0)]+[r[1]for r in window]))
            stats[2].append(gain-max([D(0)]+list(tokens.values())))
    assert len(stats[0])==max(0,len(series)-99)
    return dict(count=len(stats[0]),outcomes=[dict(positive=sum(x>0 for x in group),worst=min(group),highest=max(group))
              for group in stats]if stats[0]else None)
def verify_extras(study):
    for r in records('ideas/round17/Summary.csv'):
        for method,prefix in (('continuation','c_'),('plurality','d_')):
            month=study[method][r['period']][r['micro']]['monthly']
            assert month['bestMonth']==r[prefix+'best_month']and month['wins']==int(r[prefix+'positive'])
            assert month['count']==int(r['complete'])
            for a,b in [('total','complete_net'),('bestNet','best_net'),('excluding','total_ex_best')]:
                offset=8 if a=='excluding'else 0
                assert month[a]==D(r[prefix+b])+offset
    for r in records('robustness/round17/Windows.csv'):
        agg=study[r['method']][r['period']][r['micro']]['hundred']
        assert agg['count']==int(r['windows'])
        if agg['count']:
            case=agg['outcomes'][['net','no_best','no_asset'].index(r['test'])]
            assert case['positive']==D(r['positive']) and case['worst']==D(r['min_net']) and case['highest']==D(r['max_net'])
        else:assert agg['outcomes']is None and not r['positive']
def build_all():
    d,ac,tx=valid()
    settings=d['methods']
    new=settings['continuation']=dict(label='Longer hold',how='Use the combined vote. Hold another day only when estimated proceeds after costs set a new high above the purchase cost.')
    study={}
    for method in settings:
        study[method]={}
        for p in PERIODS:
            study[method][p]={}
            results={}
            for f in FEES:
                k=(method,p,f)
                single=results[f]=summarize(k,ac[k],tx[k])
                if method!='continuation':
                    assert json.loads(pack(single))==settings[method][p]['settings'][f]
                if f not in ('0','200'):continue
                monthly=by_month(p,tx[k],single['cash'])
                assert monthly['wins']==single['months']
                leader=max((r for r in tx[k]if D(r['net'])>0),key=lambda b:D(b['net']),default=None)
                example=[leader[k0]for k0 in ('symbol','exit','net')]if leader else None
                assert single['cash']-(D(example[2])if example else 0)==single['best']
                study[method][p][f]=dict(monthly=monthly,hundred=hundred(tx[k]),winner=example)
            if method=='continuation':
                base=results['0']
                amounts=[results['200']['cash'],base['best'],base['asset']]
                new[p]=dict(settings=results,covers=[percent(base['cash'],x)for x in amounts],passes=sum(x>8 for x in [base['cash'],*amounts[:2]]))
    assert len(study)==9
    verify_extras(study)
    d['details']=study
    d['costDiff']={p:{}for p in PERIODS}
    for r in records('costs/round16/Costs.csv'):
        p,f=r['period'],r['micro']
        a=new[p]['settings'][f]
        assert a['cash']==D(r['continuation_cash'])
        assert D(settings['plurality'][p]['settings'][f]['cash'])==D(r['daily_cash'])
        amounts=[D(r[k])for k in ('gross_change','price_tick_saved','fees_saved')]
        assert sum(amounts)==D(r['net_change'])==a['cash']-D(r['daily_cash'])
        d['costDiff'][p][f]=dict(raw=amounts[0],prices=amounts[1],fees=amounts[2],change=sum(amounts),
              free=D(r['continuation_all_refunded']),no_top_free=D(r['continuation_without_top_all_refunded']))
    d['absence']={p:{m:{}for m in ('0','200')}for p in ('early','later')}
    for r in records('continuation/Missing-accounts.csv'):
        d['absence'][r['period']][r['micro']][r['omitted']]=r['cash']
    assert all(len(x)==8 for d0 in d['absence'].values() for x in d0.values())
    d['reuse']=obj('continuation/Missing-agreement.json')['coverage']
    return d
def create_data(save):
    model=build_all()
    digest=save_doc(BOX/'Evidence.json',pack(model),save)
    sealed=save_doc(BOX/'Inputs.json',pack(dict(output=digest,files=traces,script=sha(read('proof/inputs.py')))),save)
    print(digest,sealed,len(traces))
    print('records',len(model['methods'])*12,'months',sum(len(m['monthly']['months']) for method in model['details'].values()for p in method.values()for m in p.values()),
        'windows',sum(m['hundred']['count']for method in model['details'].values()for p in method.values()for m in p.values()))
    for k,val in model['methods']['continuation'].items():
        if k in PERIODS:print(k,val['covers'],val['settings']['0']['months'])
if __name__=='__main__':
    op,=sys.argv[1:]
    assert op in ('save','verify')
    create_data(op=='save')
