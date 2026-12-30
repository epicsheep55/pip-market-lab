"""Fake receipt checks, including the public projection path. No transport invocation."""
from copy import deepcopy
from decimal import Decimal
from email.utils import formatdate
from fractions import Fraction as F
from pathlib import Path
import ast
import json
import re
import runpy

P=Path(__file__).resolve().parent
S=runpy.run_path(str(P/'simulate.py'))
B=S['B']
N=B['N']


def functions_only(path,names):
    tree=ast.parse(path.read_bytes())
    selected=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    assert {n.name for n in selected}==set(names)
    scope=dict(B=B,SLOTS=B['SLOTS'],MARKETS=B['MARKETS'],require=B['require'],Decimal=Decimal,re=re)
    exec(compile(ast.Module(body=selected,type_ignores=[]),'local fixture only','exec'),scope)
    return scope


def documents(visit,targets=None,*,denied=0,invalid=0,book=None):
    parser=functions_only(P.parent/'collect.py',('positive','parse_book','pick'))
    capture=functions_only(P/'collect.py',('take',))['take']
    base=B['SLOTS'][visit][0]+N
    stamp=base
    calls=[]
    def now():
        return stamp
    def get(path,item):
        nonlocal stamp
        calls.append(path)
        stamp+=N
        item.update(path=path,status=200,start_ns=stamp-N//2,seen_ns=stamp,elapsed_ns=N//2,
                    date=formatdate(stamp//N,usegmt=True),age=None,sha256='0'*64,bytes=128)
        if denied==len(calls):
            item['status']=429
            raise ValueError('http_status')
        if len(calls)==1:
            return [dict(market_symbol=m[:3].lower()+'usd',name=m[:3]+'/USD',market_type='SPOT',
                         base_currency=m[:3],counter_currency='USD',base_decimals=digits,
                         counter_decimals=2 if m!='SOL-USD' else 3,matching='Enabled',
                         trading='Enabled',instant_and_market_orders='Enabled',minimum_order_value='10.00')
                    for m,digits in zip(B['MARKETS'],(8,6,5))]
        source_us=(stamp-N//2)//1000
        first=visit=='First'
        levels=[['100','2'],['99.99','4'],['99','18'],['98.99','32']] if book is None else deepcopy(book)
        raw=dict(timestamp=str(source_us//10**6),microtimestamp=str(source_us),
                 asks=[['100' if first else '101','20']],bids=[['99','5']] if first else levels)
        if invalid==len(calls):
            raw['market_symbol']='wrong'
        return raw
    result=capture(visit,now=now,get=get,pick=parser['pick'],parse=parser['parse_book'],targets=targets)
    return result,calls


def check():
    first,requests=documents('First')
    ledger=B['entries'](first)
    assert len(ledger['plans'])==8 and len(ledger['targets'])==3 and len(requests)==4
    later,calls=documents('Second',ledger['targets'])
    assert calls==requests and first['status']==later['status']=='complete'
    assert calls==['/api/v2/markets/']+['/api/v2/order_book/'+s+'usd/' for s in ('btc','eth','sol')]
    assert all(r['stop_reason']=='coverage' and len(r['bids'])==3 for r in later['books'])
    fixed=B['encode']((first,later,ledger))
    report=S['run'](first,later,ledger)
    assert len(report['cases'])==16 and report['matched_markets']==3
    expected=runpy.run_path(str(P/'critic/check.py'))['predict'](first,later)
    account_check(report,expected)
    def select(a,mode='depth'):
        return next(c for c in a['cases'] if c['capital_usd']=='40000.00' and c['allocation_pct']==100
                    and c['fee_bps_each_side']==60 and c['mode']==mode)
    top=select(report,'top')
    deep=select(report)
    assert top['partial_exits']==3 and deep['full_exits']==3
    assert top['remaining_cash_usd']=='34560.40' and top['ending_value_usd'] is None
    assert deep['portfolio_pnl_usd']=='-113.88' and deep['remaining_cash_usd']=='39886.12'
    assert all(d['levels_used']==3 and d['worst_bid']=='99' for d in deep['positions'])
    failures=0
    for visit,targets in [('First',None),('Second',ledger['targets'])]:
        for denial in range(1,5):
            stopped,seen=documents(visit,targets,denied=denial)
            assert stopped['status']=='stopped' and len(seen)==denial
            assert not any(not x['issue'] for x in B['assessed'](stopped,visit,targets).values())
            failures+=1
        for bad in (2,3,4):
            stopped,seen=documents(visit,targets,invalid=bad)
            assert stopped['status']=='stopped' and len(seen)==bad
            failures+=1
    # The weighted average alone could appear acceptable while the next
    # price breaches the strict per-level floor. Never take that level.
    out,_=documents('Second',ledger['targets'],book=[['100','4'],['98.99','1']])
    assert all(x['first_excluded_price']=='98.99' and x['stop_reason']=='impact_limit'
               and len(x['bids'])==1 for x in out['books'])
    assert select(S['run'](first,out,ledger))['partial_exits']==3
    # After clipping 32 rows, an apparently deep 33rd row is not usable.
    many=[[str(Decimal('100')-Decimal(i)/100),'0.001'] for i in range(32)]+[['99.68','100']]
    alt,_=documents('Second',ledger['targets'],book=many)
    assert all(r['stop_reason']=='depth_limit' and len(r['bids'])==32 for r in alt['books'])
    assert select(S['run'](first,alt,ledger))['paper_sales']==0
    simple,_=documents('Second',ledger['targets'],book=[['100','0.099']])
    assert all(r['stop_reason']=='provided_end' for r in simple['books'])
    assert select(S['run'](first,simple,ledger))['paper_sales']==0
    dust=[['100','0.00199'],['99','0.00199'],['98.99','100']]
    assert B['clip'](dust,step='0.001',largest='0.003')['stop_reason']=='impact_limit'
    # Exactly at the 32nd level, coverage has precedence over truncation.
    assert B['clip'](many,step='0.001',largest='0.032')['stop_reason']=='coverage'
    altered=deepcopy(ledger)
    altered['plans'][0]['entries'][0]['quantity']='1'
    try:
        S['run'](first,later,altered)
    except ValueError as err:
        assert str(err)=='earlier_ledger_changed'
    else:
        raise AssertionError('later reassignment')
    def withheld(record,count):
        state=select(S['run'](first,record,ledger))
        assert state['paper_entries']==3 and state['entry_debit_usd']=='6036.00'
        assert state['full_exits']==count and state['unpriced_positions']==3-count
        assert state['portfolio_pnl_usd'] is state['ending_value_usd'] is None
        assert state['positions'][0]['sold']=='0' and state['positions'][0]['residual']=='20'
    withheld(None,0)
    withheld(dict(later,status='stopped'),0)
    withheld(dict(later,visit='First'),0)
    withheld(dict(later,orders=True),0)
    withheld(dict(later,finished_ns=B['SLOTS']['Second'][1]),0)
    modified=deepcopy(later)
    modified['rules']['BTC-USD']['matching']='Disabled'
    withheld(modified,2)
    changed=[
        ('stop_reason','provided_end'),('first_excluded_price','98.00'),('age_ns',False),
        ('bids',[['100','2'],['99','18'],['99','8']]),
        ('bids',[['100','2'],['99','18'],['98.99','8']]),
        ('bids',[['100','2'],['99','18'],['99.99','4']]),
        ('bids',[['100','3'],['99','18']]),
        ('bids',[['100','2'],['99.999','4'],['99','18']]),
        ('bids',[['100','2'],['99.99','4'],['99','18'],['98.99','10']])]
    for field,value in changed:
        modified=deepcopy(later)
        modified['books'][0][field]=value
        withheld(modified,2)
    first_view=B['assessed'](first,'First')['BTC-USD']
    late_view=B['assessed'](later,'Second',ledger['targets'])['BTC-USD']
    bounds=0
    for key,scale in (('source_us',10**6),('seen_ns',10**9)):
        for delta,ok in ((900*scale-1,False),(900*scale,True),(1200*scale,True),(1200*scale+1,False)):
            test=dict(late_view)
            test[key]=first_view[key]+delta
            assert (B['pair'](first_view,test) is None)==ok
            bounds+=1
    assert B['encode']((first,later,ledger))==fixed
    return dict(synthetic_only=True,orders=0,transport_stops=failures,clock_boundaries=bounds,
                withheld_views=len(changed)+6,comparison_rows=len(expected),level_cap=32,
                positive_full_exits=deep['full_exits'],positive_partial_exits=top['partial_exits'])


def account_check(report,expected):
    assert report['orders']==0 and report['research_only'] and not report['live_authority']
    seen=set()
    for case in report['cases']:
        capital=F(case['capital_usd'])
        credit=debit=0
        for row in case['positions']:
            key=capital,case['allocation_pct'],case['fee_bps_each_side'],row['market'],case['mode']
            assert key not in seen
            seen.add(key)
            for field,value in expected[key].items():
                if field=='status' or value is None:
                    assert row[field]==value,(key,field,row[field],value)
                else:
                    assert F(row[field])==F(value),(key,field,row[field],value)
            debit+=F(row['entry_cost'] or '0')
            credit+=F(row['proceeds'] or '0')
        assert debit<=capital*case['allocation_pct']/100
        assert F(case['entry_debit_usd'])==debit and F(case['exit_credit_usd'])==credit
        assert F(case['remaining_cash_usd'])==capital-debit+credit
        if any(F(row['residual']) for row in case['positions']):
            assert case['portfolio_pnl_usd'] is case['ending_value_usd'] is None
        else:
            assert F(case['portfolio_pnl_usd'])==credit-debit
            assert F(case['ending_value_usd'])==capital-debit+credit
    assert seen==set(expected) and len(seen)==48
