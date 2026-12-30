"""Read-only cross-check, written only after the independent result was sealed."""
from collections import Counter
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from statistics import median
import json
import runpy
import sys

P=Path(__file__).resolve().parent
V=runpy.run_path(str(P/'verify.py'))
Q=runpy.run_path(str(P/'quality.py'))
REPORT='3748c1c9821997579a2b1c30e7e0ef3d98813670b201f311189063939a183932'
OUT='f45601ca66a6f975cf6236c756f7ab66fd322d2e7667ff96597b6e40d8229c6d'


def show(number):
    with localcontext() as c:
        c.prec=60
        return format(D(number.numerator)/D(number.denominator),'.6f')


def check():
    assert V['verify'](True)['verified']
    before=Q['decode']((P/'Independent.json').read_bytes())
    for filename,pin in before['files'].items():
        assert sha256((P/filename).read_bytes()).hexdigest()==pin
    assert OUT==before['files']['Result.json']
    local=Q['decode']((P/'Result.json').read_bytes())
    base=Q['PAPER']/'tape'
    raw=(base/'Quotes.json').read_bytes()
    assert sha256(raw).hexdigest()==before['input']==local['receipt_sha256']
    source=Q['decode'](raw)
    other=(base/'Report.json').read_bytes()
    assert sha256(other).hexdigest()==REPORT
    ref=Q['decode'](other)
    assert ref['input_sha256']==before['input']
    assert ref['research_only'] is True and type(ref['orders']) is int and ref['orders']==0
    assert ref['asof']==local['cutoff'] and ref['seen']==source['ended']
    assert ref['requested']==local['queries']==56 and ref['returned']==local['returned']==56
    assert ref['complete'] is True and local['request_state']=='requested' and local['failure'] is None
    assert len(ref['rows'])==len(local['outcomes'])==28
    assert [k['symbol'] for k in ref['rows']]==list(Q['NAMES'])
    by_pair={(r['symbol'],r['feed']):r for r in source['rows']}
    captured=Q['cells'](source)
    assert len(by_pair)==len(captured)==56
    freq=Counter()
    all_gaps=[]
    gainers=[]
    clock=Counter()
    extra=[]
    for outcome,row in zip(local['outcomes'],ref['rows'],strict=True):
        symbol=outcome['symbol']
        assert row['symbol']==symbol
        assert row['group']==('movers' if symbol in Q['MOVERS'] else 'regular')
        differences={}
        for f in Q['FEEDS']:
            side=row[f]
            label='pass' if outcome[f]=='tight' else outcome[f]
            assert side['reason']==label
            s=captured[symbol,f]
            data=by_pair[symbol,f]['data']
            freq[f,len(data)]+=1
            if not data:
                assert side=={'reason':'missing'}
                continue
            assert len(data)<=2 and s['spread'] is not None
            q=data[0]
            assert side['time']==q['t'] and side['age_ns']==s['age_ns']
            assert side['buy_venue']==q['ax'] and side['sell_venue']==q['bx']
            assert side['ask_size']==q['as'] and side['bid_size']==q['bs']
            assert F(side['ask'])==F(q['ap']) and F(side['bid'])==F(q['bp'])
            assert side['spread_bps']==show(s['spread'])
            differences[f]=s['spread']
        if len(differences)==2:
            delta=differences['sip']-differences['iex']
            assert row['tighter']==('sip' if delta<0 else 'iex' if delta>0 else 'equal')
            all_gaps.append((symbol,delta))
            age=row['iex']['age_ns']-row['sip']['age_ns']
            clock['sip_newer' if age>0 else 'iex_newer' if age<0 else 'equal']+=1
            if outcome['iex']=='wide' and outcome['sip']=='tight':
                gainers.append(symbol)
        else:
            assert 'tighter' not in row
            if outcome['iex']=='missing' and outcome['sip']!='missing':
                extra.append(symbol)
                assert outcome['sip']=='wide'
    for g in ('regular','movers'):
        actual=local['groups'][g]
        theirs=ref['groups'][g]
        assert theirs['n']==actual['symbols']
        for f in Q['FEEDS']:
            feed=actual['by_feed'][f]
            counts={('pass' if k=='tight' else k):n for k,n in feed['states'].items() if n}
            assert theirs[f]==counts
            assert theirs[f+'_pass']==feed['eligible_symbols']
        names=sorted(set(theirs['iex_pass'])|set(theirs['sip_pass']))
        assert theirs['either_pass']==names
        assert theirs['both_pass']==actual['overlap']['both']
        assert theirs['paired_fields']==[row['symbol'] for row in actual['pairs']]
        assert theirs['sip_tighter']==[row['symbol'] for row in actual['pairs'] if row['tighter']=='sip']
        assert theirs['no_fresh_iex']==[r['symbol'] for r in ref['rows']
                                       if r['group']==g and r['iex']['reason']=='missing']
    assert gainers==['AMD','MSFT'] and len(extra)==5 and len(all_gaps)==10
    gaps=[d for _,d in all_gaps]
    magnitude=sum(abs(g) for g in gaps)
    biggest=sorted(all_gaps,key=lambda p:-abs(p[1]))[:3]
    return dict(research_only=True,orders=0,operator_report_sha256=REPORT,independent_sha256=OUT,
                cells_agree=56,quotes_compared=len(gaps),moved_from_wide_to_tight=gainers,
                additional_sip_only_all_wide=extra,relative_source_times=dict(clock),
                observed_row_counts={f:[freq[f,n] for n in (0,1,2)] for f in Q['FEEDS']},
                mean_sip_minus_iex_bps=show(sum(gaps,F())/len(gaps)),
                median_sip_minus_iex_bps=show(median(gaps)),
                largest_absolute_differences=[k for k,_ in biggest],
                top_three_share_of_absolute_difference_pct=show(100*sum(abs(v) for _,v in biggest)/magnitude))


if __name__=='__main__':
    sys.dont_write_bytecode=True
    sys.addaudithook(V['offline'])
    print(json.dumps(check(),sort_keys=True))
