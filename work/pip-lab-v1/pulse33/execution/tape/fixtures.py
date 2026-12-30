"""Invented projected quotes and envelopes. This module never opens a real packet."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import runpy

P=Path(__file__).resolve().parent
Q=runpy.run_path(str(P/'quality.py'))


def sample_row(feed,at='2026-12-30T17:40:07Z',a=801,b=799):
    return {'t':at,'ap':a,'bp':b,'as':1,'bs':2,'ax':'V' if feed=='iex' else 'Q',
            'bx':'V' if feed=='iex' else 'P','c':['R'],'z':'C'}


def packet(n=56,kind='requested'):
    items=[dict(feed=f,symbol=k,seen='2026-12-30T17:57:01Z',status='present',
                data=[sample_row(f)]) for k,f in Q['SLOTS'][:n]]
    sample=dict(research_only=True,orders=0,symbols=list(Q['NAMES']),queries=n,endpoint='Alpaca Trading Paper',
                source_sha256=Q['SOURCES']['tape/pair.py'],plan_sha256=Q['SOURCES']['tape/Plan.md'],
                rows=items,started='2026-12-30T17:56:01Z',ended='2026-12-30T17:57:21Z',
                start=Q['LOW'],end=Q['CUTOFF'],coverage=kind)
    if kind=='partial':
        sample['error']='SyntheticExitError'
    return sample


def check():
    evaluate=Q['evaluate']
    pristine=packet()
    assert Q['summarize'](Q['cells'](pristine),Q['NAMES'])['paired_eligible']==28
    empty=evaluate(None)
    assert empty['queries'] is None and empty['groups']['all']['mean_sip_minus_iex_bps'] is None
    no_data=packet()
    for r in no_data['rows']:
        r.update(data=[],status='missing')
    expected=evaluate(no_data)['groups']['all']
    assert expected['paired_valid']==0 and expected['by_feed']['sip']['states']['missing']==28
    prior=runpy.run_path(str(P/'before-close.py.txt'))
    terminal=dict(no_data,coverage='partial',error='SyntheticExitError')
    try:
        prior['cells'](terminal)
    except ValueError as err:
        assert str(err)=='contradictory_completion'
    else:
        raise AssertionError('unreproduced close failure')
    assert evaluate(terminal)['groups']['all']==expected
    assert evaluate(terminal)['failure']=='SyntheticExitError'
    partial=packet(3,'partial')
    partial['queries']=4
    pending=evaluate(partial)['groups']['all']
    assert pending['by_feed']['sip']['states']['interrupted']==1
    assert pending['paired_eligible']==1 and pending['paired_valid']==1
    overlap=deepcopy(no_data)
    disjoint=deepcopy(no_data)
    for i,row in enumerate(pristine['rows']):
        if i<28:
            overlap['rows'][i]=row
        if (i<28)==(i%2==0):
            disjoint['rows'][i]=row
    pairs=[]
    for fixture in (overlap,disjoint):
        group=evaluate(fixture)['groups']['all']
        assert all(group['by_feed'][f]['states']['tight']==14 for f in Q['FEEDS'])
        pairs.append(group['paired_valid'])
    assert pairs==[14,0]
    # Mixed wide and disqualified observations. No unmatched or invalid price in the mean.
    screen=packet()
    rows=screen['rows']
    rows[0]['data']=[sample_row('iex',a=802)]
    rows[1]['data']=[sample_row('sip',a=800)]
    rows[2]['data']=[sample_row('iex',a=800)]
    rows[3]['data']=[sample_row('sip',a=802)]
    rows[4]['data']=[dict(sample_row('iex'),z='V'),sample_row('iex',at=Q['LOW'])]
    rows[5]['data']=[sample_row('sip'),sample_row('sip',at='2026-12-30T17:40:07.000000000+00:00')]
    rows[6]['data']=[sample_row('iex',at='2026-12-30T17:40:07.000000001Z'),sample_row('iex')]
    rows[7]['data']=[sample_row('sip',at=Q['CUTOFF'])]
    out=evaluate(screen)
    a=out['groups']['all']
    assert a['paired_valid']==27 and a['paired_present']==28 and a['paired_eligible']==25
    assert a['equal_source_time']==26 and a['mean_sip_minus_iex_bps']=='0.00000000'
    assert a['sip_tighter']==a['iex_tighter']==1 and a['equal_spread']==25
    assert a['by_feed']['iex']['invalid_reasons']=={'tape':1}
    assert a['by_feed']['sip']['invalid_reasons']=={'tie':1}
    assert out['groups']['regular']['symbols']==18 and out['groups']['movers']['symbols']==10
    assert sum(out['groups'][g]['paired_valid'] for g in ('regular','movers'))==a['paired_valid']
    for value,expected_status in [('800.9999999999','tight'),('801.00','tight'),('801.0000000001','wide')]:
        assert Q['quote']('AAPL','sip',[sample_row('sip',a=Decimal(value))])['state']==expected_status
    malformed=[]
    change=packet()
    change['rows'][1]=deepcopy(change['rows'][0])
    malformed.append(change)
    malformed.append(dict(pristine,symbols=pristine['symbols']+['AAPL']))
    malformed.append(dict(pristine,symbols=['AAPL']*28))
    malformed.extend([dict(pristine,queries=True),dict(pristine,queries=55),dict(pristine,orders=False),
                      dict(pristine,rows=pristine['rows'][:-1]),dict(pristine,source_sha256='0'*64),
                      dict(pristine,start=Q['CUTOFF']),dict(pristine,started=Q['CUTOFF'])])
    for bad in (dict(status='present',data=[]),dict(status='missing'),dict(status='unrecognized',data=[]),
                dict(seen='2026-12-30T17:58:00Z'),dict(feed='sip'),dict(symbol='SPY'),
                dict(data=[sample_row('iex')]*3),dict(data={})):
        x=packet()
        x['rows'][0].update(bad)
        malformed.append(x)
    for invalid in malformed:
        try:
            evaluate(invalid)
        except ValueError:
            continue
        raise AssertionError('invalid shape accepted')
    for raw in (br'{"symbol":"AAPL","\u0073ymbol":"ABAT"}',b'{"bp":NaN}',b'{"a":Infinity}'):
        try:
            Q['decode'](raw)
        except ValueError:
            continue
        raise AssertionError('wire contradiction accepted')
    return dict(cases='invented',real_packets=0,orders=0,research_only=True,
                envelope_refusals=len(malformed),decode_refusals=3,overlap_for_identical_margins=pairs,
                same_time_pairs=a['equal_source_time'],old_full_error_preserved=True,
                comparisons=a['paired_valid'],both_tight=a['paired_eligible'])
