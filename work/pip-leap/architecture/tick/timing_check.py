"""Independent timing comparison. Restrict input to a release verified by summary_tick."""
from collections import defaultdict,Counter
from pathlib import Path
import importlib.util,sys
import summary_tick as a, observe_tick as o, ballot_tick as b
from attribution import describe
from fractions import Fraction as Q
def get_reference():
    file=Path(__file__).resolve().parents[2]/'director/timing_reference.py'
    o.check(o.digest(file.read_bytes())=='ab44cf15032ee5bcfd177603a7d280ce17748524930eae1fdb4a8446a23e6c58')
    spec=importlib.util.spec_from_file_location('frozen_timing_reference',file)
    r=importlib.util.module_from_spec(spec);sys.modules[spec.name]=r;spec.loader.exec_module(r)
    o.check(set(a.local.TEAMS)==r.TEAMS)
    return r

def audit(z,timing):
    ref=get_reference()
    info={};data={};history=defaultdict(list)
    source=dict(z['source'])
    tracking={(r['symbol'],r['team']) for r in z['rows'] if r.get('passed')}
    for t,k,i in o.grid():
        if source.get(o.name(k,i).name) is None:continue
        packet=o.load_sample(t,k,i,a.LOCK)
        if packet['status']!='ready':continue
        if k=='info':info[i]=packet
        if k=='tick':data[i]=packet
        if k!='local':continue
        d=packet['data']
        for s,key,at,price,bid,ask in d['rows']:
            if (s,key) in tracking:
                history[s,key].append((at,d['at'],packet['received'],bid,ask))
    records=[];fields=Counter()
    def eq(category,x,y):
        if isinstance(y,Q):y=float(y)
        if x!=y:raise AssertionError((category,x,y))
        fields[category]+=1
    examples={r['slot']:r for r in timing['rows']}
    attr=describe(timing)
    for j in range(z['n']):
        bucket=timing['candidates'][str(j)]
        if j not in data:
            eq('capture',bucket,None)
            records.append(ref.start(j+1,None,[]));continue
        moment=data[j]['received']
        def relative(seconds):return (Q(str(seconds))-Q(str(moment)))*1000
        rows={r['symbol']:r for r in z['rows'] if r['slot']==j and 'mask'in r}
        flags=[];events=[]
        for quote in data[j]['data']['rows']:
            symbol=quote['symbol']
            if symbol not in rows:continue
            r=rows[symbol]
            minimum=r['minimum']
            v=ref.Flag(r['base'],r['quote'],r['team'],r['mask'],str(b.spot._quote_amount(quote['quoteVolume'])),
                str(r['ask']),str(r['bid']),relative(r['at']),str(minimum) if minimum is not None else None,r['eligible'])
            flags.append(v)
            if v.eligible:
                for at,obs,receipt,bid,ask in history[symbol,r['team']]:
                    if moment<=receipt<=(moment+1030):
                        events.append(ref.Quote(v.symbol,v.team,relative(at),relative(obs),relative(receipt),str(bid),str(ask)))
        rec=ref.start(j+1,flags,events)
        records.append(rec)
        eq('choice',[r['symbol'] for r in bucket],rec['candidates'])
        eq('missing',j in examples,rec['selected'])
        if not rec['selected']:continue
        example=examples[j]
        eq('choice',example['symbol'],rec['symbol'])
        eq('size',example['size'],('unknown' if rec['minimum']=='unknown' else 'above' if rec['minimum']=='above'
                                else 'initial_only' if rec['stress']=='above' else 'within_stress'))
        for k,v in [('delay','later_ask'),('sale','later_bid')]:
            actual=example[k];expected=rec[v]
            eq('window',actual['at'] is None,expected is None)
            if expected is not None:
                eq('window',str(actual['value']),expected['ask' if k=='delay' else 'bid'])
                eq('window',float(relative(actual['at'])),expected['market_ms'])
                eq('window',float(relative(actual['receipt'])),expected['receipt_ms'])
        for k in ('original','delayed'):
            u=example[k];e=rec.get(k)
            eq('returns',u is None,e is None)
            if u is not None:
                for field in ('net','gross'):eq('returns',u[field],e[field])
                eq('returns',u['sign'],ref.signed(e['net']))
                eq('duration',example[k+'_span'],rec[k+'_duration_ms']/1000)
        if rec['paired']:
            eq('returns',example['difference'],rec['difference'])
            actual=attr['attribution'][str(j)];expected=rec['attribution']
            eq('parts',actual['mid'],expected['midpoint'])
            eq('parts',actual['spread'],expected['half_spread'])
    r=ref.summarize(records);s=timing['results']['all']
    eq('counts',s['picks'],r['selected'])
    eq('counts',s['original_limits'],r['original_win_bounds'])
    eq('counts',s['delayed_limits'],r['delayed_win_bounds'])
    eq('counts',s['distinct_coins'],len(r['selected_bases']))
    eq('counts',s['paired_coins'],len(r['matched_bases']))
    eq('counts',s['paired_teams'],len(r['matched_teams']))
    eq('counts',s['distinct_teams'],len(r['selected_teams']))
    eq('counts',s['matrix'],{k.replace(' ','_'):v for k,v in r['transitions'].items()})
    eq('average',s['median'],r['median'])
    for k,y in r['omit_asset'].items():eq('omit',timing['results']['excluding'][k]['mean'],y)
    def stats(a,e):
        eq('counts',a['n'],e['n']);eq('counts',a['positive'],e['wins'])
        eq('counts',a['ties'],e['ties']);eq('average',a['mean'],e['mean'])
    stats(s['all_original'],r['original_available'])
    for g,key in zip([s]+timing['results']['halves'],['paired','first','second']):
        p=r[key]
        stats(g['first'],p['original']);stats(g['later'],p['delayed'])
        eq('average',g['difference']['mean'],p['difference'])
        eq('counts',g['matched'],p['n'])
    return dict(checks=sum(fields.values()),fields=dict(fields),eligibility=r['support'],all_ask_changes=r['all_ask_direction'],
                pair_changes=r['matched_price_direction'],missing=r['unselected'],sample=timing['sample'],n=timing['n'])

def run(n):
    z,h=a.read_result(n)
    src=(a.RESULTS/f'Timing-{n:02d}.json').read_bytes()
    d=a.local.uns(src);o.check(d['sample']==h and d['n']==n)
    validation=audit(z,d)
    out=validation|dict(timing=o.digest(src),code=o.digest(Path(__file__).read_bytes()))
    a.retain(a.RESULTS/f'Clock-agreement-{n:02d}.json',a.J(out))
    print(validation)

def synth():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from test_schedule import fixture
    import time,timing as t
    with TemporaryDirectory(dir=t.DIR,prefix='dual-') as td,patch.object(o,'ROOT',Path(td)),patch('ballot_tick.confirm',return_value='synthetic'),patch.object(time,'time',return_value=o.STOP+150):
        fixture(Path(td));z=b.snapshot(6)
        with patch.object(t.a,'RESULTS',Path(td)),patch.object(t.a,'read_result',return_value=(z,'fake')):
            t.run(6);run(6)
            d=a.local.uns((Path(td)/'Timing-06.json').read_bytes())
            d['results']['all']['distinct_teams']+=1
            try:audit(z,d)
            except AssertionError as e:
                o.check(e.args[0][0]=='counts')
            else:raise RuntimeError('undetected change')

if __name__=='__main__':
    if sys.argv[1]=='synth':synth()
    else:run(int(sys.argv[1]))
