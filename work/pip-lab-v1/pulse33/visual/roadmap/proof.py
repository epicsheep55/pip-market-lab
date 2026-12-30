"""Verify retained progress measurements exactly at 19:02 UTC. Does not fetch newer data."""
from datetime import datetime
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
ui=run_path(str(HERE/'inspect_page.py'))
digest=ui['digest']
PHASE=[
 ('Legacy-92ee818d.txt','20261230-190630-92ee818d-mmh_bpus','43f73e518eac0e3b63aba585145122cd17d905951f06ede320e4c9b4053d0385'),
 ('Initial-6b7592fa.txt','20261230-190616-6b7592fa-g98x8x4d','f70e0150e8b1662891fc0cea98dc5a48febf316764f42b16832b6d25bab92ba9'),
 ('First-4e9ad242.txt','20261230-190723-4e9ad242-ck0f2viz','87db8520764d7bbd38a3b5e9f546a90b5059f030243fc51357f0410af0ca6dbc'),
 ('First-4e9ad242.txt','20261230-190753-4e9ad242-bars-p86n6b0e','fe5418f73217bbd669832357a838744ead16e998a87e1db74ef85acec1488357')]
SLOTS={'a1':'e284514a6a17a03c8cdaf6be5d23194868373efda06d205661ee2fde076d5e02',
       'a2':'e022c43a40a4a72900f25a2de3769f92411e4e4efe480e80a8f838f83dabaef7',
       'b1':'f613c9f951fffd386bce67e679046450badf03f2206ebe51478dd2b9e6fc726e'}
TICKERS=('AAPL','AMZN','GOOGL','NVDA')

def prices():
    packets=[]
    for slot,pin in SLOTS.items():
        raw=(HERE.parents[1]/'operator/paper/forward'/(slot+'.json')).read_bytes()
        assert digest(raw)==pin
        p=json.loads(raw)
        assert p['research_only']and p['open']and p['orders']==0 and p['sizing']['below_venue_minimum_before_costs']
        assert p['slot']==slot and not p['sizing']['execution_allowed']
        if slot.endswith('1'):
            assert p['news_page']=={'news':[],'more':False}
            assert p['selection']['news'] is None and p['selection']['control'] is None
        parts={}
        for ticker in TICKERS:
            q=p['quote_page']['quotes'][ticker]
            age=(datetime.fromisoformat(p['seen'])-datetime.fromisoformat(q['t'])).total_seconds()
            assert q['ax']==q['bx']=='V' and q['c']==['R']and q['z']=='C'
            assert 0<=age<=5 and min(q['as'],q['bs'])>=1
            ask,bid=map(lambda k:F(str(q[k])),('ap','bp'))
            assert ask>=bid>0 and (ask-bid)*20000/(ask+bid)<=25
            assert next(r for r in p['screen']['rows']if r['symbol']==ticker)['status']=='research price'
            parts[ticker]=(ask,bid)
        packets.append(parts)
    cost=F(5,10000)
    net={k:(packets[1][k][1]/packets[0][k][0]*(1-cost)-(1+cost))*100 for k in TICKERS}
    assert all(n<0 for n in net.values()) and round(sum(net.values())*1000)==-851
    return dict(observations=3,intervals=1,priced=4,awaiting_second_price=4,news_pairs=0,positive=0,
                net_cents={k:f'{float(v):.9f}'for k,v in net.items()},matched_subtotal_cents=f'{float(sum(net.values())):.9f}',
                full_result=None,orders=0)

def run():
    assert __debug__
    images=0
    receipts=[]
    data=prices()
    for i,(name,folder,pin) in enumerate(PHASE):
        page=(HERE/name).read_bytes()
        source,model=ui['report'](page)
        path=HERE/'runs'/folder
        raw=(path/'Receipt.json').read_bytes()
        assert digest(raw)==pin
        receipt=json.loads(raw)
        assert receipt['status']=='passed' and len(receipt['widths'])==18
        assert [test['width'] for test in receipt['tests']]==[390,1366]
        if i<3:
            assert receipt['candidate']==json.loads(json.dumps(source))
            assert source['same_program'] and source['legacy_delimiter_preserved']
            assert source['model_changes']==([]if i==0 else ['asof','lead'])
            assert len(source['links'])==(46 if i==0 else 50)
            if not i:
                prior=model
                baseline=receipt['tests'][0]
            else:
                assert model['steps']==prior['steps'] and model['links']==prior['links']
            for t in receipt['tests']:
                assert t['not_assigned']==baseline['not_assigned']==['../../work/pip-lab-v1/progress50/steps/window/README.md']
                assert set(baseline['destinations'])<=set(t['destinations'])
                assert t['controls']==baseline['controls'] and t['comparison_pairs']==22
                assert len(t['steps'])==6 and not t['layout']
        else:
            assert receipt['sha256']==digest(page)
            assert receipt['counts']==[1,0,3,1,2,10,20,4,0]
            for t in receipt['tests']:
                assert t['prices_link']and t['back']
                notes=t['values']
                assert '19:02 UTC' in notes['fine'] and '0 of 4 priced examples gained' in notes['summary']
                assert '0.851¢ combined' in notes['note']and '4 more await' in notes['note']
                assert 'no total yet' in notes['note']
                assert [p['now']for p in notes['rects']]==receipt['counts']
        for t in receipt['tests']:
            assert t['console_errors']==t['network_requests' if i<3 else 'external_requests']==0
            for file,sha in t['images'].items():
                assert digest((path/file).read_bytes())==sha
                images+=1
        receipts.append(dict(path=folder,receipt_sha256=pin,input_sha256=digest(page)))
    assert images==28
    return dict(status='passed',cutoff='2026-12-30T19:02Z',receipts=receipts,images=images,progress=data)

if __name__=='__main__':
    report=run()
    assert report==json.loads((HERE/'Evidence.json').read_bytes())
    print(json.dumps(report,indent=2))
