"""Account replay with one-position cash, attribution and recorded barriers. Uses fixed.py controls."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from day import *
def attribution(base,old,final,reference):
    shared=old.keys()&final.keys()
    added=final.keys()-old.keys()
    missed=old.keys()-final.keys()
    net=lambda seq,keys:sum((seq[k][8] for k in sorted(keys)),D(0))
    old_paid=net(old,old)
    new_paid=net(final,final)
    size=net(reference,shared)-net(old,shared)
    effect=new_paid-net(reference,reference)
    extra=net(reference,added)
    displaced=net(old,missed)
    assert new_paid-old_paid==size+effect+extra-displaced
    assert reference.keys()==final.keys()
    return dict(**base,shared=len(shared),added=len(added),foregone=len(missed),
                 first_day_change=size,sale_effect=effect,new_first_day=extra,displaced=displaced,
                 total_change=new_paid-old_paid)
def simulate(p,m,nom,market,rules,cache,controls,prior,bundle):
    start,end=PERIODS[p]
    a=archive(p)
    base=dict(period=p,micro=m)
    funds=peak=D(8)
    best=draw=gross=D(0)
    holdings=Counter()
    used=Counter()
    buckets=Counter()
    busy=start-1
    firsts={}
    closed={}
    checks=[]
    higher=hours=stopped=renewed=won=0
    failure=None
    extra=D(m)/10**6
    for d in range(start,end,6*v.H):
        symbol=nom[a,d]
        stamp=v.iso(d)
        row=dict(**base,decision=stamp,symbol=symbol)
        before=funds
        source=''
        note=''
        state='no_pick'
        try:
            if failure:state='withheld'
            elif not symbol:pass
            elif d<=busy:state='busy'
            elif d+25*v.H>=end:state='late'
            else:
                k=a,m,stamp,symbol
                state,first,source=initial(market,rules[symbol],k,funds,cache)
                used[source]+=1
                if state=='ok':
                    assert first[6]<=v.terms(funds)
                    checks=[]
                    result=further(market[symbol],rules[symbol],extra,first,end,checks)
                    assert result[3:5]==first[3:5] and result[6]==first[6]
                    assert result[7]-result[6]==result[8]<=result[9]
                    busy=v.epoch(result[1])
                    assert d+v.H<=busy<end and result[0]==v.iso(d+v.H)
                    key=stamp,symbol
                    assert key not in closed
                    firsts[key]=first
                    closed[key]=result
                    funds-=result[6]
                    assert funds>=0
                    funds+=result[7]
                    peak=max(peak,funds)
                    draw=max(draw,peak-funds)
                    best=max(best,result[8])
                    gross+=result[9]
                    holdings[symbol]+=result[8]
                    extra_days=sum(z['action']=='extend'for z in checks)
                    elapsed=(busy-d-v.H)//v.H
                    hours+=elapsed
                    higher+=extra_days
                    renewed+=bool(extra_days)
                    won+=result[8]>0
                    stopped+=result[2]=='stop'
                    assert elapsed<=24*(1+extra_days)
                    if result[2]=='time':assert elapsed==24*(1+extra_days)
                    if not extra_days:assert result==first
                    bundle['Sales'].append(dict(**row,**dict(zip(SOLD,result,strict=True)),settled=funds,
                        renewals=extra_days,hours=elapsed,first_exit=first[1],first_net=first[8],
                        first_reason=first[2],first_sell=first[5],first_credit=first[7],first_gross=first[9]))
                    for z in checks:bundle['Renewals'].append(dict(**row,**z))
                    state='closed'
        except Absent as e:
            state='unresolved'
            funds-=e.debit
            failure=v.iso(e.t)+' '+e.what
            note=failure
        buckets[state]+=1
        # Funds here describe an entire settled path and are never consulted while a holding is open.
        bundle['Reviews'].append(dict(**row,state=state,source=source,note=note))
    assert buckets.total()==(end-start)//(6*v.H)
    if failure:
        raise RuntimeError('WITHHELD',p,m,failure,'remaining free cash',str(funds))
    assert len(closed)==buckets['closed'] and D(8)+sum(holdings.values())==funds
    same=prior[p,m]
    ctrl=controls[p,m]
    diff=attribution(base,same,closed,firsts)
    assert diff['total_change']==funds-D(ctrl['cash'])
    top=max([D(0),*holdings.values()])
    name=min((k for k in holdings if holdings[k]==top and top>0),default='')
    rec=dict(**base,sales=len(closed),cash=funds,no_best=funds-best,no_asset=funds-top,best=best,top=name,
        top_net=top,assets=len(holdings),hours=hours,stops=stopped,positive=won,extended=renewed,renewals=higher,
        gross=gross,cost=gross-(funds-8),drawdown=draw,control=D(ctrl['cash']),passive=D(ctrl['passive']),
        delta=diff['total_change'],unresolved=0,size_refusals=buckets['close']+buckets['open'],
        reused=used.total()-used['computed'],calculated=used['computed'])
    tests=dict(cash=funds>8,control=funds>rec['control'],passive=funds>rec['passive'])
    if p!='recent':tests.update(sales=len(closed)>=100,no_best=funds-best>8,no_asset=funds-top>8)
    rec['clear']=int(all(tests.values()))
    bundle['Accounts'].append(rec)
    bundle['Effects'].append(diff)
    return tests
def main(save,seal):
    assert hashed(HERE2/'Inputs.json')==seal
    proofs,nom,controls,prior,cache=setup()
    assert data(HERE2/'Inputs.json')==proofs
    book,rules,_,_=module['inputs']()
    tape,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    early=history.slice_market(tape,*EARLY,v)
    del tape
    outputs=defaultdict(list)
    checks={}
    for p in PERIODS:
        market=early if p=='early'else book
        for m in MICS:
            checks[f'{p}|{m}']=simulate(p,m,nom,market,rules,cache,controls,prior,outputs)
    assert len(checks)==len(outputs['Effects'])==len(outputs['Accounts'])==12
    assert len(outputs['Reviews'])==sum((b-a)//(6*v.H) for a,b in PERIODS.values())*4
    ok=all(all(checks[f'{p}|{m}'].values()) for p in PERIODS for m in FEES)
    data_files={k+'.csv':keep(HERE2/(k+'.csv'),table(r),save)for k,r in outputs.items()}
    receipt=dict(seal=seal,files=data_files,length={k:len(r)for k,r in outputs.items()},checks=checks,passed=ok)
    print(keep(HERE2/'Receipt.json',pack(receipt),save),receipt['length'],ok)
    for rec in outputs['Accounts']:
        print(rec['period'],rec['micro'],rec['sales'],rec['stops'],rec['extended'],rec['renewals'],
                *(round(rec[k],7)for k in ('cash','control','delta','no_best','no_asset')),rec['top'],rec['clear'])
if __name__=='__main__':
    op,seal=sys.argv[1:]
    assert op in ('save','verify')
    main(op=='save',seal)
