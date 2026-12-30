"""Three prespecified adaptive weight sequences. Strictly offline, no model fitting."""
from pathlib import Path
from decimal import Decimal,ROUND_HALF_EVEN
from collections import Counter
from math import fsum
from statistics import median
import csv,sys,json,io,datetime as dt,hashlib
D=Path(__file__).resolve().parent
P=D.parent/'multi_asset'
PIN=D/'Seal.json'
def sha(b):return hashlib.sha256(b).hexdigest()
def h(p):return sha(p.read_bytes())
def check(q,msg):
    if not q:raise ValueError(msg)
def js(z):return (json.dumps(z,indent=1,sort_keys=True,allow_nan=False,ensure_ascii=True)+'\n').encode('ascii')
def saved(p,b):
    check(p.parent==D and p.resolve()==p,'output path')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b,'different edition '+p.name)
    return sha(b)
def files():
    check(h(P/'Lock.json')=='c3810abb8d0ad46a6abb8193e8edc2527f8957100e0d327be19ff9678b564475','source lock')
    check(h(P/'results/Evidence.json')=='aa5902b04f481692fed36fed29f1634655ba014902cc0dcde081d7e490d3723e','archive ledger')
    check(h(P/'Checked.json')=='2a4cb818e78083c9eb3a9cc8b059ecc83c9dfd55b1dbff9eaf7d6f58bbac4a87','original critique')
    for name,pin in json.loads((P/'Lock.json').read_bytes())['files'].items():
        check(h(D.parent/name)==pin,'input changed')
    for name,pin in json.loads((P/'results/Evidence.json').read_bytes())['digests'].items():
        check(h(P/'results'/name)==pin,'ledger changed')
    parts=[D/'Plan.md',D/'run.py',D/'tests.py',P/'Lock.json',P/'Checked.json',P/'results/Evidence.json']
    return {n.relative_to(D.parent).as_posix():h(n)for n in parts}
def load():
    import importlib.util
    spec=importlib.util.spec_from_file_location('historical',P/'engine.py')
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
def ca(x):
    v=Decimal(str(x))
    check(v.is_finite(),'finite cents')
    return int((v*100).quantize(Decimal(1),rounding=ROUND_HALF_EVEN))
def select(teams,scores,exclude=False,seats=1):
    check(set(teams)==set(scores)and len(set(teams))==len(teams),'score coverage')
    check(seats in (1,2),'seat count')
    names=[k for k in teams if not(exclude and k=='ai_growth')and scores[k]>0]
    return sorted(names,key=lambda q:-scores[q])[:seats]
def target(weights,picks,seats):
    check(len(set(picks))==len(picks)and len(picks)<=seats,'duplicate')
    coins=sorted(set().union(*(weights[k]for k in picks)))
    w={s:fsum(weights[k].get(s,0.)for k in picks)/seats for s in coins}
    check(all(0<v<=1 for v in w.values()) and fsum(w.values())<=1.00000001,'weights')
    return w
def ranks(teams,months,seq):
    records={}
    for r in seq:
        k=r['strategy']
        if k not in teams or r['mode']!='retain' or r['cost']!='standard':continue
        j=months.index(r['end'])
        check((j,k)not in records and j>=11 and r['start']==months[j-11] and int(r['months'])==12,'score boundaries')
        records[j,k]=ca(r['net'])
    return [{k:records[i-1,k] for k in teams} for i in range(12,len(months))]
def inputs(engine):
    months,spans,_=engine.price_history();base=engine.signals(spans)
    dates,spans=months[13:],spans[13:]
    check(dates[12]=='2017-01'and dates[60]=='2021-01'and dates[-1]=='2026-06'and len(dates)==126,'dates')
    teams=engine.FOLDERS
    with open(P/'results/Starts.csv',encoding='ascii',newline='')as f:sc=ranks(teams,dates,csv.DictReader(f))
    plans={n:[] for n in ('leader','two','exclude')}
    choices=[];targets=[]
    for i,s in enumerate(sc,12):
        weights={k:base[k][i] for k in teams}
        row=dict(month=dates[i],from_month=dates[i-12],to_month=dates[i-1],decision_day=spans[i-1][-1][0],first_session=spans[i][0][0])
        check(row['decision_day']<row['first_session'],'timing')
        for k in teams:row[k+'_cents']=s[k]
        for name in plans:
            n=2 if name=='two'else 1
            picks=select(teams,s,name=='exclude',n)
            row[name]='+'.join(picks)if picks else 'cash'
            w=target(weights,picks,n)
            plans[name].append(w)
            for ticker,x in list(w.items())+[('CASH',max(0.,1.-fsum(w.values())))]:
                targets.append(dict(month=dates[i],strategy=name,symbol=ticker,weight=x))
        choices.append(row)
    for k in ('blend','spy','qqq','fixed_ai',*teams,'cash'):
        plans[k]=base[k][12:]
    return spans[12:],plans,choices,targets
