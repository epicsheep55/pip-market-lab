"""Read checked public aggregate results. No app or account access."""
from pathlib import Path
import csv, hashlib, io, json, re

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
ROOT=LAB.parents[1]
PUBLIC=ROOT/'outputs'/'Pip-Strategies'
CASH=8_000_000
SOURCES={}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def data(folder,name,pins=None):
    p=LAB/folder/name
    require(p.resolve().is_relative_to(LAB) and p.is_file() and not p.is_symlink(),str(p))
    b=p.read_bytes()
    if pins is not None:
        require(sha(b)==pins[name],str(p)+' changed')
    SOURCES[p.relative_to(LAB).as_posix()]=sha(b)
    if name.endswith('.json'):
        return json.loads(b)
    if name.endswith('.csv'):
        return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
    return b

def single(rows,**keys):
    a=[x for x in rows if all(x[k]==v for k,v in keys.items())]
    require(len(a)==1,'non-unique row '+str(keys))
    return a[0]

def copyrow(src,keys):
    return {k:src[k] for k in keys.split()}

def cashflow(s):
    rows=s['rows']
    ledger=copyrow(s['ledger'],'entries closed wins cash terminal change locked paid recovered net_closed open_debit declined unresolved')
    require([r['rank']for r in rows]==[1,2,3],'rank')
    done=[r for r in rows if r['status']=='sold']
    require(len(done)==ledger['closed'] and ledger['entries']==ledger['closed']+ledger['unresolved'],'closed count')
    require(ledger['entries']+ledger['declined']==3,'coverage')
    for r in done:
        require(r['change']==r['recovered']-r['paid'],'sale')
        require(r['due']==(r['signal']+2 if r.get('signal') is not None else 15),'clock')
    require(ledger['cash']==CASH-ledger['paid']+ledger['recovered'],'settlement')
    require(ledger['wins']==sum(r['change']>0 for r in done),'wins')
    require(ledger['net_closed']==sum(r['change'] for r in done),'net')
    if ledger['unresolved']:
        require(ledger['terminal'] is None and ledger['change'] is None,'missing reported as price')
    else:
        require(ledger['terminal']==ledger['cash']==CASH+ledger['change'],'final')
    keys='rank status reason signal due change missing_at paid recovered'
    ledger['trades']=[{k:r.get(k)for k in keys.split()}for r in rows]
    return ledger

def pool(folder,sample,clock,pins):
    raw=data(folder,sample+'.json',pins)
    addon=data(folder,'Supplement.json',pins)['results'][sample]
    require(raw['admitted']==0 and raw['unchanged_cash']==CASH and raw['context']['chosen']==3,'admission changed')
    ad=copyrow(raw['admission'],'minimum_required ticket_required allowance provisional minimum_immediate_receipt')
    require(ad['minimum_required']>ad['allowance']==800_000 and ad['minimum_required']==400_000+ad['provisional'],'admission')
    dated=single(addon['dated'],rate=5080)
    first=dated['attempts'][0]['reserve']
    require(dated['provisional_admitted']==0 and first>800000,'dated reserve')
    info=dict(clock=clock,admission=ad,october=first,cases={})
    for cost in (75,150):
        summary=[]
        for r in [x for x in addon['immediate'] if x['haircut_bps']==cost]:
            z=r.get('post_buy')
            q=None if not z else z.get('reuse_change')
            summary.append(None if q is None else 620_000+q)
            if q is not None:
                require(z['meets_floor']==(620_000+q>=589_000),'instant floor')
        require(len(summary)==3,'coverage')
        result=dict(instant=summary)
        for setup in ('new','reuse'):
            variant=single(raw['conditional'],haircut_bps=cost,setup=setup)
            test=single(variant['cases'],cover='strict')
            result[setup]={method:cashflow(test[method])for method in ('separate','clock')}
            require(result[setup]['clock']['paid']==result[setup]['separate']['paid'],'entry changes by sale')
        info['cases'][str(cost)]=result
    return info

def original():
    folder='teams/creative_pools'
    pin=data(folder,'Handoff.json')['files']
    require(pin['Match.json']=='7ca463798529e3bb435326bac079266740f7ac4562bf09089640e96496b12a69','review token')
    data(folder,'Match.json',pin)
    return [pool(folder,n,t,pin) for n,t in [('opening','00:10'),('late','23:20')]]

def account(a):
    money={k:int(a[k])for k in ('final','sales','net','wins','rejected','without_best','gross')}
    money['drawdown']=float(a['drawdown_pct'])
    money['fees']=int(a.get('fees',a.get('costs')))
    require(money['gross']-money['fees']==money['net']==money['final']-CASH,'cash '+str(a['mode']))
    require(0<=money['drawdown']<=100 and int(a['missing'])==0,'missing')
    return money

def baseline():
    a=data('three_places','Match.json')
    require(a['matched'] and a['operator']['Accounts.json']=='31c91bf182dd9ece6926a6cabe3e2e480b848cbf18239a6e32faf2a6342ad36e','account receipt')
    one=data('three_places','Accounts.json',a['operator'])
    p='teams/creative_patience'
    b=data(p,'Release.json')
    require(b['sha256']['Accounts.csv']=='d19698f9310be103e39e7d29163e233edb0853630918c26b80b041ff906e575c','patience receipt')
    two=data(p,'Accounts.csv',b['sha256'])
    result={}
    for w in ('early','later'):
        for c in ('standard','stress'):
            v=result[w+'-'+c]={}
            for mode in ('Keep','Hold'):
                v[mode]=account(single(one,excluded='',mode=mode,cost=c,window=w))
            for mode in ('Hold','Wait','Once'):
                t=account(single(two,basket='BNB+BTC+ETH',mode=mode,cost=c,window=w))
                if mode=='Hold':
                    require(t==v['Hold'],'Hold disagreement')
                v[mode]=t
    return result
