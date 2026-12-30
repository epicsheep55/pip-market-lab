"""Independent of observed prices. Exercise the account boundary and precise clocks."""
from copy import deepcopy
from email.utils import formatdate
from decimal import Decimal
from pathlib import Path
import runpy

P=Path(__file__).resolve().parent
S=runpy.run_path(str(P/'simulate.py'))
V=S['V']
N=10**9
START=1798649700*N


def packet(second=False,seconds=40):
    base=START+(seconds*N if second else 0)
    def receipt(i,path):
        seen=base+i*N+500_000
        return dict(path=path,start_ns=seen-100_000,seen_ns=seen,status=200,elapsed_ns=100_000,
                    date=formatdate(seen//N,usegmt=True),age=None,bytes=100,sha256='0'*64)
    data={'venue':'Bitstamp','research_only':True,'orders':0,'started_ns':base,
          'finished_ns':base+4*N,'status':'complete','visit':'Second' if second else 'First',
          'rules_receipt':receipt(0,'/api/v2/markets/'),'rules':{},'books':[]}
    for index,m in enumerate(V['MARKETS'],1):
        symbol=m.replace('-','').lower()
        data['rules'][m]=dict(market_symbol=symbol,name=m.replace('-','/'),market_type='SPOT',
                              base_currency=m[:3],counter_currency='USD',trading='Enabled',
                              matching='Enabled',instant_and_market_orders='Enabled',
                              base_decimals=8,counter_decimals=2,minimum_order_value='10',
                              minimum_order_amount=None,maximum_order_amount=None,maximum_order_value=None,
                              tick_size=None)
        r=receipt(index,'/api/v2/order_book/'+symbol+'/')
        seen=r['seen_ns']
        src=(seen-1_000_500_000)//1000
        point=dict(market=m,bid='101' if second else '99',bid_size='5',ask='102' if second else '100',
                   ask_size='5',seen_ms=seen//10**6,source_ms=src//1000)
        data['books'].append(dict(market=m,receipt=r,point=point,source_us=src,
                                  source_seconds=src//10**6,age_ns=seen-src*1000))
    return data


def account(a,b):
    return S['run'](a,b)['cases'][2]


def change_source(row,us):
    row['source_us']=us
    row['source_seconds']=us//10**6
    row['point']['source_ms']=us//1000
    row['age_ns']=row['receipt']['seen_ns']-us*1000


def check():
    a,b=packet(),packet(True)
    good=account(a,b)
    # Three independent five-unit entries cost $503 apiece at 60 bps.
    # Each later bid yields $501.97 after fees.
    assert (good['paper_sales'],good['entry_debit_usd'],good['exit_credit_usd'],
            good['remaining_cash_usd'],good['portfolio_pnl_usd'])==(3,'1509.00','1505.91','39996.91','-3.09')
    assert S['run'](a,b)['cases'][0]['entry_debit_usd']=='0.00'
    assert S['run'](a,b)['cases'][3]['entry_debit_usd']=='1518.00'
    probes={}
    def incomplete(name,z,sales):
        case=account(a,z)
        assert case['paper_entries']==3 and case['entry_debit_usd']==good['entry_debit_usd']
        assert case['paper_sales']==sales and case['unpriced_positions']==3-sales
        assert case['ending_value_usd'] is None and case['portfolio_pnl_usd'] is None
        assert Decimal(case['remaining_cash_usd'])==Decimal('38491.00')+Decimal('501.97')*sales
        assert case['positions'][0]['residual']=='5' and case['positions'][0]['exit_proceeds'] is None
        probes[name]=case['positions'][0]['reason']
    incomplete('second_absent',None,0)
    incomplete('second_incomplete',dict(b,status='stopped'),0)
    incomplete('wrong_visit',dict(b,visit='First'),0)
    incomplete('unauthenticated_authority',dict(b,orders=False),0)
    incomplete('after_deadline',dict(b,finished_ns=V['DEADLINE_NS']+1),0)
    for field,val in (('matching','Disabled'),('trading','Disabled'),
                      ('instant_and_market_orders','Disabled'),('market_type','PERPETUAL'),
                      ('minimum_order_value','11'),('counter_currency','EUR'),('maximum_order_value','1')):
        alt=deepcopy(b)
        alt['rules']['BTC-USD'][field]=val
        incomplete(field,alt,2)
    for field,val in (('bid_size','4.99999999'),('ask_size','0'),('bid','102'),
                      ('market','ETH-USD'),('source_ms',True),('seen_ms',9)):
        alt=deepcopy(b)
        alt['books'][0]['point'][field]=val
        incomplete(field,alt,2)
    alt=deepcopy(b)
    book=alt['books'][0]
    seen=book['receipt']['seen_ns']
    change_source(book,(seen-15*N)//1000)
    # Exactly 15 s old still misses the independent 30 s source gap at +40 s.
    incomplete('fresh_but_short_gap',alt,2)
    assert probes['fresh_but_short_gap']=='exit_source_ns_gap'
    alt=packet(True,50)
    book=alt['books'][0]
    seen=book['receipt']['seen_ns']
    change_source(book,(seen-15*N)//1000)
    assert account(a,alt)['paper_sales']==3
    change_source(book,(seen-15*N-500_000)//1000)
    assert book['point']['seen_ms']-book['point']['source_ms']==15000
    incomplete('stale_500_us',alt,2)
    change_source(book,seen//1000+1)
    incomplete('future_1_us',alt,2)
    alt=deepcopy(b)
    alt['books'][0]['receipt']['path']='/api/v2/order_book/ethusd/'
    incomplete('endpoint_changed',alt,0)
    alt=deepcopy(b)
    alt['books'][0]['receipt']['age']='16'
    incomplete('http_cache',alt,0)
    alt=deepcopy(b)
    alt['books'][1]=deepcopy(alt['books'][0])
    incomplete('duplicate_market',alt,0)
    alt=deepcopy(a)
    alt['books'][0]['point']['ask']='1e2'
    assert account(alt,b)['paper_entries']==2
    # Equal millisecond projections can hide sub-ms misses at either gap boundary.
    one=V['assess'](a,'First')['BTC-USD']
    for k in ('source_ns','seen_ns'):
        for delta,ok in ((30*N-1,False),(30*N,True),(3600*N,True),(3600*N+1,False)):
            two=dict(one,seen_ns=one['seen_ns']+40*N,source_ns=one['source_ns']+40*N)
            two[k]=one[k]+delta
            assert (V['compare'](one,two) is None)==ok
    assert account(a,b)==good
    return dict(inputs='synthetic only',incomplete=probes,exact_gap_checks=8,
                closed_control_pnl_usd='-3.09',supported_without_full_depth=0,
                entry_changed_by_exit=0,orders=0,research_only=True)