def tab(seq):
    f=io.StringIO();w=csv.DictWriter(f,fieldnames=tuple(seq[0]),lineterminator='\n')
    w.writeheader();w.writerows(seq)
    return f.getvalue().encode('ascii')
def measured(r,rec,late,yrs,sp,qq):
    check(len(rec)==114 and len(yrs)==103 and len(sp)==103 and len(qq)==103,'account shape')
    check(all(a['start']==b['start']==c['start']for a,b,c in zip(yrs,sp,qq)),'year date mismatch')
    amt=[m['net']for m in rec]
    growing=[dict(start=rec[j]['month'],net=fsum(amt[j:j+12]),opening=rec[j]['opening'],fresh=yrs[j]['net'])for j in range(103)]
    check(all(g['start']==y['start']for g,y in zip(growing,yrs)),'rolling shift')
    return dict(**r,mean=r['net']/114,without_best_month=r['net']-max(amt),first12=fsum(amt[:12]),first16=fsum(amt[:16]),
        later_net=fsum(amt[48:]),later_opening=rec[48]['opening'],late=late,best_month=max(amt),worst_month=min(amt),
        rolling_targets=sum(g['net']>=48000 for g in growing),best_rolling=max(growing,key=lambda r:r['net']),
        fresh_years=len(yrs),best_year=max(y['net']for y in yrs),worst_year=min(y['net']for y in yrs),
        median_year=median(y['net'] for y in yrs),winning_years=sum(y['net']>0 for y in yrs),
        beat_spy=sum(y['net']>ref['net']+.000001 for y,ref in zip(yrs,sp)),
        beat_qqq=sum(y['net']>ref['net']+.000001 for y,ref in zip(yrs,qq)),
        fresh_targets=sum(y['net']>=48000 for y in yrs),twelve_paid=sum(y['full_payouts']==12 for y in yrs))
def compare(pin):
    check(h(PIN)==pin and json.loads(PIN.read_bytes())['files']==files(),'modified')
    engine=load()
    spans,plans,choices,targets=inputs(engine)
    chosen=[r['leader']for r in choices]
    metrics=dict(selections=Counter(chosen),switches=sum(x!=y for x,y in zip(chosen,chosen[1:])),cash_targets=sum(not a for a in plans['leader']))
    runs=[];accounts=[];fresh=[];months=[];late=[]
    for cost in engine.COST:
        for mode in ('retain','pay'):
            data={}
            for name in plans:
                a,m=engine.run(spans,plans,name,cost,mode,0,114)
                ll,_=engine.run(spans,plans,name,cost,mode,48,66)
                yy=[engine.run(spans,plans,name,cost,mode,j,12)[0]for j in range(103)]
                check(abs(ll['net']-ll['paid']-ll['cash']+40000)<.000001 and abs(fsum(r['net'] for r in m)-a['net'])<.000001,'capital')
                data[name]=(a,m,ll,yy)
                accounts.append(a);months.extend(m);fresh.extend(yy);late.append(ll)
            for name,(a,m,ll,yy)in data.items():
                runs.append(measured(a,m,ll,yy,data['spy'][3],data['qqq'][3]))
    check((len(accounts),len(months),len(fresh),len(late))==(84,9576,8652,84),'count')
    final=js(dict(metrics=metrics,accounts=runs))
    check(json.loads(PIN.read_bytes())['files']==files(),'changed during playback')
    files_out={name+'.csv':tab(t) for name,t in [('Choices',choices),('Weights',targets),('Accounts',accounts),('Months',months),('Late',late),('Starts',fresh)]}
    files_out['Summary.json']=final
    digests={name:saved(D/name,b)for name,b in files_out.items()}
    sign=saved(D/'Result.json',js(dict(plan=pin,digests=digests)))
    print('result',sign,metrics)
    for r in runs:
        if r['cost']=='standard'and r['mode']=='retain':
            print(r['strategy'],'end %.2f mean %.2f late %.2f drop %.1f closes %d above %d rolling %d fresh %d'%
                 (r['cash'],r['mean'],r['late']['cash'],100*r['drawdown'],r['closures'],r['beat_spy'],r['rolling_targets'],r['fresh_targets']))
if __name__=='__main__':
    check(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12),'python')
    if sys.argv[1:]==['freeze']:
        check(not PIN.exists(),'already pinned')
        print(saved(PIN,js(dict(timestamp=dt.datetime.now(dt.timezone.utc).isoformat(),files=files()))))
    elif sys.argv[1:2]==['score']and len(sys.argv)==3:compare(sys.argv[2])
    else:raise SystemExit('freeze or score with pin')
