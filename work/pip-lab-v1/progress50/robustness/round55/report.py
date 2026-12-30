"""Read-only in-memory PIP-411 evidence reconciliation."""
from collections import Counter
import csv
from importlib import import_module
import io
from itertools import product
import json

from ledger import D,WINDOWS,FEEDS,FEES,POLICIES,KEYS,CASH,archive,paths,dollars

OWNERS=('critic','median_day','breadth','horizons','peer_drop','extension','drawdown','concentration','omit_jump')
MIX=('odd','even')


def table(rows):
    out=io.StringIO(newline='')
    writer=csv.DictWriter(out,list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k:dollars(v) if isinstance(v,D) else v for k,v in row.items()})
    return out.getvalue().encode()


def verify_paths(cases,records,other):
    assert set(records)==set(other)
    observed=Counter()
    for k,r in records.items():
        check=other[k]
        assert check['halt']==r['halt']
        if r['halt']:
            raise ValueError(('Withhold mixed comparison, report static bounds only',k,r['halt'],r['reason']))
        assert D(check['cash'])==D(r['cash'])
        for a,b in zip(check['reviews'],r['reviews'],strict=True):
            assert tuple(a)==(b['decision'],b['status'])
        for a,b in zip(check['sales'],r['sales'],strict=True):
            assert tuple(a[:4])==(b['decision'],b['entry'],b['exit'],b['symbol'])
            assert D(a[4])==D(b['debit']) and D(a[5])==D(b['credit'])
        observed['reviews']+=len(r['reviews'])
        observed['sales']+=len(r['sales'])
        if k[3] in MIX:
            observed['mix_reviews']+=len(r['reviews'])
            observed['mix_sales']+=len(r['sales'])
            observed['lag_control_mismatches']+=sum(
                b['status']!=cases[k[:3]][int(b['lag'])]['reviews'][j]['status']
                for j,b in enumerate(r['reviews']))
    return dict(observed)


