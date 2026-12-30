"""Count already recorded risk reasons and do one separate cost diagnostic."""
import json,sys,hashlib,math
from collections import Counter
from decimal import Decimal as D,localcontext
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
LOCK='df214fd881ed634e6ee317eb3ed9580133f3efc532fd52d73bd04b89943de0ef'
START=1798398000
HOURS=(1,3,6)
COST='Entry and immediate exit could cost over 5% before rent'
REASONS=('approved','hold','trend','migration','safety','no_sale','impact_both','impact_early',
         'impact_complete','unsupported','cost','other')
TESTS=('zero','allowance','gain','allowance_rug','allowance_rug_chart','same_size','with_room')
def need(x):
    if not x:raise ValueError('risk evidence does not agree')
def reason(message,yes,complete):
    if yes:return 'approved'
    if message==COST:return 'cost'
    s=message.lower()
    if s.startswith('migration check failed'):return 'migration'
    if 'btc' in s and 'sol' in s:return 'trend'
    if s.startswith(('portfolio marks','equity circuit','order outside')):return 'hold'
    if 'failed safety' in s:return 'safety'
    if 'independent sale' in s:return 'no_sale'
    if 'impact' in s and 'exceeds' in s:
        if 'unsupported' in s:return 'impact_both'
        return 'impact_complete' if complete else 'impact_early'
    if 'unsupported' in s:return 'unsupported'
    return 'other'

def numbers(a,b,rate,fee):
    need(type(a)is int and type(b)is int and 0<a<10**8 and 0<b<10**18)
    need(type(fee)is int and 0<=fee<=100000)
    with localcontext()as ctx:
        ctx.prec=96
        px=D(1) if rate is None else D(str(rate))
        need(px.is_finite()and D('.90')<=px<=D('1.10'))
        principal=D(a)*max(D(1),px)
        minimum=D(b)*min(D(1),px)-2*fee
        return (minimum*100>=95*principal,minimum>principal,principal+fee<=820000)

def model(row,vote,view,r):
    c=row.coin
    k=reason(vote['MACRO_CHIEF'],'MACRO_CHIEF'in row.signals,c.quote_full is True)
    tag=None
    if k=='cost':
        a,b,code=r.w.price_event(row,vote,view)
        need(a==c.entry_quote_raw and b is not None and c.quote_full is True and code in ('cost','possible'))
        ref=view[0].ref
        target,_=view[0].amounts(c)
        need(a in (500000,750000,820000))
        # The fixed market conditions used for a reference price match the plan.
        calm=(type(c.btc_change_pct)in (int,float)and -2<=c.btc_change_pct<=100
              and type(c.sol_change_pct)in (int,float)and -3<=c.sol_change_pct<=100
              and type(c.volatility_pct)in (int,float)and 0<=c.volatility_pct<=12)
        per=20000 if calm else 30000
        args=(a,c.return_quote_raw,c.quote_usdc_price)
        need(not numbers(*args,per)[0])
        need(view[2](c,SimpleNamespace(amount=vote['amount'],gas_usd=per/1000000),row.at)==COST)
        ok,up,room=numbers(*args,3100)
        need(ok==(code=='possible'))
        test=SimpleNamespace(amount=vote['amount'],gas_usd=.0031)
        need(ok==(view[2](c,test,row.at)==''))
        rug='RUG_GUARD'in row.signals;chart=ref.entry_signal(c)[0]==ref.ENTRY_READY
        tag=dict(amount=a,fee=per,zero=numbers(*args,0)[0],allowance=ok,gain=ok and up,
                 allowance_rug=ok and rug,allowance_rug_chart=ok and rug and chart,
                 same_size=ok and a==target,with_room=ok and a==target and room)
    return k,tag

def group(records):
    stages=Counter(k for k,t in records)
    tags=[t for k,t in records if t is not None]
    need(len(tags)==stages['cost'])
    return dict(n=len(records),reason={k:stages[k]for k in REASONS},test={k:sum(int(t[k])for t in tags)for k in TESTS},
        amounts=[sum(t['amount']==a for t in tags)for a in (500000,750000,820000)],
        fees=[sum(t['fee']==f for t in tags)for f in (20000,30000)])

def validate(x,base):
    why=x['reason'];t=x['test'];m=why['cost']
    need(set(why)==set(REASONS)and set(t)==set(TESTS)and len(x['amounts'])==3 and len(x['fees'])==2)
    need(all(type(i)is int and i>=0 for i in (*x['amounts'],*x['fees'],*why.values(),*t.values())))
    need(x['n']==sum(why.values())==base['n'] and why['approved']==base.get('macro_yes',0))
    need(sum(x['amounts'])==m==sum(x['fees'])and m+why['impact_complete']<=base.get('full',0))
    need(t['with_room']<=t['same_size']<=t['allowance']<=t['zero']<=m)
    need(t['allowance_rug_chart']<=t['allowance_rug']<=t['allowance']and t['gain']<=t['allowance'])

def verify(q,base):
    need(q['through']==base['h']and q['start']==base['start']==START and q['end']==base['end']==START+3600*base['h'])
    for name in ('whole','pool'):validate(q[name],base[name])
    for group0 in ('reason','test','amounts','fees'):
        a=q['pool'][group0];b=q['whole'][group0]
        need(all(a[i]<=b[i] for i in (a if isinstance(a,dict)else range(len(a)))))
def take(hour,pin):
    sys.path.insert(0,str(ROOT.parent/'normal'))
    import compare_installed as r
    need(hour in HOURS and r.sha(r.raw(r.LOCK))==LOCK)
    x=r.read(r.raw(r.LOCK))
    need(r.sha(r.raw(Path(r.__file__).resolve()))==x['code'])
    doc=r.raw(r.BASE/f'after-{hour}.json')
    need(r.sha(doc)==pin)
    base=r.read(doc);need(base['pin']==LOCK and base['complete']is True)
    r.safe();need(r.deployed()==base['at'])
    view=r.w.connect()
    rows,issues,why=view[0].main.sample(START,START+hour*3600)
    need(issues==base['issues']=={'candidate_records':len(rows)})
    whole=[];pool=[];affected=[]
    for row in rows:
        item=model(row,why[row.cycle,row.coin.mint],view,r)
        whole.append(item)
        if r.mark(view[0].ref,row)==x['prior']:
            pool.append(item);affected.append(row)
    need(r.one(rows,why,view)==base['whole']and r.one(affected,why,view)==base['pool'])
    out=dict(through=hour,source=pin,start=START,end=base['end'],whole=group(whole),pool=group(pool))
    verify(out,base);r.safe()
    b=r.dump(out);p=ROOT/f'Cause-{hour}.json'
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(r.raw(p)==b)
    print('diagnostic',hour,r.sha(b))
    for n in ('whole','pool'):print(n,out[n])
if __name__=='__main__':
    take(int(sys.argv[1]),sys.argv[2])
