"""One pass over each market. No future ranking, replacement after rejection or doubling of funds."""
from pathlib import Path
import sys,gc,math
DIR=Path(__file__).resolve().parent
sys.path[:0]=[str(DIR.parent),str(DIR.parent/'transfer')]
import history
from score import *
KEY='robustness/omit_jump'
ORDER=HERE/'robustness/round5/selector.py'
PIN="be9c640c387dc2efd62d4ad09cacfb33bf9a969fe06e61fb0a0463234391450d"
PERIODS={'early':(v.epoch('2024-07-08'),v.epoch('2025-07-25')),'later':SPANS['all'],'recent':SPANS['recent']}
NAMES=('usual','size','rotate','both')
COLUMNS='decision symbol entry exit reason units buy sell debit credit net settled gross'.split()
NUMERIC='sales cash no_best no_asset drawdown positive stops total_net gross cost best asset_gain assets sale_months positive_months negative_months missing unresolved passive'.split()
def records(p):
    return csv.DictReader(io.StringIO(read(p).decode('ascii')),strict=True)
def sources():
    history.verify()
    assert hashed(ORDER)==PIN
    a=data(HERE/'Agreement.json')
    s=data(HERE/'Screen.json')
    alt=HERE/'transfer'
    b=data(alt/'Agreement.json')
    rec=data(alt/'Receipt.json')
    assert b['match'] and b['own']==hashed(alt/'Receipt.json')
    assert a['sha']['Screen.json']==hashed(HERE/'Screen.json')
    for n in ('Accounts.csv','Sales.csv'):
        assert s['trades' if n=='Sales.csv' else 'accounts']==hashed(HERE/n)
        assert rec['files'][n]==hashed(alt/n)
    names=(HERE/'Freeze.json',HERE/'Screen.json',HERE/'Agreement.json',ORDER,alt/'history.py',alt/'Agreement.json',
           alt/'Receipt.json',DIR/'Plan.md',DIR/'compare.py')
    return {p.relative_to(LAB).as_posix():hashed(p)for p in names}
def controls():
    base={}
    sales=defaultdict(list)
    for source in (HERE,HERE/'transfer'):
        for name in ('Accounts','Sales'):
            for r in records(source/(name+'.csv')):
                if r['rule']!=KEY:continue
                if source==HERE:
                    period={'all':'later','recent':'recent'}[r['span']]
                else:
                    period=r['period']
                    if period!='early':continue
                idx=period,int(r['micro'])
                if name=='Accounts':
                    assert idx not in base
                    base[idx]=r
                else:
                    if source!=HERE:
                        r.update(units=r['quantity'],sell=r['sale'],settled=r['closed'])
                    sales[idx].append(tuple(r[k] if j<5 else D(r[k]) for j,k in enumerate(COLUMNS)))
    assert len(sales)==len(base)==12
    return base,sales
def signals(book,left,right,fn,selector):
    decisions=[]
    for d in range(left,right,6*H):
        features=v.history(book,d)
        assert features and set(features)==set(v.TICKERS)
        assert all(isinstance(row,tuple) and len(row)==4 and all(map(math.isfinite,row)) for row in features.values())
        order=selector['order'](features)
        assert len(order)==len(set(order)) and (order[0] if order else None)==v.rank(features)[0]
        # Eligibility is an input property. Apply it only after exactly one name is selected.
        closes={s:tuple(float(book[s][i].c) for i in range(d-168*H,d,H)) for s in order}
        weekly=frozenset(s for s in order if fn(closes,s)==s)
        decisions.append((d,order,weekly))
    return decisions