def evaluate():
    c=archive()
    paths_by_key=paths(c)
    modules={name:import_module(name+'.module') for name in OWNERS}
    observed=verify_paths(c,paths_by_key,modules['critic'].analyze())
    evidence={name:m.analyze(c) if name in ('extension','omit_jump') else m.analyze(c,paths_by_key)
              for name,m in modules.items() if name!='critic'}
    ledgers=[]; paired=[]; changes=[]; panels=[]; events=[]
    def cash(k,q):
        return D(paths_by_key[k+(q,)]['cash'])
    def change(k,q):
        return cash(k,q)-cash(k,'one')
    for k in KEYS:
        window,feed,micro=k
        case='|'.join(k)
        support=evidence['extension'][case]
        match=evidence['omit_jump'][case]
        assert D(match['odd_delta'])+D(match['even_delta'])==D(match['common_delta'])
        assert D(match['min_delta'])+D(match['max_delta'])==D(match['common_delta'])
        assert match['shared']==support['jointly_paid']
        paired.append(dict(window=window,feed=feed,micro=micro,**match,**{f:support[f] for f in
            ('nominations','both_known','both_busy','both_late','one_unsupported','two_unsupported')}))
        for q in POLICIES:
            leg=paths_by_key[k+(q,)]
            tag=case+'|'+q
            days=evidence['median_day'][tag]
            time=evidence['horizons'][tag]
            cashflow=evidence['drawdown'][tag]
            tally=Counter(r['status'] for r in leg['reviews'])
            assert sum(tally.values())==days['review_n']==support['reviews']
            assert tally['bought']==len(leg['sales']) and not time['overlap']
            assert tally['busy']==time['busy'] and tally['late']==time['late']
            assert D(cashflow['outstanding'])==0 and D(cashflow['cap_margin'])>=0
            assert D(cashflow['net'])==cash(k,q)-CASH
            assert days['delay_sales']==sum(s['lag']=='2' for s in leg['sales'])
            ledgers.append(dict(window=window,feed=feed,micro=micro,policy=q,cash=cash(k,q),
                change_from_one=change(k,q),sales=len(leg['sales']),halt=leg['halt'],
                **{x:days[x] for x in ('review_n','delay_reviews','delay_nominations','delay_sales',
                                      'sale_days','adjacent_delay_days')},**time,
                blank=tally['blank'],close=tally['close'],open=tally['open'],**cashflow))
            if q not in MIX:
                continue
            shifts=evidence['peer_drop'][tag]
            tokens=evidence['concentration'][tag]
            assert D(shifts['total_delta'])==D(tokens['total'])==change(k,q)
            assert D(tokens['zec'])+D(tokens['xrp'])+D(tokens['other'])==change(k,q)
            assert sum(D(shifts[x+'_delta']) for x in ('shared','added','lost'))==change(k,q)
            assert not shifts['absent_both']
            changes.append(dict(window=window,feed=feed,micro=micro,policy=q,
                **{x:shifts[x] for x in ('shared','added','lost','busy_changed','shared_delta','added_delta',
                                          'lost_delta','total_delta')},paired_only=match[q+'_delta'],
                **{x:tokens[x] for x in ('zec','xrp','other','stop_delta')}))
            for entry in shifts['changes']:
                event={field:entry[field] for field in ('decision','reason','blocker','root','cause')}
                for variant in ('one',q):
                    path=paths_by_key[k+(variant,)]
                    t=entry['decision']
                    review=next(r for r in path['reviews'] if r['decision']==t)
                    lot=next((s for s in path['sales'] if s['decision']==t),{})
                    event['symbol']=review['symbol']
                    event[variant]=dict(status=review['status'],**{f:lot.get(f,'') for f in ('entry','exit','net')})
                events.append(dict(case=tag,**event))
        # A data-dependent reconciliation. Neither temporal complementarity nor non-displacement is assumed.
        assert change(k,'odd')+change(k,'even')==change(k,'two')
    for window,micro in product(WINDOWS,FEES):
        a,b=((window,f,micro) for f in FEEDS)
        reference=change(a,'two')-change(b,'two')
        for q in MIX:
            label='|'.join((window,micro,q))
            both=evidence['breadth'][label]
            k,bn=change(a,q),change(b,q)
            assert both['supported'] and D(both['kucoin_delta'])==k and D(both['binance_delta'])==bn
            assert D(both['gap_delta'])==k-bn==D(both['shared_gap_delta'])+D(both['other_gap_delta'])
            assert both['same_lag']==both['joint_entries']
            common,rest=(D(both[x]) for x in ('shared_gap_delta','other_gap_delta'))
            subset=[r for r in changes if r['window']==window and r['micro']==micro and r['policy']==q]
            assert [r['feed'] for r in subset]==list(FEEDS)
            zec=D(subset[0]['zec'])-D(subset[1]['zec'])
            repeats=''
            if window=='restart':
                repeats=sum(both[f+'_repeats']['exact'] for f in FEEDS)
                assert all(both[f+'_repeats']['exact']==both[f+'_repeats']['n'] for f in FEEDS)
            panels.append(dict(window=window,micro=micro,policy=q,kucoin_delta=k,binance_delta=bn,
                kucoin_up_binance_down=int(k>0>bn),gap_delta=k-bn,always_two_gap=reference,
                percent_of_two=((k-bn)*100/reference).quantize(D('.0001')) if reference else '',
                joint_events=both['joint_entries'],stable_events=both['common_both_controls'],
                stable_event_gap=common,remainder_gap=rest,zec_gap=zec,excluding_zec_gap=k-bn-zec,
                restart_repeats=repeats))
    checks=dict(study='PIP-411',input_controls=16,mixed_paths=16,independent=observed,
                new_prices=0,additional_evidence=0,halted=sum(bool(a['halt']) for a in ledgers),
                overlaps=sum(r['overlap'] for r in ledgers),minimum_free=min(ledgers,key=lambda r:D(r['min_free']))['min_free'],
                displacements=events,unsupported={name:data['single_timing_gaps']
                       for name,data in evidence['extension'].items() if data['single_timing_gaps']})
    return {'Histories.csv':table(ledgers),'Divergence.csv':table(panels),'Attribution.csv':table(changes),
            'Paired.csv':table(paired),'Checks.json':(json.dumps(checks,indent=2,sort_keys=True)+'\n').encode()}

