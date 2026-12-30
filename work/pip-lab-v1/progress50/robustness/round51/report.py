"""Consume the nine checks and reconstruct the compact tables in memory."""
import csv
from fractions import Fraction as F
from importlib import import_module
import io
from itertools import product
import json
from statistics import median

from ledger import CASH,COSTS,D,FEEDS,KEYS,WINDOWS,archive,days,drop,panel_keys,profit

OWNERS = ('critic','breadth','horizons','median_day','extension','drawdown','omit_jump','peer_drop','concentration')
PANELS = tuple(product(WINDOWS,(*COSTS,'all')))


def fmt(v):
    return format(v,'f') if isinstance(v,D) else v


def table(rows):
    buffer=io.StringIO(newline='')
    out=csv.DictWriter(buffer,list(rows[0]),lineterminator='\n')
    out.writeheader()
    for row in rows:
        out.writerow({k:fmt(v) for k,v in row.items()})
    return buffer.getvalue().encode()


def joint(amounts,common):
    """Predetermined coverage order, plus direct positive-count and coverage bounds."""
    keys=set.intersection if common else set.union
    dates=keys(*(set(d) for d in amounts.values()))
    gains={k:sum(d.values(),D()) for k,d in amounts.items()}
    assert min(gains.values())>0
    fractions={t:sum(min(1,max(0,F(d.get(t,0))/F(gains[k]))) for k,d in amounts.items()) for t in dates}
    ranked=sorted(dates,key=lambda x:(-fractions[x],x))
    individual=0
    for k,d in amounts.items():
        progress=D()
        for i,n in enumerate(sorted((d.get(t,D()) for t in dates),reverse=True),1):
            progress+=n
            if progress>=gains[k]:
                individual=max(individual,i)
                break
        else:
            raise ValueError('Insufficient gains in permitted dates')
    coverage,lower,total=0,0,F()
    erase=[]
    hits={k:sorted(t for t in dates if d.get(t,D())>=gains[k]) for k,d in amounts.items()}
    one=sorted(set.intersection(*(set(ls) for ls in hits.values())))
    remaining=gains.copy()
    for i,t in enumerate(ranked,1):
        total+=fractions[t]
        if total>=len(gains) and not coverage:
            coverage,lower=i,max(individual,i)
        erase.append(t)
        before=remaining
        remaining={k:v-amounts[k].get(t,D()) for k,v in before.items()}
        if max(remaining.values())<=0:
            break
    assert max(remaining.values())<=0<max(before.values())
    assert 1<=lower<=len(erase) and (not one or erase==one[:1])
    ties=[t for t in ranked if fractions[t]==fractions[erase[-1]]]
    return dict(dates=erase,upper=len(erase),lower=lower,coverage=coverage,individual=individual,
                ties=ties,before=before,after=remaining,simultaneous=one,hits=hits)


def distributions(cases,results):
    data=[]
    for k,lots in cases.items():
        cell='|'.join(k)
        stats=results['median_day'][cell]
        values=[profit(r) for r in lots]
        net=sum(values,D())
        assert len(lots)==stats['n']==stats['win_n']+stats['loss_n']+stats['flat_n']
        assert D(stats['win_sum'])==sum(v for v in values if v>0)
        assert D(stats['loss_sum'])==sum(v for v in values if v<0)
        assert D(stats['median'])==median(values)
        assert D(stats['win_median'])==median(v for v in values if v>0)
        assert D(stats['loss_median'])==median(v for v in values if v<0)
        assert D(stats['mean'])==(net/len(lots)).quantize(D('0.000000000001'))
        s,t=drop(lots,'sale'),drop(lots,'date')
        for proof,source,labels in ((s,'omit_jump','entries'),(t,'concentration','dates')):
            measured=results[source][cell]
            for f in ('k','before','after','tie_n','tie_used'):
                assert proof[f]==D(measured[f]),(cell,f,proof,measured)
            assert measured[labels]==proof['items']
        grouped=days(lots)
        assert results['concentration'][cell]['date_n']==len(grouped)
        assert results['concentration'][cell]['positive_dates']==sum(x>0 for x in grouped.values())
        independent=results['critic']['cells'][cell]
        assert list(map(D,independent))==[len(lots),net,median(values),s['k'],t['k'],s['after'],t['after']]
        # This release has one purchase per funded day. Enforce before combining the columns.
        assert len(grouped)==len(lots)
        assert [e[:10] for e in s['items']]==t['items']
        assert all(s[x]==t[x] for x in ('k','before','after','tie_n','tie_used'))
        pos=[v for v in values if v>0]
        data.append(dict(window=k[0],feed=k[1],micro=k[2],**stats,net=net,cash=CASH+net,
            funded_dates=len(grouped),sale_k=s['k'],date_k=t['k'],ties_at_cutoff=s['tie_n'],
            tied_used=s['tie_used'],equal_winner_values=len(pos)-len(set(pos)),
            before_net=s['before'],after_net=s['after'],before_cash=CASH+s['before'],
            after_cash=CASH+s['after'],erased=net-s['after'],
            winner_share_pct=((net-s['after'])*100/D(stats['win_sum'])).quantize(D('0.001')),
            dates=' '.join(t['items'])))
    return data


