"""One estimate per actual position and exit policy, with overlap accounting and no live effects."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare_cost import *
PRIOR='5d6c779b07dbd9fa6e018734e43acc01b86cf8059ea6c2c8627babc2f578a1f8'
EXITS=('daily','continuation')
def provenance():
    assert hashed(N/'Nominations.json')==PRIOR
    record=data(N/'Nominations.json')
    assert record['inputs']==hashed(N/'Inputs-b.json') and data(N/'Inputs-b.json')==match()
    for file,h in record['outputs'].items():assert hashed(N/file)==h
    assert hashed(HERE2/'missing.py')==data(HERE2/'Missing-input.json')['source']
    assert hashed(HERE2/'Missing-input.json')==data(HERE2/'Missing-receipt.json')['pins']
    for p in ('early','later'):
        controls=[record['decisions'][f'{p}|{m}'] for m in FEES]
        assert controls[0]['full']==controls[1]['full']
        for entry in controls:
            for scope in EXITS:assert not entry['prior'][scope]['references']
    return dict(picks=PRIOR,source=hashed(N/'accounts_b.py'),known_results=hashed(HERE2/'missing.py'))
def verified():
    first,ext=runpy.run_path(str(HERE2/'missing.py'))['reuse'](None)
    for r in rows(HERE2/'Missing-sales.csv'):
        k=key(r)
        cap=v.terms(D(r['settled'])-D(r['net']))
        a=norm(r)
        rec='ok',a,int(r['renewals']),'verified'
        assert ext.setdefault(k+(cap,),rec)==rec
        if int(r['renewals'])==0 and cap==TICKET:assert first.setdefault(k,('ok',a,'limited'))[:2]==('ok',a)
    controls={}
    old=defaultdict(dict)
    for mode,loc in zip(EXITS,(DIR,HERE2)):
        for r in rows(loc/'Accounts.csv'):
            if r.get('strategy','plurality')=='plurality'and int(r['micro'])in FEES:
                controls[r['period'],mode,int(r['micro'])]=r
        for r in rows(loc/'Sales.csv'):
            if r.get('strategy','plurality')=='plurality'and int(r['micro'])in FEES:
                old[r['period'],mode,int(r['micro'])][r['decision'],r['symbol']]=D(r['net'])
    assert len(controls)==len(old)==12
    assert all(sum(old[k].values())+8==D(controls[k]['cash'])for k in controls)
    return first,ext,controls,old
def precomputed():
    schedules={}
    for r in rows(N/'Choices.csv'):
        k=r['period'],v.epoch(r['decision']),int(r['micro'])
        seq=r['initial'],r['chosen'],r['eligible']
        assert k not in schedules
        schedules[k]=seq
    assert len(schedules)==7168
    assert all(rec[:2]==schedules[p,d,0][:2] for (p,d,m),rec in schedules.items())
    return schedules
def evaluate(p,mode,m,market,rules,prepared,votes,first,ext,control,old,products,log):
    a=archive(p)
    lo,hi=PERIODS[p]
    extra=D(m)/1000000
    cash=peak=D(8)
    best=gross=draw=D(0)
    tail=lo-1
    earned=Counter()
    steps=Counter()
    differences=Counter()
    actual={}
    stops=wins=below=0
    base=dict(period=p,mode=mode,micro=m)
    for d in range(lo,hi,v.H*6):
        stamp=v.iso(d)
        previous,s,candidates=prepared[a,d,m]
        status='blank'
        method=''
        if d<=tail:
            # A blocked slot never spends the open position's principal again.
            status='busy' if s else 'blank'
        else:
            cap=v.terms(cash)
            if cap<TICKET:
                below+=1
                symbols=votes[a,d]
                closes={c:market[c][d-v.H].c for c in set(symbols)-{''}}
                s,can=shortlist(symbols,cash,closes,rules,extra)
                candidates='|'.join(can)
            if d+25*v.H>=hi:
                if s:status='late'
            elif s:
                assert s in candidates.split('|') and votes[a,d].count(s)>=2
                lot=(a,m,stamp,s)
                ident=lot+(cap,)
                days=0
                try:
                    if mode=='continuation' and ident in ext:
                        status,record,days,who=ext[ident]
                        method='exit_'+who
                    else:
                        status,record,who=initial(market,rules[s],lot,cash,first)
                        method='day_'+who
                        if mode=='continuation' and status=='ok':
                            events=[]
                            record=further(market[s],rules[s],extra,record,hi,events)
                            days=sum(z['action']=='extend' for z in events)
                            log['new_continuation']+=1
                            ext[ident]=status,record,days,'internal'
                except Absent as e:
                    raise RuntimeError('WITHHELD',base,stamp,s,e.what,str(cash-e.debit))from e
                log[method]+=1
                if status=='ok':
                    tail=v.epoch(record[1])
                    assert d+v.H<=tail<hi and record[0]==v.iso(d+v.H)
                    assert record[2]in ('stop','time') and record[6]<=cap and record[8]==record[7]-record[6]
                    assert record[9]>=record[8] and (tail-d-v.H)<=DAY*(1+days)
                    cash+=record[8]
                    assert cash>=0
                    peak=max(peak,cash)
                    draw=max(draw,peak-cash)
                    best=max(best,record[8])
                    gross+=record[9]
                    earned[s]+=record[8]
                    actual[stamp,s]=record[8]
                    stops+=record[2]=='stop'
                    wins+=record[8]>0
                    status='bought'
                    differences['old' if s==previous else 'alternate' if previous else 'tie']+=1
                    products['Sales'].append(dict(**base,decision=stamp,symbol=s,**dict(zip(SOLD,record,strict=True)),settled=cash,
                            extended=days,prior=previous,cap=cap))
                else:assert status=='open'
        steps[status]+=1
        products['Reviews'].append(dict(**base,decision=stamp,original=previous,symbol=s,status=status,source=method))
    assert steps.total()==(hi-lo)//(6*v.H)
    assert cash==sum(earned.values())+8 and len(actual)==steps['bought']
    common=old.keys()&actual.keys()
    new=actual.keys()-common
    displaced=old.keys()-common
    total=lambda index,keys:sum((index[k] for k in sorted(keys)),D(0))
    delta=cash-D(control['cash'])
    size_change=total(actual,common)-total(old,common)
    assert delta==size_change+total(actual,new)-total(old,displaced)
    top=max([D(0),*earned.values()])
    winner=min((s for s,net in earned.items()if net==top and top>0),default='')
    rec=dict(**base,sales=len(actual),cash=cash,no_best=cash-best,no_asset=cash-top,drawdown=draw,positive=wins,stops=stops,
        control=D(control['cash']),passive=D(control['passive']),missing=0,unresolved=0,top=winner,asset=top,best=best,
        gross=gross,cost=gross-cash+8,delta=delta,common=len(common),added=len(new),foregone=len(displaced),
        added_net=total(actual,new),foregone_net=total(old,displaced),change_common=size_change,
        from_tie=differences['tie'],switched=differences['alternate'],opener=steps['open'],lower_cap=below)
    tests=dict(cash=cash>8,reference=cash>rec['control'],passive=cash>rec['passive'])
    if p!='recent':tests.update(volume=len(actual)>=100,no_best=cash-best>8,no_asset=cash-top>8)
    rec['clear']=int(all(tests.values()))
    products['Accounts'].append(rec)
    return tests
def execute(save,pin):
    assert hashed(N/'Account-inputs-b.json')==pin and data(N/'Account-inputs-b.json')==provenance()
    prepared=precomputed()
    first,ext,controls,old=verified()
    books,rules=markets()
    original,votes=read_votes()
    assert all(original[p,d]==r[0]for (p,d,m),r in prepared.items())
    bundle=defaultdict(list)
    checked={}
    use=Counter()
    for p in PERIODS:
        for mode in EXITS:
            for m in FEES:
                k=p,mode,m
                checked[f'{p}|{mode}|{m}']=evaluate(p,mode,m,books[archive(p)],rules,prepared,votes,first,ext,controls[k],old[k],bundle,use)
    passed={mode:all(all(checked[f'{p}|{mode}|{m}'].values())for p in PERIODS for m in FEES)for mode in EXITS}
    result=dict(accounts=pin,files={name+'.csv':keep(N/(name+'.csv'),table(seq),save)for name,seq in bundle.items()},
          lengths={k:len(v1)for k,v1 in bundle.items()},access=dict(use),tests=checked,passed=passed)
    print(keep(N/'Receipt.json',pack(result),save),result['lengths'],dict(use),passed)
    for a in bundle['Accounts']:
        print(a['period'],a['mode'],a['micro'],a['sales'],
            *(round(a[x],6)for x in ('cash','control','no_best','no_asset','delta')),
            a['top'],a['added'],a['foregone'],a['opener'],a['lower_cap'],a['clear'])
if __name__=='__main__':
    op,*rest=sys.argv[1:]
    if op=='seal':print(keep(N/'Account-inputs-b.json',pack(provenance()),True))
    elif op in ('save','verify'):execute(op=='save',*rest)
    else:raise SystemExit('seal, save, verify')
