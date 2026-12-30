"""Only archived historical prices and a frozen ranking. No exchange or wallet I/O."""
import csv, hashlib, io, json, sys
from collections import Counter
from datetime import datetime, UTC
from decimal import Decimal as D
from pathlib import Path
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3,12) and __debug__
here=Path(__file__).resolve().parent
lab=here.parents[2]
old=lab/'teams'/'quantity_hold'
pins={
 "runs/brief29/margin/Plan.md": "982bd08b8626caca086936caf728c997523e98a989849ccfdb89d0214ffd6fa8",
 "teams/quantity_hold/Plan.md": "64d5e5042c73fe323eb961c568b81098ea50d4a29a6af5ae90ba9085b7e8eb6a",
 "teams/quantity_hold/record.py": "938021dde518d1b9c3779244b4dce9abdad3dc1f03a30c13ea16c2c1a1f35589",
 "teams/quantity_hold/replay.py": "361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4",
 "teams/quantity_hold/Source.json": "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e",
 "teams/quantity_hold/Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
 "teams/quantity_hold/Signals.csv": "85d451948be65747bd437bcad0531daaf4fda6ef87f50b7741f7e84afed93742",
 "teams/quantity_hold/Sales.csv": "a5a048b7d87b0546e1d0be29a6b135ac063eb2c70f710bf123ae74906c7f8ba9"
}
def hashed(path):
    assert path.is_relative_to(lab) and path.resolve()==path and path.is_file()
    return hashlib.sha256(path.read_bytes()).hexdigest()
for p,h in pins.items(): assert hashed(lab/p)==h
sys.path.insert(0,str(old))
import replay as v
import record
assert Path(v.__file__)==old/'replay.py' and Path(record.__file__)==old/'record.py'
sys.path.pop(0)
def rows(f):
    return csv.DictReader(io.StringIO((old/f).read_text('ascii')),strict=True)

def inputs():
    src=json.loads((old/'Source.json').read_bytes())
    assert set(src['sha256'])==set(v.TICKERS) and src['stopped']==False
    rules={s:v.Rule(**{k:D(x) for k,x in r.items()}) for s,r in json.loads((old/'Rules.json').read_bytes()).items()}
    assert set(rules)==set(v.TICKERS)
    book={}
    for name in v.TICKERS:
        file=lab/'venue_public'/(name+'.csv')
        assert hashed(file)==src['sha256'][name]
        book[name],q=v.parse(file.read_bytes())
        assert q['rows']==q['valid']==(v.ARCHIVE[1]-v.ARCHIVE[0])//v.H
        assert not q['missing'] and not q['invalid']
    signals=[]
    for r in rows('Signals.csv'):
        d=int(datetime.fromisoformat(r['decision_utc']).timestamp())
        assert r['symbol'] in (*v.TICKERS,'') and r['regime']!='missing'
        signals.append((d,r['symbol']))
    assert [x for x,_ in signals]==list(range(*v.WINDOWS['all'],6*v.H))
    return book,rules,signals,src['sha256']

def fit(cash,ref,rule,x):
    cap=v.terms(cash)
    if cap < v.FLOOR*(1+v.FEE)+x: return
    buy=v.ticked(ref,rule,10,True)
    cost=buy*rule.step*(1+v.FEE)
    n=(cap-x)//cost
    assert n*cost+x<=cap<(n+1)*cost+x
    units=n*rule.step
    value=buy*units
    if value<v.FLOOR or v.bounds(rule,buy,units,False): return
    stress=v.ticked(buy*v.STOP,rule,10,False)
    if v.bounds(rule,stress,units,False): return
    return v.Ticket(cap,buy,units,value,value*(1+v.FEE)+x,stress,None)