def compare(cases,results):
    bounds,proofs=[],{}
    for window,charge in PANELS:
        panel=window+'|'+charge
        members=panel_keys(window,charge)
        amounts={'|'.join(k):days(cases[k]) for k in members}
        overlap=results['breadth'][panel]
        single=results['horizons'][panel]
        assert overlap['union_n']==len(set.union(*(set(d) for d in amounts.values())))
        assert overlap['common_n']==len(set.intersection(*(set(d) for d in amounts.values())))
        for mode in ('union','common'):
            q=joint(amounts,mode=='common')
            proofs[panel,mode]=q
            upper=results['drawdown'][panel][mode]
            lower=results['peer_drop'][panel][mode]
            assert not lower['impossible']
            assert all(q[x]==lower[x] for x in ('individual','coverage','lower'))
            assert all(q[x]==upper[x] for x in ('upper','dates'))
            assert all({k:D(v) for k,v in upper[label].items()}==q[label] for label in ('before','after'))
            assert [len(q['simultaneous']),q['lower'],q['upper']]==results['critic']['joint'][panel][mode]
            assert q['simultaneous']==single['simultaneous']
            if mode=='union':
                assert q['hits']==single['singles']
            # Erasing all settings always entails erasing each pair. No extra date order.
            logical=q['lower']
            if charge=='all':
                logical=max(logical,*(proofs[window+'|'+m,mode]['lower'] for m in COSTS))
            assert logical<=q['upper']
            bounds.append(dict(window=window,micro=charge,scope=mode,
                eligible_days=overlap[mode+'_n'],single_dates=' '.join(q['simultaneous']),
                individual_lb=q['individual'],coverage_lb=q['coverage'],direct_lb=q['lower'],
                implied_lb=logical,fixed_prefix=q['upper'],dates=' '.join(q['dates']),
                tied_at_last=' '.join(q['ties']) if len(q['ties'])>1 else '',
                **{x+'_'+f+'_'+m: q[x].get('|'.join((window,f,m)),'')
                   for x in ('before','after') for f,m in product(FEEDS,COSTS)}))
    return bounds,proofs


def drivers(cases,proofs):
    rows=[]
    # Keep the opposite feed and charge on each selected date, including near misses.
    evidence={w:set() for w in WINDOWS}
    for k,lots in cases.items():
        evidence[k[0]].update(drop(lots,'date')['items'])
    for (panel,mode),proof in proofs.items():
        dates=evidence[panel.split('|')[0]]
        dates.update(proof['dates'])
        for labels in proof['hits'].values():
            dates.update(labels)
    for k,lots in cases.items():
        name='|'.join(k)
        cell=drop(lots,'sale')['items']
        pair=proofs[k[0]+'|'+k[2],'union']
        combined=proofs[k[0]+'|all','union']
        assert pair['dates']==proofs[k[0]+'|'+k[2],'common']['dates']
        assert combined['dates']==proofs[k[0]+'|all','common']['dates']
        total=sum(profit(r) for r in lots)
        def rank(items,element):
            return items.index(element)+1 if element in items else ''
        for r in lots:
            day=r['entry'][:10]
            if day in evidence[k[0]]:
                rows.append(dict(window=k[0],feed=k[1],micro=k[2],entry=r['entry'],symbol=r['symbol'],
                    exit=r['exit'],units=r['units'],net=profit(r),cash_without=CASH+total-profit(r),
                    erases_alone=int(day in combined['hits'][name]),own_rank=rank(cell,r['entry']),
                    pair_rank=rank(pair['dates'],day),all_rank=rank(combined['dates'],day)))
    return rows


def evaluate():
    cases=archive()
    result={n:import_module(n+'.module').analyze(cases) for n in OWNERS}
    cells=distributions(cases,result)
    bounds,proofs=compare(cases,result)
    pairings={}
    for w,f in product(WINDOWS,FEEDS):
        r=result['extension'][w+'|'+f]
        a,b=(cases[w,f,m] for m in COSTS)
        assert r['same_entries']==r['same_exits']==len(a)==len(b)
        assert all((x['entry'],x['exit'],x['symbol'])==(y['entry'],y['exit'],y['symbol']) for x,y in zip(a,b))
        assert r['same_units']==sum(D(x['units'])==D(y['units']) for x,y in zip(a,b))
        assert D(r['net_change'])==sum(map(profit,b))-sum(map(profit,a))
        assert r['lost_win']==sum(profit(y)<=0<profit(x) for x,y in zip(a,b))
        assert r['gained_win']==sum(profit(x)<=0<profit(y) for x,y in zip(a,b))
        pairings[w+'|'+f]={k:r[k] for k in ('same_entries','same_exits','same_units','win_both',
                                            'lost_win','gained_win','net_change','sign_flips')}
    summary=dict(study='PIP-404',source='PIP-388',prior_repeat_audit='PIP-396',
                 full_rows=582,repeated_restart_rows=96,new_accounts=0,new_market_data=0,
                 negative_medians=sum(D(r['median'])<0 for r in cells),positive_means=sum(D(r['mean'])>0 for r in cells),
                 overlap=result['breadth'],one_date=result['horizons'],fees=pairings)
    return {'Histories.csv':table(cells),'Joint.csv':table(bounds),'Drivers.csv':table(drivers(cases,proofs)),
            'Checks.json':(json.dumps(summary,indent=2,sort_keys=True)+'\n').encode()}