def replay(period,mode,micro,book,rules,events,choose):
    left,right=PERIODS[period]
    x=D(micro)/10**6
    busy=left-1
    cash=START
    skip=Counter()
    changes=Counter()
    rows=[]
    prev=None
    audit=hashlib.sha256()
    size=mode in ('size','both')
    rotate=mode in ('rotate','both')
    for d,order,weekly in events:
        assert left<=d<right
        if d<=busy:skip['busy']+=1;continue
        if d+25*H>=right:skip['late']+=1;continue
        if not order:skip['neutral']+=1;continue
        last=prev if rotate else None
        fits={s:module['fit'](cash,book[s][d-H].c,rules[s],x) for s in order}
        blocked={s for s in order if fits[s] is None} if size else set()
        selected=choose(order,blocked,last)
        assert selected==next((s for s in order if s not in blocked and s!=last),None)
        if order[0] in blocked:changes['leader_unaffordable']+=1
        if order[0]==last:changes['leader_repeat']+=1
        switched=selected is not None and selected!=order[0]
        audit.update(f'{d}|{order[0]}|{selected or "-"}|{selected in weekly}\n'.encode())
        if selected is None:skip['excluded']+=1;continue
        if switched:changes['different_candidate']+=1
        if selected not in weekly:skip['weekly']+=1;continue
        s=selected
        if fits[s] is None:
            assert not size
            skip['close']+=1;continue
        e=d+H
        assert e in book[s],'missing entry'
        entry=book[s][e].o
        t=module['fit'](cash,entry,rules[s],x)
        if t is None:skip['open']+=1;continue
        assert v.FLOOR<=t.principal<t.debit<=min(cash/10,D('.62'),D('.82'))
        assert not rotate or s!=prev
        j,why,ref,exit_price,holes=v.sale(book,s,e,e+24*H,t,rules[s],10,False,False,cash-t.debit,v.Decline())
        assert not holes and why in ('time','stop') and exit_price and busy<d<e<=j<=e+24*H<right
        credit=t.units*exit_price*(1-v.FEE)-x
        net=credit-t.debit
        gross=t.units*(ref-entry)
        assert gross>=net
        cash+=net
        assert cash>=0
        busy=j
        if switched:changes['purchase_below_first']+=1
        if s==prev:changes['repeat_purchase']+=1
        prev=s
        rows.append((v.iso(d),s,v.iso(e),v.iso(j),why,t.units,t.price,exit_price,t.debit,credit,net,cash,gross))
    assert len(events)==sum(skip.values())+len(rows)==(right-left)//(6*H)
    skips={k:skip[k]for k in 'busy late neutral excluded weekly close open'.split()}
    detail={k:changes[k]for k in 'leader_unaffordable leader_repeat different_candidate purchase_below_first repeat_purchase'.split()}
    assert not rotate or detail['repeat_purchase']==0
    measures=summary(rows,skip)
    assert measures['cash']==cash
    fields={k:measures[k]for k in NUMERIC if k!='passive'}
    return rows,dict(**fields,reviews=len(events),**skips,**detail,trace=audit.hexdigest())
def run(mode):
    assert mode in ('save','verify')
    save=mode=='save'
    assert sources()==data(DIR/'Sealed.json')
    frozen=freeze()
    weekly=load_rule(KEY,frozen['rules'][KEY])
    selector=runpy.run_path(str(ORDER))
    base,control_sales=controls()
    later,rules,_,sha_data=module['inputs']()
    tape,extra=history.other()
    store_rows=[]
    store_sales=[]
    comparison={}
    for period,(left,right) in PERIODS.items():
        if period=='early':
            book=history.slice_market(tape,left,right,v)
            del tape
        else:book=later
        events=signals(book,left,right,weekly,selector)
        assert len(events)=={'early':1528,'later':2056,'recent':596}[period]
        for micro in FEES:
            p=account([],book,rules,D(micro)/10**6,left,right,True)[0][0][11]
            for name in NAMES:
                group=dict(period=period,strategy=name,micro=micro)
                trades,totals=replay(period,name,micro,book,rules,events,selector['choose'])
                totals['passive']=p
                if name=='usual':
                    b=base[period,micro]
                    assert all(totals[k]==D(b[k]) for k in NUMERIC),(period,micro)
                    assert trades==control_sales[period,micro]
                    usual=totals['cash']
                tests=dict(priced=not(totals['missing'] or totals['unresolved']),
                           above_both=totals['cash']>max(8,p))
                if period!='recent':
                    tests.update(hundred=totals['sales']>=100,above_usual=totals['cash']>usual,
                        without_largest=totals['no_best']>8,without_leader=totals['no_asset']>8)
                tag='|'.join(map(str,group.values()))
                comparison[tag]=tests
                store_rows.append(dict(**group,**totals,usual=usual,delta=totals['cash']-usual,
                    eligible=int(all(tests.values())) if name!='usual' else 'control'))
                for t in trades:
                    store_sales.append(dict(**group,**dict(zip(COLUMNS,t,strict=True))))
        del events,book
        gc.collect()
    assert len(comparison)==len(store_rows)==48
    passed=[n for n in NAMES[1:] if all(all(comparison[f'{p}|{n}|{fee}'].values())
           for p in PERIODS for fee in (0,200))]
    receipt=dict(seal=hashed(DIR/'Sealed.json'),sources=sha_data,extra=extra,usual_checked=len(base),checks=comparison,
        passed=passed,files={n:keep(DIR/n,table(items),save) for n,items in
                           (('Accounts.csv',store_rows),('Sales.csv',store_sales))})
    print(keep(DIR/'Receipt.json',pack(receipt),save),len(store_sales),'sales across overlapping scenarios, passed',passed)
    for r in store_rows:
        if r['micro'] not in (0,200):continue
        print(r['period'],r['micro'],r['strategy'],r['sales'],*(round(r[k],4)for k in ('cash','no_best','no_asset','passive','delta')),
            'changed',r['purchase_below_first'],'repeat',r['repeat_purchase'])
if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='seal':print(keep(DIR/'Sealed.json',pack(sources()),True))
    else:run(cmd)