def account(book,rules,signals,micro,hold):
    cash=v.START
    extra=D(micro)/1_000_000
    start,end=v.WINDOWS['all']
    busy=start-1
    log=[]
    skipped=Counter()
    for d,k in ([(start,'SOL')] if hold else signals):
        if not k: skipped['no_pick']+=1; continue
        if d<=busy: skipped['busy']+=1; continue
        if d+25*v.H>=end: skipped['late']+=1; continue
        e=d+v.H
        rule=rules[k]
        if not fit(cash,book[k][d-v.H].c,rule,extra):
            skipped['failed_close']+=1
            continue
        if e not in book[k]:
            skipped['missing_entry']+=1
            continue
        t=fit(cash,book[k][e].o,rule,extra)
        if not t: skipped['failed_open']+=1; continue
        assert v.FLOOR<=t.principal<t.debit<=min(cash/10,D('.62'),D('.82'))
        deadline=end-v.H if hold else e+24*v.H
        exit,why,_,px,missing=v.sale(book,k,e,deadline,t,rule,10,False,hold,cash-t.debit,v.Decline())
        assert px is not None and not missing and why in ('time','stop'), 'Unresolved sale, suppress this edition'
        assert d<e<=exit<=deadline<end
        credit=t.units*px*(1-v.FEE)-extra
        net=credit-t.debit
        cash+=net
        log.append([v.iso(d),k,v.iso(e),v.iso(exit),why,t.units,t.price,px,t.debit,credit,net,cash])
        busy=exit
    assert len(log)+sum(skipped.values())==(1 if hold else len(signals))
    assert log and not skipped['missing_entry'] and cash==v.START+sum(t[10] for t in log)
    return log,dict(skipped)

def confirm(log,kind):
    previous=[r for r in rows('Sales.csv') if r['case']=='all/10/'+kind]
    assert len(log)==len(previous)==(1 if kind=='sol' else 266)
    for t,r in zip(log,previous,strict=True):
        assert t[:5]==[r[a]for a in ('decision_utc','symbol','entry_utc','exit_utc','reason')]
        assert t[5:]==[D(r[a])for a in ('units','buy','sale','debit','credit','net','settled')]

def summary(log,base,skips,fee):
    cash=log[-1][-1]
    best=max(t[10] for t in log)
    keys={(t[1],t[2]):t[5] for t in log}
    equal=keys.keys() & base.keys()
    assert len(keys)==len(log)
    return dict(cash=cash,sales=len(log),positive=sum(t[10]>0 for t in log),best=best,
      less_best=cash-max(D(0),best),overlap=len(equal),changed=sum(keys[k]!=base[k] for k in equal),
      extra_paid=len(log)*2*fee/D(1000000),skipped=skips)

def dump(name,data,save):
    raw=record.encode(data)
    p=here/name
    if save:
        with p.open('xb') as f:f.write(raw)
    assert p.read_bytes()==raw
    return hashed(p)

if __name__=='__main__':
    assert sys.argv[1:] in (['save'],['verify'])
    save=sys.argv[1]=='save'
    book,rules,signals,history=inputs()
    proof={'inputs':pins,'code':hashed(here/'check.py'),'markets':history,'costs':{}}
    logs={}
    for fee in (0,100,130,140,200,310,3100,6200):
        active,skip=account(book,rules,signals,fee,False)
        passive,p_skip=account(book,rules,signals,fee,True)
        if not fee:
            confirm(active,'lot')
            confirm(passive,'sol')
            base={(t[1],t[2]):t[5] for t in active}
            proof['fixed_size_dollars_per_side']=(active[-1][-1]-8)/(2*len(active))
        a=summary(active,base,skip,fee)
        a['passive']=passive[-1][-1]
        proof['costs'][str(fee)]=a
        logs[str(fee)]={'active':active,'passive':passive}
        print(fee,*(record.dec(a[k]) if isinstance(a[k],D) else a[k]
             for k in ('sales','cash','less_best','overlap','changed','passive')))
    proof['log']=dump('Lots.json',logs,save)
    print(proof['fixed_size_dollars_per_side'],proof['log'],dump('Summary.json',proof,save))
