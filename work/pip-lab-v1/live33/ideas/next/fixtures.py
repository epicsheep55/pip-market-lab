"""Invented, deterministic relative-hour batches for the prospective protocol."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import json, runpy
HERE=Path(__file__).resolve().parent
APP=runpy.run_path(str(HERE/'contract.py'))
SYMS=APP['SYMBOLS']
FEEDS=APP['FEEDS']
END=APP['END']
N=D(100)


def frames(scenario='regular',end=END):
    """Invent every price. One pulse every 84 hours with a unique dissenter."""
    for t in range(-168,end):
        rows=[]
        for f in FEEDS:
            is_b=f=='binance'
            for j,s in enumerate(SYMS):
                selected=s=='ZEC'
                pulse=t>=-2 and t%84==82
                finish=t>=-1 and t%84==83
                if scenario=='blocked':
                    pulse|=t==10
                    finish|=t==11
                if scenario=='late':
                    pulse|=t==END-8
                    finish|=t==END-7
                o=c=N
                if pulse:
                    c=D(101 if selected else 99)
                if finish:
                    short=scenario=='short' or (scenario=='split' and is_b)
                    c=D(100 if short and j>=4 else 102)
                    if selected and scenario=='prior' and is_b and t==-1:
                        c=D('618.60')
                if selected and t>=0 and t%84==(25 if scenario=='short' else 73):
                    o=D(106 if is_b else 107)
                    if scenario=='outlier':
                        o=D(200 if t%APP['BLOCK']==73 else 100)
                if selected and scenario=='refusal' and t==1 and is_b:
                    o=D('618.60')
                low=min(o,c)
                if selected and scenario=='blocked' and t==1:
                    low=D(80)
                if selected and scenario=='nomark' and t==2 and is_b:
                    o=c=low=D('0.01')
                close=(t+1)*3600
                rows.append(dict(feed=f,symbol=s,hour=t,publication=close,receipt=close+1800,
                                 revision=0,final=True,open=o,low=low,close=c))
        yield tuple(rows)


def run(scenario,end=END):
    return APP['challenge'](frames(scenario,end),synthetic=True)


def concise(data):
    return dict(reviews=len(data['reviews']),states=dict(Counter(r['status'] for r in data['reviews'])),
                leg_states=dict(Counter(r['status'] for r in data['records'])),
                result=data['result'],withheld=data['withheld'],outstanding=data['outstanding'])


def test():
    out={}
    for name in ('regular','short','outlier','split'):
        sample=run(name)
        stats=concise(sample)
        assert not sample['withheld'] and len(sample['reviews'])==1456
        assert stats['outstanding']==0 and sample['fresh_sales']==0 and not sample['real_authority']
        summary=sample['result']
        if name=='split':
            assert not sample['records'] and not summary['passed'] and stats['states']['disagree']==104
        else:
            assert summary['counts']==(26,)*4
            assert stats['states']['admitted']==104 and len(sample['records'])==416
            assert {r['hours'] for r in sample['records']}=={24 if name=='short' else 72}
            assert all(v>0 for v in summary['floors'])
            if name=='outlier':
                assert all(v<0 for v in summary['protected']) and not summary['passed']
            else:
                assert all(v>0 for v in summary['protected']) and summary['passed']
        out[name]=stats
    return out


def checks():
    timelines=test()
    prior=run('prior',3)
    assert prior['reviews'][0]['status']=='prior_refusal' and prior['reviews'][0]['prior_ok']==(True,True,True,False)
    assert not prior['records']
    blocked=run('blocked',13)
    assert blocked['reviews'][2]['status']=='reserved'
    assert all(r['reason']=='stop' and r['exit']==1 for r in blocked['records'])
    partial=run('refusal',75)
    assert [r['status'] for r in partial['records']]==['sold','sold','sold','open_refusal']
    assert partial['records'][-1]['net']==0 and partial['records'][-2]['net']<0
    invalid=run('nomark',3)
    assert invalid['withheld'] and invalid['result'] is None and invalid['at_hour']==2
    assert invalid['outstanding']>0 and len(invalid['unresolved'])==4
    late=run('late')
    assert late['reviews'][-1]['status']=='late'
    assert APP['admissible'](0,24,26) and not APP['admissible'](0,24,25)
    assert APP['admissible'](0,72,74) and not APP['admissible'](0,72,73)
    try:
        APP['challenge']((),synthetic=False)
    except ValueError:
        pass
    else:
        raise AssertionError('non-synthetic mode accepted')
    samples=dict(prior=concise(prior),blocked=concise(blocked),partial=concise(partial),
                 invalid=concise(invalid),late=concise(late))
    return dict(artificial=True,live_authority=False,fresh_observations=0,synthetic_coverage=124656,
                timelines=timelines,probes=samples,suppressed_without_synthetic_flag=True)


def render():
    return (json.dumps(checks(),indent=2,default=str)+'\n').encode()


if __name__=='__main__':
    assert render()==(HERE/'Fixtures.json').read_bytes()
    print('Synthetic timeline fixtures verified. No market evidence.')
