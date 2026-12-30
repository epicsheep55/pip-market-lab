"""Explain previously recorded sales. No new prices, order model or live integration."""
import csv, json, hashlib, sys
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
from datetime import datetime
HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]/'teams'/'quantity_hold'

def read(file):
    with (SRC/file).open(encoding='utf8',newline='') as source:
        return list(csv.DictReader(source))
def pin(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def amount(n): return format(n,'f')
def usd(s): return amount(D(s).quantize(D('.01')))
def verify():
    raw = read('Sales.csv')
    accounts = read('Accounts.csv')
    paths={}
    tables={}
    for rate in (0,10,40):
        key=f'all/{rate}/lot'
        s=sorted([r for r in raw if r['case']==key],key=lambda v:v['exit_utc'])
        [q]=[r for r in accounts if r['window']=='all' and int(r['adverse_bp'])==rate and r['kind']=='lot']
        assert len(s)==int(q['sales'])==266
        fields=['debit','credit','fees','gross','adverse_and_ticks','net']
        total={k:D(0) for k in fields}
        timeline={}
        dates=defaultdict(D)
        months=defaultdict(D)
        first_above=None
        for r in s:
            values={k:D(r[k]) for k in fields}
            assert values['credit']-values['debit']==values['net']
            assert values['gross']-values['fees']-values['adverse_and_ticks']==values['net']
            assert values['fees']==(D(r['buy'])+D(r['sale']))*D(r['units'])*D('0.001')
            assert values['gross']==(D(r['raw_exit'])-D(r['raw_open']))*D(r['units'])
            assert D(r['debit'])<=D('.62')
            for k in fields:total[k]+=values[k]
            assert D(8)+total['net']==D(r['settled'])
            exit_date=datetime.strptime(r['exit_utc'],'%Y-%m-%dT%H:%MZ').date().isoformat()
            dates[exit_date]+=values['net']
            months[exit_date[:7]]+=values['net']
            identity=r['symbol'],r['entry_utc'],r['exit_utc']
            assert identity not in timeline
            timeline[identity]=D(r['units'])
        tables[rate]=timeline
        assert all(D(q[k])==total[k] for k in fields)
        assert D(q['cash'])==D(8)+total['net']
        best=max(s,key=lambda v:D(v['net']))
        assert D(q['cash'])-D(best['net'])==D(q['no_best'])
        cumul=D(0)
        for day,p in dates.items():
            cumul+=p
            if cumul>0 and first_above is None:first_above=day
        paths[str(rate)]=dict(
            sales=len(s),days=len(dates),plus=sum(v>0 for v in dates.values()),minus=sum(v<0 for v in dates.values()),
            first_gain=next(k for k,v in dates.items() if v>0),first_day_ahead=first_above,
            periods={k:amount(m) for k,m in months.items()},up_months=sum(v>0 for v in months.values()),
            year_2025=amount(sum(m for k,m in months.items() if k.startswith('2025-'))),
            year_2026=amount(sum(m for k,m in months.items() if k.startswith('2026-'))),
            before_dec=amount(D(q['cash'])-months['2026-12']),
            last_day=list(dates)[-1],last_day_result=amount(list(dates.values())[-1]),
            best=dict(asset=best['symbol'],time=best['exit_utc'],net=best['net']),without_best=q['no_best'],
            finish=q['cash'],**{k:amount(total[k]) for k in fields})
    matches=set(tables[10])&set(tables[40])
    assert len(matches)==266
    return dict(selection='all/*/lot only',inputs={n:pin(SRC/n) for n in ('Sales.csv','Accounts.csv','Plan.md')},
                matched_exits=len(matches),different_units=sum(tables[10][k]!=tables[40][k] for k in matches),
                paths=paths)

if __name__=='__main__':
    assert (sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode)
    result=verify()
    data=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    file=HERE/'Explained.json'
    if sys.argv[1:]==['--record']:
        with file.open('xb') as out:out.write(data)
    assert file.read_bytes()==data
    print('verified',pin(file),result['matched_exits'],result['different_units'])
    for n,r in result['paths'].items():
        print(n,r['first_gain'],r['plus'],r['minus'],r['year_2025'],r['year_2026'],r['before_dec'],r['net'])
