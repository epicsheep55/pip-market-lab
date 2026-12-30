"""Compare independent results with the lead's export, retaining blocked passive estimates as diagnostics."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from accounting import *

def passive_diagnostic(key, end):
    slots,bp,_=key.split('/')
    rate=F(int(bp),10000)
    cap=F(3100*int(slots))
    start=int(datetime(2025,8,1,tzinfo=UTC).timestamp())
    with (ARCHIVE/'SOL.csv').open('r',encoding='ascii',newline='') as f:
        prices={int(row['epoch']):row for row in csv.DictReader(f)}
    if not all(t in prices for t in range(start-3600,end,3600)):
        return None
    rule=next(r for r in json.loads((HOME.parents[1]/'spot_fit_213'/'kucoin_rules.json').read_bytes())['items'] if r['baseCurrency']=='SOL')
    tick=F(rule['priceIncrement'])
    step=F(rule['baseIncrement'])
    flags=[]
    for t,field,source in [(start-3600,'close',start-3600),(start+3600,'open',start)]:
        ask=F(prices[t][field])*(1+rate)
        adjusted=-( (-ask)//tick )*tick
        amount=(cap//(adjusted*step*F(1001,1000)))*step
        debit=adjusted*amount*F(1001,1000)
        flags.append(adjusted*amount*100>F(prices[source]['turnover']))
    bid=F(prices[end-3600]['open'])*(1-rate)
    gross=(bid//tick)*tick*amount
    over=gross*100>F(prices[end-7200]['turnover'])
    return [end, money(gross*F(999,1000)-debit), over], flags

def match(target):
    independent=json.loads((HOME/'Results.json').read_bytes())
    lead=json.loads(target.read_bytes(),parse_float=D)
    receipt=json.loads((HOME/'Accounting.json').read_bytes())
    assert sha(HOME/'Results.json')==receipt['results']
    assert set(independent)==set(lead)
    checks=collections.Counter()
    failures=[]
    blocked=[]
    def same(a,b):
        if a is None or b is None or isinstance(a,bool) or isinstance(b,bool):
            return a is b
        try:
            return F(a)==F(b)
        except (ValueError,TypeError):
            return str(a)==str(b)
    def eq(field,a,b,path=''):
        if isinstance(a,dict) and isinstance(b,dict) and set(a)==set(b):
            for k in a:
                eq(field,a[k],b[k],path+'/'+str(k))
        elif isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
            for i,(x,y) in enumerate(zip(a,b)):
                eq(field,x,y,path+'/'+str(i))
        else:
            checks[field]+=1
            if not same(a,b):
                failures.append([key,field,path,str(a)[:180],str(b)[:180]])
    for key,v in independent.items():
        other=lead[key]
        for field in ('sales','months','marked_dd','settled_dd'):
            eq(field,v[field],other[field])
        if 'no_best' in v:
            eq('no_best',v['no_best'],other['no_best'])
        assert len(v['passive'])==len(other['passive'])==3
        for i,row in enumerate(v['passive']):
            compare=other['passive'][i]
            actual=row
            if row[1] is None:
                diagnostic=passive_diagnostic(key,row[0])
                if diagnostic and any(diagnostic[1]):
                    blocked.append([key,row[0],diagnostic[1]])
                    if compare[1] is not None:
                        actual=diagnostic[0]
            eq('passive',actual,compare,str(i))
    record=dict(code=sha(Path(__file__)),accounting=sha(HOME/'Accounting.json'),lead=sha(target),
                independent=receipt['results'], counts=dict(checks), total=sum(checks.values()),
                missing_passive=blocked, mismatches=len(failures),first=failures[:25])
    name='Match.json' if not failures else 'Disagreements-'+record['lead'][:12]+'.json'
    save(name,record)
    print(checks,len(failures),failures[:3])
    assert not failures

if __name__=='__main__':
    match(HOME.parent/'ledger'/'Results.json')
