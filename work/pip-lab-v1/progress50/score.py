"""Shared fixed-lot historical comparisons on nominated picks only, with complete exit accounting."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import *
from collections import Counter,defaultdict
START=D(8)
H=v.H
FEES=(0,200,310,3100)
SPANS={'all':v.WINDOWS['all'],'recent':(v.epoch('2026-08-01'),v.WINDOWS['all'][1])}
def account(picks,book,rules,x,left,right,hold=False):
    busy=left-1
    cash=START
    skip=Counter()
    trades=[]
    for d,k in ([(left,'SOL')]if hold else picks):
        if d<left or d>=right:continue
        if not k:skip['abstain']+=1;continue
        if d<=busy:skip['busy']+=1;continue
        if d+25*H>=right:skip['late']+=1;continue
        e=d+H
        rule=rules[k]
        if not module['fit'](cash,book[k][d-H].c,rule,x):skip['close']+=1;continue
        if e not in book[k]:skip['missing']+=1;continue
        t=module['fit'](cash,book[k][e].o,rule,x)
        if t is None:skip['open']+=1;continue
        assert v.FLOOR<=t.principal<t.debit<=min(cash/10,D('.62'),D('.82'))
        end=right-H if hold else e+24*H
        j,kind,raw,px,missing=v.sale(book,k,e,end,t,rule,10,False,hold,cash-t.debit,v.Decline())
        assert px is not None and not missing and kind in ('time','stop'), 'missing exit or held quote, withhold'
        assert d<e<=j<=end<right and busy<d
        credit=t.units*px*(1-v.FEE)-x
        net=credit-t.debit
        cash+=net
        assert cash>=0
        busy=j
        gross=t.units*(raw-book[k][e].o)
        assert gross>=net
        trades.append((v.iso(d),k,v.iso(e),v.iso(j),kind,t.units,t.price,px,t.debit,credit,net,cash,gross))
    assert sum(skip.values())+len(trades)==(1 if hold else (right-left)//(6*H))
    assert not skip['missing'] and (not hold or len(trades)==1)
    return trades,skip
def summary(trades,skip):
    month=Counter()
    token=Counter()
    peak=START
    draw=best=gross=D(0)
    c=START
    for t in trades:
        assert c+t[10]==t[11]
        c=t[11]
        gross+=t[12]
        month[t[3][:7]]+=t[10]
        token[t[1]]+=t[10]
        peak=max(peak,c)
        draw=max(draw,peak-c)
        best=max(best,t[10])
    top=max([D(0),*token.values()])
    assert c-START==sum(month.values())==sum(token.values())
    return dict(sales=len(trades),cash=c,no_best=c-best,no_asset=c-top,drawdown=draw,
       positive=sum(t[10]>0 for t in trades),stops=sum(t[4]=='stop'for t in trades),
       total_net=c-START,gross=gross,cost=gross-c+START,best=best,asset_gain=top,assets=len(token),
       sale_months=len(month),positive_months=sum(p>0 for p in month.values()),
       negative_months=sum(p<0 for p in month.values()),missing=skip['missing'],unresolved=0,
       busy=skip['busy'],no_signal=skip['abstain'],too_late=skip['late'],size_fail=skip['close']+skip['open'])
def screen(s):
    def a(span,f):return s[span,f]
    all_checks={}
    for f in (0,200):
        c=a('all',f)
        r=a('recent',f)
        all_checks[str(f)]=dict(sales=c['sales']>=100,full=c['cash']>max(START,c['passive']),
            recent=r['cash']>max(START,r['passive']),no_best=c['no_best']>START,
            no_asset=c['no_asset']>START,complete=not any(t['missing']or t['unresolved']for t in (c,r)))
    return dict(conditions=all_checks,qualified=all(all(item.values())for item in all_checks.values()))
def read_all():
    seal=freeze()
    provenance=data(HERE/'Nominated.json')
    assert provenance['seal']==hashed(HERE/'Freeze.json')
    body=read(HERE/'Nominations.csv')
    assert sha(body)==provenance['source'] and hashed(HERE/'Pairs.csv')==provenance['pairs']
    book,rules,original,market=module['inputs']()
    assert provenance['archive']==market
    allpicks=defaultdict(list)
    for r in csv.DictReader(io.StringIO(body.decode('ascii'))):
        group=allpicks[r['rule']]
        d,k=original[len(group)]
        assert v.iso(d)==r['decision_utc'] and r['symbol']in (*v.TICKERS,'')
        group.append((d,r['symbol']))
    assert set(allpicks)=={'original',*seal['rules']} and allpicks['original']==original
    assert all(len(items)==len(original)for items in allpicks.values())
    return book,rules,allpicks,provenance
def main(mode):
    assert mode in ('save','verify')
    save=mode=='save'
    book,rules,picks,source=read_all()
    passive={}
    for span,(left,right)in SPANS.items():
        for micro in FEES:
            p,_=account([],book,rules,D(micro)/10**6,left,right,True)
            passive[span,micro]=p[0][11]
    rows=[]
    checks={}
    reference=data(LAB/'runs/brief29/margin/Summary.json')['costs']
    audit=io.StringIO(newline='')
    w=csv.writer(audit,lineterminator='\n')
    w.writerow('rule span micro decision symbol entry exit reason units buy sell debit credit net settled gross'.split())
    reuse={}
    dup={}
    for name,choices in picks.items():
        s={}
        key=tuple(choices)
        if key in reuse:
            dup[name]=reuse[key]
            for x in [t for t in rows if t['rule']==dup[name]]:
                r=dict(x,rule=name)
                s[x['span'],x['micro']]=r
                rows.append(r)
        else:
            reuse[key]=name
            for span,(left,right)in SPANS.items():
                for micro in FEES:
                    moves,skip=account(choices,book,rules,D(micro)/10**6,left,right)
                    comp=summary(moves,skip)
                    comp.update(passive=passive[span,micro])
                    if name=='original' and span=='all':
                        ref=reference[str(micro)]
                        assert D(ref['cash'])==comp['cash'] and D(ref['less_best'])==comp['no_best']
                        assert comp['sales']==ref['sales'] and comp['passive']==D(ref['passive'])
                        if not micro:module['confirm']([list(t[:12]) for t in moves],'lot')
                    r=dict(rule=name,span=span,micro=micro,**comp)
                    s[span,micro]=r
                    rows.append(r)
                    for trade in moves:w.writerow((name,span,micro,*trade))
        checks[name]=screen(s)
    assert len(reuse)==source['unique'] and len(rows)==200
    info=dict(seal=hashed(HERE/'Freeze.json'),nominated=hashed(HERE/'Nominated.json'),
       accounts=keep(HERE/'Accounts.csv',table(rows),save),
       trades=keep(HERE/'Sales.csv',audit.getvalue().encode(),save),
       passed=[name for name,val in checks.items()if val['qualified']],
       reuse=dup,distinct=len(reuse),checks=checks)
    print('screen',keep(HERE/'Screen.json',pack(info),save),'accounts',len(rows),'distinct',len(reuse),'qualified',info['passed'])
if __name__=='__main__':main(*sys.argv[1:])
